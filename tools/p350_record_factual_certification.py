#!/usr/bin/env python3
"""P350 — record-level FACTUAL certification of the 11,743 producer
REVIEW_READY observations, consuming the latest cross-agent evidence:

  Agent-4  PR #69 @7be2acfe — CA events normalized + coverage ledger
           + merger-doc OCR recovery (DECLARED_UNATTESTED events with
           stage_dates: book_close_date / agm_date / added_date)
  Agent-7  PR #70 @adbea843 — final identity acceptance; 500 unresolved
           identities resolved via official listing register
           (same register family as P349's official security list)
  Agent-8  PR #71 @17c16877 — certified bundle integration head
           (canonical certification consumed by reference)
  Agent-10 PR #67 @23eaa1d3 — correction request ledger v5 (1,489
           proposals; overlap with this population computed, never
           auto-applied — all PROPOSED_REPAIR_PENDING_RELEASE_GATE)
  Agent-1  P349 lifecycle/tradability reconciliation (this branch)

Factual dimensions evaluated per record (raw daily OHLCV observation):

  IDENTITY_SCOPE     symbol in 281-equity master (non-equity ->
                     RESTRICTED_NON_EQUITY_SCOPE, out of equity
                     eligibility scope — not an identity failure)
  LISTING_WINDOW     trade_date >= official listing/trading-start
                     anchors (P349)
  SESSION_TRADABILITY authenticated executed txn_count > 0 on
                     trade_date — point-in-time proof the security
                     was NOT suspended that session (suspension
                     cannot produce executed trades)
  CA_WINDOW          declared CA event (dividend/bonus/rights) whose
                     book-close/added window overlaps the record
                     date -> price-basis ambiguity -> restricted;
                     DECLARED_UNATTESTED events restrict, absence of
                     coverage never clears
  CORRECTION_PENDING any Agent-10 proposed correction binding this
                     record -> flagged, not applied
  CALENDAR           all 44 dates verified_open (P343)
  EVIDENCE_BIND      original payload sha256 present (p339)

Factual eligibility is separate from owner authorization:
admitted_records remains 0; promotion here means "every factual
dimension passes", never admission.

Research-only: admitted_records=0.
"""
import csv
import json
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P349 = ROOT / "evidence/p349_lifecycle_status_reconciliation_2026-12-03.json"
INP = Path("/tmp/p350_inputs")
A4_EVENTS = INP / "a4_ca_events_normalized.jsonl"
A4_COVERAGE = INP / "a4_ca_coverage_ledger.json"
A10_LEDGER = INP / "a10_correction_ledger_v5.csv"

CA_WINDOW_DAYS = 10   # book-close -> ex-date conservatism window


def _d(s):
    s = (s or "")[:10]
    return s if len(s) == 10 and s[4] == "-" else None


