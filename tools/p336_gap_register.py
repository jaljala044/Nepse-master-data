#!/usr/bin/env python3
"""P336 — final historical gap register for the 32 remaining missing
sessions (2015-06-01..2020-08-30).

Each date is BLOCKED_EXTERNAL: srijan single-lineage daily bars exist,
but no independent floorsheet tape, no official OHLCV, no second
lineage. All previously exhausted acquisition methods are recorded;
no searches are repeated. Nothing is fabricated or estimated.

Research-only: admitted_records=0.
"""
import csv
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARCH = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
            "Nepse-master-data/data/staging")
P329 = ROOT / "evidence/p329_remaining_session_classification_2026-12-03.json"

ATTEMPTED = ["kaggle", "nepse_historical", "rajeevpaudel_floorsheet",
             "chukul_floorsheet", "huggingface_intraday",
             "mazinod13_samir_2026", "yonepse_gap_archive",
             "nepse_official_api", "sharesansar_history"]

REMAINING_OPTIONS = [
    "NEPSE official historical archive request (authorized channel)",
    "new archive discovery with transaction-level coverage",
    "exchange-published historical floorsheet product",
]

# scanner features gated by tape-level or multi-lineage evidence
TAPE_GATED_FEATURES = [
    "broker-level buy/sell flow", "transaction-count analytics",
    "intraday path / auction analysis", "odd-lot vs regular-lot split",
    "independent H/L/V/T corroboration",
]
BACKTEST_RULE = ("single-lineage srijan daily bars may support "
                 "daily-price research with LINEAGE_SINGLE_SOURCE "
                 "caveat; tape/broker/txn-count backtests are BLOCKED")


def srijan_symbols(day):
    p = ARCH / "srijan_nepse_data/daily" / day[:4] / f"{day}.csv"
    syms = []
    if p.exists():
        with open(p, newline="") as f:
            for r in csv.DictReader(f):
                if r.get("symbol"):
                    syms.append(r["symbol"])
    return syms


def main():
    p329 = json.loads(P329.read_text())
    cal_path = ROOT / "data" / "calendar" / "nepse_calendar.csv"
    cal = {}
    cands = list((ROOT / "data").rglob("*calendar*.csv"))
    if cands:
        with open(cands[0], newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "")[:10]
                if d:
                    cal[d] = r.get("status") or ""
    register = {"artifact": "p336_final_gap_register",
                "generated": "2026-12-03", "admitted_records": 0,
                "scope": "32 remaining missing sessions",
                "classification": "BLOCKED_EXTERNAL",
                "policy": "no repeated exhausted searches; no "
                          "fabricated OHLCV/transactions/broker data",
                "dates": []}
    for e in p329["remaining_32"]:
        day = e["date"]
        wd = date.fromisoformat(day).strftime("%A")
        syms = srijan_symbols(day)
        cal_status = cal.get(day, "NOT_IN_CALENDAR")
        register["dates"].append({
            "date": day,
            "weekday": wd,
            "verified_trading_status": (
                f"OBSERVED_TRADING_{len(syms)}_SRIJAN_ROWS_"
                "SINGLE_LINEAGE" if syms else
                "UNVERIFIED_NO_OBSERVATIONS"),
            "calendar_status": cal_status,
            "available_source_observations": {
                "srijan_daily_bars": len(syms),
                "official_ohlcv": 0,
                "floorsheet_transactions": 0,
                "independent_second_lineage": 0},
            "missing_evidence": [
                "transaction-level floorsheet tape",
                "official NEPSE OHLCV (API rejects pre-2026)",
                "independent price lineage corroboration"],
            "previously_attempted": ATTEMPTED,
            "remaining_authorized_options": REMAINING_OPTIONS,
            "affected_securities": {"count": len(syms),
                                    "symbols": syms},
            "affected_scanner_features": TAPE_GATED_FEATURES,
            "backtesting_restrictions": BACKTEST_RULE,
            "affected_200_session_eligibility":
                "window containing this date cannot reach "
                "200-session continuous eligibility",
        })
    out = ROOT / "evidence/p336_gap_register_2026-12-03.json"
    out.write_text(json.dumps(register, indent=1))
    # compact CSV companion: one row per date
    csv_path = ROOT / "evidence/p336_gap_register_2026-12-03.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "weekday", "srijan_rows",
                    "calendar_status", "classification",
                    "missing_evidence"])
        for d in register["dates"]:
            w.writerow([d["date"], d["weekday"],
                        d["available_source_observations"]
                        ["srijan_daily_bars"], d["calendar_status"],
                        "BLOCKED_EXTERNAL",
                        ";".join(d["missing_evidence"])])
    print(json.dumps({"dates": len(register["dates"]),
                      "out": str(out), "csv": str(csv_path),
                      "admitted_records": 0}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
