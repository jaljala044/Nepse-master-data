"""Repeat-pair adjudication over the pinned repeated-adjacent-OHLCV artifact.

For each of the 196,784 repeated adjacent OHLCV candidate pairs, joins:
- the pinned session calendar (verified_open/closed/... per date), and
- the admission candidate pool (ShareSansar + Chukul per-symbol daily bars)

to classify which endpoint is suspect. This is REVIEW-ONLY: every pair
stays quarantined in the admission feeds regardless of verdict; a verdict
only prioritizes upstream row-level review. No record is admitted.
"""
import argparse
import ast
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

CANDIDATES_GLOB = "admission_candidates_*_{stamp}.csv"
SESSIONS = "evidence/admission_evidence_sessions_2026-11-29.csv"
MASTER = "evidence/security_identity_lifecycle_master_2026-11-29.csv"
OUT_FIELDS = ["symbol", "security_id", "previous_date", "current_date",
              "signature_open", "signature_high", "signature_low",
              "signature_close", "signature_volume",
              "previous_session", "current_session",
              "previous_ohlc_sources", "current_ohlc_sources",
              "previous_candidate_count", "current_candidate_count",
              "verdict", "review_reason"]


def ohlc_key(row):
    return (row["open"], row["high"], row["low"], row["close"])


def norm_num(v):
    try:
        f = float(v)
        return str(int(f)) if f == int(f) else str(f)
    except (TypeError, ValueError):
        return str(v)


def run(root, stamp, pairs_path):
    root = Path(root)
    pairs_raw = Path(pairs_path).read_bytes()

    sessions = {}
    for r in csv.DictReader(io.StringIO((root / SESSIONS).read_text(encoding="utf-8-sig"))):
        sessions[r["trade_date"]] = r["status"]

    sid_by_symbol = {}
    for r in csv.DictReader(io.StringIO((root / MASTER).read_text(encoding="utf-8-sig"))):
        sid_by_symbol[r["symbol"]] = r["security_id"]

    # (symbol, date) -> {source_id: set of ohlc tuples}
    pool = {}
    cand_files = sorted((root / "evidence").glob(CANDIDATES_GLOB.format(stamp=stamp)))
    if not cand_files:
        raise SystemExit(f"no candidate files matching {CANDIDATES_GLOB.format(stamp=stamp)}")
    for cand_path in cand_files:
        with cand_path.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["price_basis"] != "raw":
                    continue
                pool.setdefault((r["symbol"], r["trade_date"]), {}).setdefault(
                    r["source_id"], set()).add(ohlc_key(r))

    verdicts = Counter()
    out_rows = []
    with open(pairs_path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            symbol = r["symbol"].strip()
            prev_d, curr_d = r["previous_date"].strip(), r["current_date"].strip()
            try:
                sig = ast.literal_eval(r["ohlcv"])
            except (ValueError, SyntaxError):
                sig = {}
            sig_ohlc = tuple(str(sig.get(k, "")) for k in ("Open", "High", "Low", "Close"))

            per = {}
            for label, d in (("previous", prev_d), ("current", curr_d)):
                srcs = pool.get((symbol, d), {})
                agreeing = sorted(s for s, keys in srcs.items() if sig_ohlc in keys)
                per[label] = {
                    "session": sessions.get(d, "NOT_IN_CALENDAR"),
                    "sources": ",".join(agreeing),
                    "count": sum(len(v) for v in srcs.values()),
                    "agreeing": len(agreeing),
                }

            p_sess, c_sess = per["previous"]["session"], per["current"]["session"]
            CLOSED = ("VERIFIED_CLOSED", "VERIFIED_EXCEPTIONAL_CLOSED")
            p_closed = p_sess in CLOSED
            c_closed = c_sess in CLOSED
            p_gap = p_sess == "NOT_IN_CALENDAR"
            c_gap = c_sess == "NOT_IN_CALENDAR"
            if p_closed and not c_closed and not c_gap:
                verdict = "SUSPECT_PREVIOUS_NON_SESSION"
            elif c_closed and not p_closed and not p_gap:
                verdict = "SUSPECT_CURRENT_NON_SESSION"
            elif p_closed and c_closed:
                verdict = "BOTH_NON_SESSION_REVIEW"
            elif p_gap or c_gap:
                verdict = "CALENDAR_COVERAGE_GAP_REVIEW"
            elif per["previous"]["agreeing"] != per["current"]["agreeing"]:
                loser = "previous" if per["previous"]["agreeing"] < per["current"]["agreeing"] else "current"
                verdict = f"SUSPECT_{loser.upper()}_CONTRADICTED"
            else:
                verdict = "UNRESOLVED_REVIEW"
            verdicts[verdict] += 1

            out_rows.append({
                "symbol": symbol, "security_id": sid_by_symbol.get(symbol, ""),
                "previous_date": prev_d, "current_date": curr_d,
                "signature_open": sig.get("Open", ""), "signature_high": sig.get("High", ""),
                "signature_low": sig.get("Low", ""), "signature_close": sig.get("Close", ""),
                "signature_volume": sig.get("Volume", ""),
                "previous_session": p_sess, "current_session": c_sess,
                "previous_ohlc_sources": per["previous"]["sources"],
                "current_ohlc_sources": per["current"]["sources"],
                "previous_candidate_count": per["previous"]["count"],
                "current_candidate_count": per["current"]["count"],
                "verdict": verdict, "review_reason": r.get("review_reason", ""),
            })

    out_path = root / f"evidence/repeat_pair_adjudication_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=OUT_FIELDS)
    w.writeheader()
    w.writerows(out_rows)
    data = buf.getvalue().encode()
    out_path.write_bytes(data)

    summary = {
        "kind": "repeat_pair_adjudication",
        "stamp": stamp,
        "pairs_csv": str(Path(pairs_path)),
        "pairs_sha256": hashlib.sha256(pairs_raw).hexdigest(),
        "pairs_rows": len(out_rows),
        "candidates": [p.relative_to(root).as_posix() for p in cand_files],
        "sessions_feed": SESSIONS,
        "verdicts": dict(verdicts),
        "admitted_records": 0,
        "note": "Review-only adjudication. Quarantine feeds are unchanged; verdicts prioritize upstream row-level review and never admit records.",
    }
    sum_path = root / f"evidence/repeat_pair_adjudication_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(out_path.relative_to(root)), "summary": str(sum_path.relative_to(root)),
            "pairs": len(out_rows), "verdicts": dict(verdicts)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    p.add_argument("--pairs", required=True, type=Path,
                   help="repeated_adjacent_ohlcv_candidates.csv from artifact 14985599288")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp, a.pairs), indent=2))


if __name__ == "__main__":
    main()
