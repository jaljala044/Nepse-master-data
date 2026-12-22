"""NEPSE official field-level resolution for exception-ledger keys.

Joins exception-ledger keys whose dates fall inside the pinned official
`today-price` capture (scanner repo
`data/evidence/raw/nepse/price-volume-history/2026-11-29/`, window
2025-11-27→2026-11-27, per-file SHA-256 in capture-report.json) against
the exchange's own open/high/low/close/previousDayClose fields.

For every key this emits a per-field verdict: which ledger fields equal
the official values, which equal previousDayClose (the classic
open-field misassignment behind the ATO geometry exceptions), and which
match nothing. NEPSE openPrice is the official opening price including
the pre-open auction, so it is the primary evidence the floorsheet
trade-print join could not supply.

The ledger-side systemic pattern documented upstream (commit 7352ddb:
1,284/1,329 keys have open == previous_observed_close and 1,325
open_outside_range) is carried into the output: each row also emits the
ledger's previous_observed_close, its open_equals_previous_close /
open_outside_range flags, ato_status, and a prev_close_verdict comparing
ledger previous_observed_close against the official
previousDayClosePrice. That verdict tests whether the ledger's
carried-forward value is the same number the exchange reports as the
prior close — the field-level repair candidate named in the finding.

Review-only field certification: nothing is admitted, no ledger row is
modified, and a MATCH verdict still requires the independent release
gate before any production use.
"""
import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

LEDGER = "evidence/ohlcv_exception_recovery_ledger_2026-11-28.csv"
PV_DIR = (Path(__file__).resolve().parent.parent.parent
          / "nepse-elite-ai-scanner-pro" / "data" / "evidence" / "raw"
          / "nepse" / "price-volume-history" / "2026-11-29")
CAPTURE_REPORT = PV_DIR / "capture-report.json"
FIELDS = ["symbol", "date", "official_open", "official_high",
          "official_low", "official_close", "official_prev_close",
          "official_volume", "ledger_open", "ledger_high", "ledger_low",
          "ledger_close", "ledger_previous_observed_close",
          "ledger_open_equals_previous_close", "ledger_open_outside_range",
          "ato_status", "open_verdict", "high_verdict", "low_verdict",
          "close_verdict", "prev_close_verdict", "key_verdict",
          "response_sha256"]


def _num(v):
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def load_day(day):
    path = PV_DIR / f"{day}-response-body.bin"
    if not path.is_file():
        return None, None
    doc = json.loads(path.read_text())
    rows = {r.get("symbol"): r for r in doc.get("content", [])}
    return rows, hashlib.sha256(path.read_bytes()).hexdigest()


def verdict(field_ledger, official, prev_close):
    lv, ov = _num(field_ledger), _num(official)
    if lv is None or ov is None:
        return "MISSING"
    if lv == ov:
        return "MATCH_OFFICIAL"
    if prev_close is not None and lv == _num(prev_close):
        return "MATCH_PREV_CLOSE"
    return "MISMATCH"


