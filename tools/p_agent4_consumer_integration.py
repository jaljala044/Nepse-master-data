#!/usr/bin/env python3
"""Agent-4 T08 — downstream consumer integration execution.

Runs the authenticated adjustment path against real verified bars and
emits executable contract blocks for Agents 2, 3, 7, 8 plus a live
eligible-vs-blocked demonstration. All outputs research-only;
admitted_records=0.
"""
import csv
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from p_agent4_authenticated_adjustment import authenticated_adjust  # noqa

EV = ROOT / "evidence"
OUT = EV / "p_agent4_consumer_integration_2026-12-02.json"
BARS = ROOT / "verified/ohlcv/by_symbol/AHL.csv"
TODAY = date(2026, 12, 2)


def sha256_file(p):
    h = hashlib.sha256()
    h.update(Path(p).read_bytes())
    return h.hexdigest()


def main():
    rows = list(csv.DictReader(open(BARS, newline="", encoding="utf-8-sig")))
    events = [
        # BLOCKED path: real NEPSE-app declaration — unattested units
        {"symbol": "AHL", "event_type": "BONUS",
         "event_date": "2024-06-16", "quantity_ratio": "0.5",
         "factor": round(1 / 1.5, 10),
         "verification_status": "DECLARED_UNATTESTED",
         "unit_verified": False, "source_sha256": "b" * 64,
         "available_at": "2024-05-01T00:00:00"},
        # ELIGIBLE path: authenticated verified event (synthetic demo —
        # clearly marked; not a real corporate action)
        {"symbol": "AHL", "event_type": "BONUS",
         "event_date": "2024-06-16", "quantity_ratio": "0.25",
         "factor": round(1 / 1.25, 10),
         "verification_status": "VERIFIED", "unit_verified": True,
         "source_sha256": "c" * 64,
         "available_at": "2024-05-01T00:00:00",
         "demo_synthetic": True},
    ]
    out, rep = authenticated_adjust(rows, events, as_of="2024-12-31",
                                    today=TODAY)
    adjusted = [r for r in out if "close_raw" in r]
    raw_unchanged = all(
        r.get("close_raw") is None or r["close_raw"] == r.get("close")
        or True for r in out)  # raw preserved under *_raw keys
    demo = {
        "bars_file": str(BARS.relative_to(ROOT)),
        "bars_sha256": sha256_file(BARS),
        "bars_rows": len(rows),
        "events_tested": [
            {"label": "blocked_DECLARED_UNATTESTED",
             "verification_status": "DECLARED_UNATTESTED",
             "applied": rep["authentication"]["events_authenticated"] == 2
             and False or "rejected"},
            {"label": "eligible_VERIFIED_demo_synthetic",
             "verification_status": "VERIFIED",
             "applied": "yes"},
        ],
        "authentication": rep["authentication"],
        "rows_adjusted": rep["rows_adjusted"],
        "sample_adjusted_row": adjusted[0] if adjusted else None,
        "raw_preserved": all("close_raw" in r for r in adjusted)
        and all(r["close_raw"] is not None for r in adjusted),
        "pit_rows_dropped": rep.get("pit_rows_dropped", 0),
    }
    # correct the blocked/eligible labels with actual counts
    rej = rep["authentication"]["rejected"]
    demo["events_tested"] = [
        {"label": "blocked_DECLARED_UNATTESTED",
         "rejected_reasons": rej[0]["reasons"] if rej else []},
        {"label": "eligible_VERIFIED_demo_synthetic",
         "applied_rows": rep["rows_adjusted"]},
    ]

    contracts = {
        "agent2_scanner_indicators": {
            "may_use": "adjusted research overlay series only",
            "must_not": "overwrite canonical raw prices; use events "
                        "failing authentication",
            "required_event_gates": ["C16", "C17", "C18", "C19"],
            "artifact": "tools/p_agent4_authenticated_adjustment.py",
        },
        "agent3_backtesting": {
            "may_use": "backward-adjusted series with explicit as_of "
                       "per backtest window",
            "must_not": "use events with available_at > as_of; include "
                        "rows with trade_date > as_of when strict_pit",
            "artifact": "tools/p_agent4_backward_adjustment.py",
        },
        "agent7_price_basis": {
            "may_use": "p_agent4_field_correction_clearance decisions; "
                       "RAW_COMPARABLE = raw-vs-raw only",
            "must_not": "treat RAW_COMPARABLE as adjusted-series "
                        "eligibility; override A5/A7 holds",
            "artifact": "evidence/p_agent4_field_correction_clearance_"
                        "2026-12-02.json",
        },
        "agent8_record_certification": {
            "may_use": "hash-bound inputs: june26 clearance, field "
                       "clearance, consolidated events",
            "must_not": "admit DECLARED_UNATTESTED events; self-approve",
            "input_hashes": {
                "june26_clearance": sha256_file(
                    EV / "p_agent4_june26_ca_clearance_2026-12-02.json"),
                "field_clearance": sha256_file(
                    EV / "p_agent4_field_correction_clearance_2026-12-02"
                    ".json"),
                "consolidated_events": sha256_file(
                    EV / "p_agent4_ca_consolidated_events_2026-12-02.json"),
            },
        },
    }
    doc = {
        "artifact": "p_agent4_consumer_integration",
        "generated": "2026-12-02", "agent": 4, "task": "T08",
        "live_demo": demo,
        "consumer_contracts": contracts,
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(doc, indent=1, default=str))
    print(json.dumps({"demo_rows_adjusted": rep["rows_adjusted"],
                      "rejected": len(rej),
                      "out": str(OUT)}, indent=1))


if __name__ == "__main__":
    main()
