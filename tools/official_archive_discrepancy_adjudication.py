"""Adjudicate official-vs-archive OHLCV discrepancies field-by-field.

Reads evidence/official_archive_agreement_<stamp>.csv rows where
all_fields_match=false and classifies each:

- ARCHIVE_OPEN_IS_PREV_OFFICIAL_CLOSE: archive open equals the official
  close of the symbol's previous captured session (ATO/prev-close carry
  pattern seen in the exception ledger).
- OFFICIAL_OPEN_IS_PREV_ARCHIVE_CLOSE: mirror image.
- SINGLE_FIELD_DIFFERS:<field> / MULTI_FIELD_DIFFERS when no carry
  pattern explains the gap.

Emits evidence/official_archive_discrepancy_verdicts_<stamp>.csv and a
summary JSON. Research-only evidence; admission still needs the release
gate.
"""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

FIELDS = ("open", "high", "low", "close", "volume")


def _dec(v):
    try:
        return Decimal(v)
    except Exception:
        return None


def run(root, stamp):
    root = Path(root)
    ev = root / "evidence"
    agree_path = ev / f"official_archive_agreement_{stamp}.csv"
    off_path = ev / f"admission_candidates_nepse_official_{stamp}.csv"

    # official closes per symbol in date order for prev-session lookup
    official = defaultdict(list)
    with off_path.open(newline="") as f:
        for r in csv.DictReader(f):
            official[r["symbol"]].append(
                (r["trade_date"], _dec(r["close"])))
    for sym in official:
        official[sym].sort()

    def prev_official_close(sym, day):
        prev = None
        for d, c in official.get(sym, []):
            if d < day:
                prev = c
            else:
                break
        return prev

    verdicts = []
    counts = Counter()
    with agree_path.open(newline="") as f:
        for r in csv.DictReader(f):
            if r["all_fields_match"] == "true":
                continue
            sym, day = r["symbol"], r["trade_date"]
            off = {k: _dec(r[f"official_{k}"]) for k in FIELDS}
            arch = {k: _dec(r[f"archive_{k}"]) for k in FIELDS}
            diff_fields = tuple(k for k in FIELDS if off[k] != arch[k])
            poc = prev_official_close(sym, day)
            verdict = None
            if arch["open"] is not None and arch["open"] == poc:
                verdict = "ARCHIVE_OPEN_IS_PREV_OFFICIAL_CLOSE"
            elif len(diff_fields) == 1:
                verdict = f"SINGLE_FIELD_DIFFERS:{diff_fields[0]}"
            else:
                verdict = "MULTI_FIELD_DIFFERS"
            counts[verdict] += 1
            verdicts.append({
                "source_set": r["source_set"], "symbol": sym,
                "trade_date": day, "price_basis": r["price_basis"],
                "differing_fields": "|".join(diff_fields),
                "official_prev_close": "" if poc is None else str(poc),
                "verdict": verdict,
            })

    out_path = ev / f"official_archive_discrepancy_verdicts_{stamp}.csv"
    with out_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(verdicts[0].keys()) if verdicts
                           else ["source_set", "symbol", "trade_date",
                                 "price_basis", "differing_fields",
                                 "official_prev_close", "verdict"])
        w.writeheader()
        w.writerows(verdicts)

    summary = {
        "kind": "official_archive_discrepancy_verdicts", "stamp": stamp,
        "input": agree_path.name, "discrepancies": len(verdicts),
        "verdict_counts": dict(counts.most_common()),
        "csv": out_path.name,
        "csv_sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
        "admitted_records": 0,
        "note": "Field-level adjudication of official-vs-archive "
                "mismatches; verdicts are evidence for review, not "
                "admission.",
    }
    (ev / f"official_archive_discrepancy_verdicts_{stamp}.json").write_text(
        json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