def run(root, stamp):
    root = Path(root)
    ledger = list(csv.DictReader(
        io.StringIO((root / LEDGER).read_text(encoding="utf-8-sig"))))
    # capture report pins each response body by sha256
    report = json.loads(CAPTURE_REPORT.read_text())
    pinned = {d["business_date"]: d["response_sha256"]
              for d in report.get("day_reports", [])}

    day_cache = {}
    out_rows = []
    verdicts = Counter()
    for r in ledger:
        day, sym = r["date"], r["symbol"]
        if day not in day_cache:
            day_cache[day] = load_day(day)
        rows, sha = day_cache[day]
        official = rows.get(sym) if rows else None
        if official is None:
            out_rows.append({"symbol": sym, "date": day,
                             "key_verdict": "NO_OFFICIAL_ROW"})
            verdicts["NO_OFFICIAL_ROW"] += 1
            continue
        if pinned.get(day) and sha != pinned[day]:
            out_rows.append({"symbol": sym, "date": day,
                             "key_verdict": "RESPONSE_HASH_MISMATCH"})
            verdicts["RESPONSE_HASH_MISMATCH"] += 1
            continue
        ov = {"open": official.get("openPrice"), "high": official.get("highPrice"),
              "low": official.get("lowPrice"), "close": official.get("closePrice")}
        pv = official.get("previousDayClosePrice")
        v = {f: verdict(r[f], ov[f], pv) for f in ("open", "high", "low", "close")}
        pvc = verdict(r.get("previous_observed_close"), pv, None)
        if all(x == "MATCH_OFFICIAL" for x in v.values()):
            kv = "FULL_OFFICIAL_MATCH"
        elif v["open"] == "MATCH_PREV_CLOSE" and all(
                v[f] == "MATCH_OFFICIAL" for f in ("high", "low", "close")):
            kv = "OPEN_IS_PREV_CLOSE_OTHER_FIELDS_MATCH"
        elif sum(x == "MATCH_OFFICIAL" for x in v.values()) == 3:
            kv = "THREE_FIELD_OFFICIAL_MATCH"
        elif sum(x == "MATCH_OFFICIAL" for x in v.values()) == 2:
            kv = "TWO_FIELD_OFFICIAL_MATCH"
        elif sum(x == "MATCH_OFFICIAL" for x in v.values()) == 1:
            kv = "ONE_FIELD_OFFICIAL_MATCH"
        else:
            kv = "NO_FIELD_MATCH"
        verdicts[kv] += 1
        out_rows.append({
            "symbol": sym, "date": day,
            "official_open": ov["open"], "official_high": ov["high"],
            "official_low": ov["low"], "official_close": ov["close"],
            "official_prev_close": pv,
            "official_volume": official.get("totalTradedQuantity"),
            "ledger_open": r["open"], "ledger_high": r["high"],
            "ledger_low": r["low"], "ledger_close": r["close"],
            "ledger_previous_observed_close": r.get("previous_observed_close", ""),
            "ledger_open_equals_previous_close": r.get("open_equals_previous_close", ""),
            "ledger_open_outside_range": r.get("open_outside_range", ""),
            "ato_status": r.get("ato_status", ""),
            "open_verdict": v["open"], "high_verdict": v["high"],
            "low_verdict": v["low"], "close_verdict": v["close"],
            "prev_close_verdict": pvc,
            "key_verdict": kv, "response_sha256": sha,
        })

    csv_path = root / f"evidence/nepse_official_field_resolution_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    w.writerows(out_rows)
    data = buf.getvalue().encode()
    csv_path.write_bytes(data)

    covered = sum(1 for r in out_rows if r.get("key_verdict") not in (None, "NO_OFFICIAL_ROW"))
    summary = {
        "kind": "nepse_official_field_resolution", "stamp": stamp,
        "ledger": LEDGER, "ledger_keys": len(ledger),
        "official_source": "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY today-price",
        "coverage_window": report.get("window"),
        "keys_with_official_row": covered,
        "verdicts": dict(verdicts),
        "prev_close_verdicts": dict(Counter(
            r.get("prev_close_verdict") for r in out_rows
            if r.get("prev_close_verdict"))),
        "open_equals_previous_close_keys": sum(
            1 for r in out_rows
            if r.get("ledger_open_equals_previous_close") == "true"),
        "csv": csv_path.name, "csv_sha256": hashlib.sha256(data).hexdigest(),
        "admitted_records": 0,
        "note": "Review-only field certification against the pinned official "
                "capture. MATCH verdicts are evidence, not admission; the "
                "independent release gate still applies.",
    }
    sum_path = root / f"evidence/nepse_official_field_resolution_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "summary": str(sum_path.relative_to(root)),
            "keys": len(ledger), "covered": covered,
            "verdicts": dict(verdicts)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