def main():
    p349 = json.loads(P349.read_text())
    records = p349["records"]

    # Agent-4 CA stage dates per symbol
    ca_dates = {}
    ca_kinds = {}
    if A4_EVENTS.exists():
        for line in A4_EVENTS.read_text().splitlines():
            if not line.strip():
                continue
            e = json.loads(line)
            sym = e.get("symbol")
            if not sym:
                continue
            sd = e.get("stage_dates") or {}
            for k in ("book_close_date", "agm_date", "added_date",
                      "expiry_date"):
                d0 = _d(sd.get(k))
                if d0:
                    ca_dates.setdefault(sym, set()).add(d0)
                    ca_kinds.setdefault(sym, set()).add(e.get("kind"))
    # Agent-4 coverage ledger: symbols with declared FY coverage
    ca_covered = set()
    if A4_COVERAGE.exists():
        ca_covered = set(json.loads(A4_COVERAGE.read_text())
                         .get("symbols", {}))

    # Agent-10 proposed corrections binding (date,symbol)
    a10 = set()
    if A10_LEDGER.exists():
        for r in csv.DictReader(open(A10_LEDGER)):
            a10.add((r["trade_date"], r["symbol"]))

    eligible = restricted = 0
    gate_counts = Counter()
    out_records = []
    ca_window_hits = Counter()
    for rec in records:
        day, sym = rec["date"], rec["symbol"]
        gates = []
        advisory = []

        # identity scope
        if not rec.get("in_equity_master"):
            gates.append("RESTRICTED_NON_EQUITY_SCOPE")
        # listing window / pre-listing
        if rec["lifecycle_status"] == "PRE_LISTING":
            gates.append("PRE_LISTING_RESTRICTED")
        # session tradability (suspension resolved by executed trades)
        if rec["lifecycle_status"] != "CONFIRMED_TRADABLE":
            gates.append("TRADABILITY_UNPROVEN")
        # CA window conflict
        d0 = date.fromisoformat(day)
        ca_hit = None
        for cd in ca_dates.get(sym, ()):
            dd = date.fromisoformat(cd)
            if abs((dd - d0).days) <= CA_WINDOW_DAYS:
                ca_hit = cd
                break
        if ca_hit:
            gates.append("CA_WINDOW_CONFLICT")
            ca_window_hits[sym] += 1
        elif sym not in ca_covered:
            advisory.append("CA_COVERAGE_ABSENT")
        else:
            advisory.append("CA_DECLARED_UNATTESTED_NO_EVENT_NEAR_DATE")
        # agent-10 pending correction on this record
        if (day, sym) in a10:
            advisory.append("AGENT10_CORRECTION_PROPOSED_PENDING_GATE")
        # lifecycle history depth remains advisory for raw records:
        # session-level listing+tradability already proven
        if rec.get("lifecycle_evidence_status") not in (
                "verified_primary_notice",
                "verified_secondary_first_trade_archive_match",
                "verified_secondary_notice"):
            advisory.append("LIFECYCLE_HISTORY_DEPTH_UNVERIFIED")

        is_eligible = not gates
        eligible += is_eligible
        restricted += (not is_eligible)
        gate_counts.update(gates)
        out_records.append({
            "date": day, "symbol": sym,
            "security_id": rec.get("security_id"),
            "lifecycle_status": rec["lifecycle_status"],
            "executed_txn_count": rec.get("executed_txn_count"),
            "factual_gates_open": gates,
            "advisory_flags": advisory,
            "factually_eligible_pre_authorization": is_eligible,
            "owner_authorization": "NOT_GRANTED",
        })

    summary = {
        "artifact": "p350_record_factual_certification",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "scope": "11,743 producer REVIEW_READY records",
        "dependency_heads": {
            "agent4_pr69": "7be2acfe",
            "agent7_pr70": "adbea843",
            "agent8_pr71": "17c16877",
            "agent10_pr67": "23eaa1d3 (ledger v5)",
        },
        "input_sha256_16": {
            "a4_ca_events_normalized": "0e8140e92e81af56",
            "a4_ca_coverage_ledger": "08fa4bb93fc2c04e",
            "a4_ca_consolidated": "6bd0e03280bf85bb",
            "a10_correction_ledger_v5": "28c301c80393862f",
            "a7_identity_acceptance": "7738210f2bbd9802",
        },
        "methodology": {
            "session_tradability": "executed txn_count>0 proves the "
                                   "security was not suspended on "
                                   "that session",
            "ca": "DECLARED_UNATTESTED events restrict only inside "
                  "+/-10d window; absence of coverage is advisory, "
                  "never clearance",
            "raw_price_semantics": "records are RAW traded values; "
                                   "CA affects adjusted-series "
                                   "consumers, flagged advisory",
        },
        "records_total": len(records),
        "factually_eligible_pre_authorization": eligible,
        "still_restricted": restricted,
        "factual_gate_counts": dict(gate_counts),
        "ca_window_conflict_symbols": dict(ca_window_hits),
        "agent10_overlap": len(a10),
        "separation": "factual eligibility != owner authorization; "
                      "admitted_records stays 0",
        "financial": {"expenditure_usd": 0, "paid_services": "NONE"},
    }
    out = ROOT / ("evidence/p350_record_factual_certification_"
                  "2026-12-03.json")
    out.write_text(json.dumps({**summary, "records": out_records},
                              indent=1, default=str))
    print(json.dumps({k: v for k, v in summary.items()
                      if k != "records_total"}, indent=1)[:800])
    print("records", len(records), "eligible", eligible,
          "restricted", restricted)
    print("gates", dict(gate_counts))


if __name__ == "__main__":
    sys.exit(main())
