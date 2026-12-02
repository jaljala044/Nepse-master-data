#!/usr/bin/env python3
"""Agent-4 T08/T04 — downstream consumer integration execution (v2).

Runs the C26–C29 authenticated adjustment path against real verified
bars with (a) a properly HMAC-signed SYNTHETIC demo event and (b) an
unauthenticated DECLARED_UNATTESTED event, then emits executable
contract blocks for Agents 2, 3, 7, 8. Demo signatures use an ephemeral
test key — they prove the gate mechanics, not real approvals.
All outputs research-only; admitted_records=0.
"""
import csv
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from p_agent4_authenticated_adjustment import (  # noqa: E402
    authenticated_adjust, make_test_approval, load_keyring)

EV = ROOT / "evidence"
OUT = EV / "p_agent4_consumer_integration_2026-12-02.json"
BARS = ROOT / "verified/ohlcv/by_symbol/AHL.csv"
TODAY = date(2026, 12, 2)
CUTOFF = "2026-12-02T00:00:00+00:00"
DEMO_KEY = b"agent4-demo-key-not-an-operator-key-0001"


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def demo_payload(**kw):
    import p_agent4_authenticated_adjustment as m
    p = {
        "security_id": "9150", "symbol": "AHL", "event_type": "BONUS",
        "effective_date": "2024-06-16",
        "announcement_date": "2024-05-01T00:00:00+00:00",
        "publication_date": "2024-05-02T00:00:00+00:00",
        "book_close_date": None, "acquired_at": "2024-12-01T00:00:00+00:00",
        "quantity_ratio": "0.25", "unit": "ratio",
        "factor": round(1 / 1.25, 10), "factor_authority": "THEORETICAL",
        "subscription_price": None, "reference_price": None,
        "source_hashes": {"demo_bars": {
            "path": "verified/ohlcv/by_symbol/AHL.csv",
            "sha256": sha256_file(BARS)}},
        "status": "APPROVED", "methodology": "synthetic_demo_not_real_ca",
    }
    p.update(kw)
    return p


def main():
    rows = list(csv.DictReader(open(BARS, newline="", encoding="utf-8-sig")))
    # v4 row gates: certified adjustment requires availability timestamp
    # and byte-verified source evidence. The verified bars file IS the
    # byte-verifiable container of each observation; availability = the
    # dataset verification stamp (2026-11-29). Rows are copied, never
    # mutated on disk.
    bars_sha = sha256_file(BARS)
    for r in rows:
        r["available_at"] = "2026-11-29T00:00:00+00:00"
        r["source_bytes"] = {"path": "verified/ohlcv/by_symbol/AHL.csv",
                             "sha256": bars_sha}
    keyring = {"k_demo": DEMO_KEY}
    kid = "k_demo"
    # sign with key whose public id matches keyring entry
    import p_agent4_authenticated_adjustment as m
    real_kid = m._p154mod().key_id(DEMO_KEY)
    keyring = {real_kid: DEMO_KEY}

    pl = demo_payload()
    appr = make_test_approval(pl, DEMO_KEY)
    eligible = {"symbol": "AHL", "event_type": "BONUS",
                "effective_date": "2024-06-16", "event_date": "2024-06-16",
                "quantity_ratio": "0.25", "factor": pl["factor"],
                "approval": appr, "demo_synthetic": True}
    blocked = {"symbol": "AHL", "event_type": "BONUS",
               "effective_date": "2024-06-16", "event_date": "2024-06-16",
               "quantity_ratio": "0.5", "factor": round(1 / 1.5, 10),
               "verification_status": "DECLARED_UNATTESTED",
               "unit_verified": False, "source_sha256": "b" * 64,
               "available_at": "2024-05-01T00:00:00+00:00"}
    out, rep = authenticated_adjust(rows, [eligible, blocked],
                                    decision_cutoff=CUTOFF,
                                    keyring=keyring)
    adjusted = [r for r in out if "close_raw" in r]
    demo = {
        "bars_file": str(BARS.relative_to(ROOT)),
        "bars_sha256": sha256_file(BARS), "bars_rows": len(rows),
        "decision_cutoff": CUTOFF,
        "eligible_event": {"label": "signed_synthetic_demo",
                           "factor_authority": "THEORETICAL",
                           "note": "ephemeral demo key — proves gate "
                                   "mechanics, NOT a real approval"},
        "blocked_event": {"label": "DECLARED_UNATTESTED_no_approval"},
        "authentication": rep["authentication"],
        "rows_adjusted": rep["rows_adjusted"],
        "rows_rejected": rep.get("rows_rejected", {}),
        "pit_rows_dropped": rep.get("pit_rows_dropped", 0),
        "unresolved_boundaries": rep.get("unresolved_boundaries", []),
        "sample_adjusted_row": adjusted[0] if adjusted else None,
        "raw_preserved": all("close_raw" in r for r in adjusted),
    }
    contracts = {
        "agent2_scanner_indicators": {
            "may_use": "adjusted research overlay from C26-C29 "
                       "authenticated events only",
            "must_not": "authorize BUY on THEORETICAL-factor overlays or "
                        "unresolved-boundary symbols; overwrite raw",
            "artifact": "tools/p_agent4_authenticated_adjustment.py"},
        "agent3_backtesting": {
            "may_use": "as_of reconstruction requires decision_cutoff "
                       "+ publication_date<=cutoff; strict_pit drops "
                       "future rows",
            "must_not": "leak events published after cutoff"},
        "agent7_price_basis": {
            "may_use": "field clearance RAW_COMPARABLE = raw-vs-raw "
                       "only",
            "artifact": "evidence/p_agent4_field_correction_clearance_v4_"
                        "2026-12-02.json"},
        "agent8_record_certification": {
            "may_use": "hash-bound inputs + operator keyring approvals "
                       "(P154 scheme, p167ca.v1)",
            "input_hashes": {
                "june26_clearance": sha256_file(
                    EV / "p_agent4_june26_ca_clearance_2026-12-02.json"),
                "field_clearance": sha256_file(
                    EV / "p_agent4_field_correction_clearance_v4_2026-12-02"
                    ".json"),
                "consolidated_events": sha256_file(
                    EV / "p_agent4_ca_consolidated_events_2026-12-02.json"),
            }},
    }
    doc = {"artifact": "p_agent4_consumer_integration",
           "generated": "2026-12-02", "agent": 4, "task": "T04/C35",
           "engine_version": "p167ca.v1",
           "live_demo": demo, "consumer_contracts": contracts,
           "admitted_records": 0}
    OUT.write_text(json.dumps(doc, indent=1, default=str))
    print(json.dumps({"demo_rows_adjusted": rep["rows_adjusted"],
                      "rejected": rep["authentication"]["events_rejected"],
                      "unresolved": rep["unresolved_boundaries"],
                      "out": str(OUT)}, indent=1))


if __name__ == "__main__":
    main()
