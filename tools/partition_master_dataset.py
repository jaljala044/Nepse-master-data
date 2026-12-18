"""Partition admission candidates into master-dataset buckets (spec §10/P8).

Joins evidence/admission_candidates_<set>_<stamp>.csv (OHLCV + provenance)
with evidence/admission_tier_assignments_<set>_<stamp>.csv (tier/reasons)
on (candidate_set, symbol, trade_date, price_basis) and writes year-
partitioned CSVs:

  A_VERIFIED_PENDING_RELEASE      -> verified/ohlcv/daily/ohlcv_verified_YYYY.csv
  B_CROSS_SOURCE_VALIDATED_RESEARCH, C_PARTIALLY_VERIFIED_DEVELOPMENT
                                 -> partially_verified/ohlcv/ohlcv_partial_YYYY.csv
  D_QUARANTINED                   -> quarantine/ohlcv_quarantined_YYYY.csv

Admitted records remain 0 — these are verification-status partitions,
not production admission. Raw candidates are untouched.
"""
import argparse
import csv
import io
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from history_boundary import record_in_window

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-11-29"
SETS = ["chukul_history", "exception_ledger", "nepse_official",
        "sharesansar_history"]

TIER_DIR = {
    "A_VERIFIED_PENDING_RELEASE": ("verified/ohlcv/daily", "ohlcv_verified"),
    "B_CROSS_SOURCE_VALIDATED_RESEARCH": ("partially_verified/ohlcv", "ohlcv_partial"),
    "C_PARTIALLY_VERIFIED_DEVELOPMENT": ("partially_verified/ohlcv", "ohlcv_partial"),
    "D_QUARANTINED": ("quarantine", "ohlcv_quarantined"),
}
OUT_FIELDS = ["security_id", "symbol", "trade_date", "open", "high", "low",
              "close", "volume", "price_basis", "candidate_set", "source_id",
              "provenance_ref", "tier", "reasons", "ato_classification",
              "verification_status"]


def run(root, stamp):
    root = Path(root)
    stamp = stamp or STAMP
    writers = {}
    counts = defaultdict(int)
    unmatched = 0
    for cs in SETS:
        cand_path = EVID / f"admission_candidates_{cs}_{stamp}.csv"
        asg_path = EVID / f"admission_tier_assignments_{cs}_{stamp}.csv"
        if not cand_path.is_file() or not asg_path.is_file():
            continue
        tiers = {}
        with asg_path.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                tiers[(r["symbol"], r["trade_date"], r["price_basis"])] = (
                    r["tier"], r.get("reasons", ""), r.get("ato_classification", ""))
        with cand_path.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                key = (r["symbol"], r["trade_date"], r["price_basis"])
                t = tiers.get(key)
                if t is None:
                    unmatched += 1
                    continue
                tier, reasons, ato = t
                if record_in_window(r["trade_date"]):
                    counts["EXCLUDED_PRE_2015"] += 1
                    continue
                sub, prefix = TIER_DIR[tier]
                year = r["trade_date"][:4]
                wkey = (sub, prefix, year)
                if wkey not in writers:
                    out = root / sub / f"{prefix}_{year}.csv"
                    out.parent.mkdir(parents=True, exist_ok=True)
                    fh = out.open("w", newline="")
                    w = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
                    w.writeheader()
                    writers[wkey] = (fh, w)
                fh, w = writers[wkey]
                w.writerow({
                    "security_id": r["security_id"], "symbol": r["symbol"],
                    "trade_date": r["trade_date"], "open": r["open"],
                    "high": r["high"], "low": r["low"], "close": r["close"],
                    "volume": r["volume"], "price_basis": r["price_basis"],
                    "candidate_set": r["candidate_set"],
                    "source_id": r["source_id"],
                    "provenance_ref": r["provenance_ref"], "tier": tier,
                    "reasons": reasons, "ato_classification": ato,
                    "verification_status": tier,
                })
                counts[tier] += 1
    for fh, _ in writers.values():
        fh.close()
    summary = {"kind": "master_partition", "stamp": stamp,
               "counts": dict(counts), "unmatched_rows": unmatched,
               "files": sorted(str(k) for k in writers),
               "admitted_records": 0}
    (root / "reports/master_partition_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--stamp", default=None)
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
