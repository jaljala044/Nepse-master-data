#!/usr/bin/env python3
"""P136 follow-on: per-symbol hidden-first-trade suspects.

Joins the floorsheet coverage audit (`missing_equity_symbols.csv`,
`date_comparison.csv`) with the P131 sweep rows to find equities whose
[coverage_start, earliest_observed] window contains dates where the
kaggle file was proven incomplete (equity symbols present in the
rajeevpaudel lineage but absent from kaggle) or mislabeled
(WRONG_CONTENT dates). On such dates a symbol's earlier trades could be
invisible, so its observed first-trade date may be falsely late.

Emits `hidden_first_trade_suspects.csv` + `hidden_first_trade_suspects.json`.
Review-only: admitted_records=0.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "evidence/kaggle_floorsheet_coverage_audit_2026-11-30"
SWEEP = ROOT / "evidence/p131_lifecycle_first_trade_sweep_2026-11-30/symbol_level_first_trade_sweep.csv"
OUT_CSV = AUDIT / "hidden_first_trade_suspects.csv"
OUT_JSON = AUDIT / "hidden_first_trade_suspects.json"
STAMP = "2026-11-30"
DEFECT_CLASSES = {"SYMBOLS_MISSING", "ROWS_UNDERCOUNT", "WRONG_CONTENT"}


def main() -> int:
    missing = defaultdict(set)   # date -> symbols absent from kaggle but in rp
    wrong_dates = set()
    with open(AUDIT / "missing_equity_symbols.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["class"] in DEFECT_CLASSES:
                missing[r["trade_date"]].add(r["symbol"])
    with open(AUDIT / "date_comparison.csv", newline="") as f:
        for r in csv.DictReader(f):
            if r["class"] == "WRONG_CONTENT":
                wrong_dates.add(r["trade_date"])

    rows = []
    counts = defaultdict(int)
    for r in csv.DictReader(open(SWEEP, newline="", encoding="utf-8-sig")):
        sym = r["symbol"]
        cand = r["earliest_observed_positive_volume_date"]
        start = r["coverage_start"]
        if not cand or not start:
            continue
        hidden = sorted(d for d, syms in missing.items() if start <= d < cand and sym in syms)
        wrong_in_window = sorted(d for d in wrong_dates if start <= d < cand)
        if not hidden and not wrong_in_window:
            continue
        rows.append({
            "symbol": sym,
            "coverage_start": start,
            "earliest_observed_positive_volume_date": cand,
            "tier": r["tier"],
            "proposed_first_executed_trade_date": r["proposed_first_executed_trade_date"],
            "hidden_missing_dates": "|".join(hidden),
            "hidden_missing_date_count": len(hidden),
            "wrong_content_dates_in_window": "|".join(wrong_in_window),
            "risk": (
                "FALSE_LATE_FIRST_TRADE_POSSIBLE" if hidden else
                "OBSERVATION_POLLUTION_ONLY" if wrong_in_window else ""
            ),
        })
        counts["suspect_rows"] += 1
        if hidden:
            counts["with_hidden_missing_dates"] += 1
        if wrong_in_window:
            counts["with_wrong_content_dates"] += 1
        if r["proposed_first_executed_trade_date"]:
            counts["proposals_affected"] += 1

    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["symbol"])
        w.writeheader()
        w.writerows(rows)
    summary = {
        "kind": "hidden_first_trade_suspects",
        "stamp": STAMP,
        "inputs": [
            "evidence/kaggle_floorsheet_coverage_audit_2026-11-30/missing_equity_symbols.csv",
            "evidence/kaggle_floorsheet_coverage_audit_2026-11-30/date_comparison.csv",
            "evidence/p131_lifecycle_first_trade_sweep_2026-11-30/symbol_level_first_trade_sweep.csv",
        ],
        "counts": dict(counts),
        "admitted_records": 0,
        "note": "hidden_missing_dates = defective dates inside the symbol's coverage window where the symbol traded in the rajeevpaudel lineage but was absent from the kaggle file — a genuinely earlier first trade could be invisible. wrong_content_dates = mislabeled-file dates in window (rows are wrong-session data; the true session is also absent from kaggle).",
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["counts"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
