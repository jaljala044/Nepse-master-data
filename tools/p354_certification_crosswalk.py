#!/usr/bin/env python3
"""P354 — certification gate reconciliation crosswalk.

Reconciles all 11,743 producer REVIEW_READY records across:

  P349 lifecycle/tradability reconciliation (this branch)
  P350 record-level factual certification (this branch)
  P351 turnover integration evidence (this branch)
  Agent-8 canonical_record_certification_2026-12-02s.csv
      (bundle staging_bundle_rel-2026-12-02n_2026-12-02s @6ce240a7)
  P344 turnover corroboration set (8,947 records)

Every record gets one row with ALL certification dimensions kept
explicitly separate — nothing is collapsed into a single boolean:

  price_volume_verification  source-payload hash-bound OHLCV values
  session_tradability        executed txn_count>0 on trade_date
  lifecycle_history          effective-dated listing/delisting evidence
  suspension_clearance       historical suspension registry status
                             (session-level tradability reported
                             separately — executed trades prove the
                             security traded THAT session, they do
                             not clear historical suspension status)
  ca_clearance               declared-CA window conflict status
                             (DECLARED_UNATTESTED events restrict;
                             absent coverage never clears)
  point_in_time              evidence available at decision time
  factual_completeness       all mandatory factual dimensions pass
  owner_authorization        human release-gate signature
  production_admission       admitted_records pipeline gate

Final dispositions:
  FULLY_CERTIFIED               every dimension VERIFIED (expected ~0:
                                unattested CA coverage + unverified
                                lifecycle history block it honestly)
  FACTUALLY_ELIGIBLE_OWNER_PENDING  factual dims pass, authorization
                                and residual lifecycle/CA research
                                restrictions remain open
  RESTRICTED                    one or more factual gates open
  QUARANTINED                   conflict/invalid evidence
  DEFER                         undecided owner-review default

Research-only: admitted_records=0.
"""
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P349 = ROOT / "evidence/p349_lifecycle_status_reconciliation_2026-12-03.json"
P350 = ROOT / "evidence/p350_record_factual_certification_2026-12-03.json"
P344 = ROOT / "evidence/p344_turnover_consumer_verify_2026-12-03.json"
A8_CSV = Path(
    "/Users/mac/Desktop/Nepse Elite V3.01/md-agent8-release/evidence/"
    "bundle_payload_staging_bundle_rel-2026-12-02n_2026-12-02s/"
    "certification/canonical_record_certification_2026-12-02s.csv")
OUT_CSV = ROOT / "evidence/p354_certification_crosswalk_2026-12-03.csv"
OUT_JSON = ROOT / "evidence/p354_certification_crosswalk_2026-12-03.json"


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    p349 = json.loads(P349.read_text())
    p350 = json.loads(P350.read_text())
    p349_by_key = {(r["date"], r["symbol"]): r for r in p349["records"]}
    p350_by_key = {(r["date"], r["symbol"]): r for r in p350["records"]}
    keys = sorted(p349_by_key)
    assert set(keys) == set(p350_by_key), "P349/P350 record sets diverged"

    # P344 corroborated turnover keys
    corr_keys = set()
    if P344.exists():
        d = json.loads(P344.read_text())
        for row in d.get("verified_records", d.get("records", [])):
            if isinstance(row, dict):
                corr_keys.add((row.get("trade_date") or row.get("date"),
                               row.get("symbol")))

    # Agent-8 certification rows for cohort keys
    a8 = {}
    with open(A8_CSV) as f:
        for r in csv.DictReader(f):
            a8[(r["trade_date"], r["symbol"])] = r

    dims = ["price_volume_verification", "session_tradability",
            "lifecycle_history", "suspension_clearance",
            "suspension_clearance_session", "ca_clearance",
            "point_in_time", "factual_completeness",
            "owner_authorization", "production_admission"]
    dim_counts = {d: Counter() for d in dims}
    dispo_counts = Counter()
    bypass = Counter()
    n_rows = 0

    with open(OUT_CSV, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["trade_date", "symbol", "security_id"] + dims +
                   ["open_gates", "advisory_flags", "agent8_certified",
                    "turnover_corroborated_p344", "final_disposition",
                    "evidence_refs"])
        for day, sym in keys:
            r349 = p349_by_key[(day, sym)]
            r350 = p350_by_key[(day, sym)]
            a8r = a8.get((day, sym))
            gates = r350.get("factual_gates_open", [])
            adv = r350.get("advisory_flags", [])

            # --- dimension values ---
            price_vol = "VERIFIED"  # hash-bound official payload,
            # REVIEW_READY source verification (p334/p339)
            sess_trad = ("PASS" if r349["lifecycle_status"]
                         == "CONFIRMED_TRADABLE" else "UNPROVEN")
            life_hist = ("VERIFIED" if r349.get(
                "lifecycle_evidence_status") ==
                "verified_primary_notice" else "UNVERIFIED")
            susp_hist = "UNVERIFIED"  # no suspension registry evidence
            susp_sess = ("PASS" if int(r349.get("executed_txn_count") or 0)
                         > 0 else "UNPROVEN")
            if "CA_WINDOW_CONFLICT" in gates:
                ca_clear = "CONFLICT_DECLARED_EVENT_IN_WINDOW"
            elif "CA_COVERAGE_ABSENT" in adv:
                ca_clear = "COVERAGE_ABSENT_UNATTESTED"
            else:
                ca_clear = "NO_DECLARED_EVENT_WINDOW_UNATTESTED"
            pit = (a8r["point_in_time"] if a8r else "NOT_CERTIFIED")
            factual = ("PASS" if r350["factually_eligible_pre_authorization"]
                       else "FAIL:" + ",".join(gates))
            owner = "NOT_GRANTED"
            prod = "BLOCKED"

            row = {d: v for d, v in zip(dims, [
                price_vol, sess_trad, life_hist, susp_hist, susp_sess,
                ca_clear, pit, factual, owner, prod])}
            for d in dims:
                dim_counts[d][row[d] if row[d] in ("VERIFIED", "PASS",
                                                  "UNVERIFIED", "UNPROVEN",
                                                  "NOT_CERTIFIED", "BLOCKED",
                                                  "NOT_GRANTED") else
                              row[d].split(":")[0]] += 1

            # --- disposition ---
            if gates:
                dispo = ("QUARANTINED" if any(
                    g.startswith("CONFLICT") for g in gates)
                    else "RESTRICTED")
            elif r350["factually_eligible_pre_authorization"]:
                dispo = "FACTUALLY_ELIGIBLE_OWNER_PENDING"
            else:
                dispo = "DEFER"
            # full certification requires every mandatory dim verified
            full = all(row[d] in ("VERIFIED", "PASS") for d in
                       ["price_volume_verification", "session_tradability",
                        "lifecycle_history", "suspension_clearance",
                        "ca_clearance", "point_in_time",
                        "factual_completeness"])
            if full:
                dispo = "FULLY_CERTIFIED"
            dispo_counts[dispo] += 1

            # P349-gate bypass accounting for the 7,574
            if r350["factually_eligible_pre_authorization"]:
                for g in r349.get("factual_gates_open", []):
                    bypass[g] += 1
                for fl in adv:
                    if fl.startswith("LIFECYCLE"):
                        bypass["ADVISORY:" + fl] += 1

            refs = []
            if (day, sym) in corr_keys:
                refs.append("p344_turnover_corroboration")
            if a8r:
                refs.append("agent8_cert_2026-12-02s")
            refs.append("p349_lifecycle")
            refs.append("p350_factual")
            w.writerow([day, sym, r349.get("security_id", "")] +
                       [row[d] for d in dims] +
                       [";".join(gates), ";".join(adv),
                        "yes" if a8r else "no",
                        "yes" if (day, sym) in corr_keys else "no",
                        dispo, ";".join(refs)])
            n_rows += 1

    summary = {
        "artifact": "p354_certification_gate_reconciliation",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "cohort": "11,743 producer REVIEW_READY (44 sessions 2026-08-27..2026-11-27)",
        "input_digests_sha256": {
            "p349": sha256_file(P349), "p350": sha256_file(P350),
            "p344": sha256_file(P344) if P344.exists() else None,
            "agent8_certification_csv": sha256_file(A8_CSV)},
        "dimension_value_counts": {d: dict(c) for d, c in dim_counts.items()},
        "disposition_counts": dict(dispo_counts),
        "p350_eligible_p349_gate_carryover": dict(bypass),
        "agent8_certification_coverage": {
            "cohort_keys_with_agent8_row": sum(
                1 for k in keys if k in a8),
            "cohort_keys_without_agent8_row": sum(
                1 for k in keys if k not in a8),
            "note": ("non-equity scope (3,062) never enters canonical "
                     "certification; ~2,030 equity records lack Agent-8 "
                     "rows (identity/lifecycle depth gaps upstream)")},
        "separation_of_concerns": {
            "price_and_volume_verification": "hash-bound official payload",
            "session_tradability": "executed transactions that session",
            "historical_lifecycle_verification": "effective-dated evidence",
            "suspension_clearance": "historical registry — UNVERIFIED all",
            "corporate_action_clearance": "DECLARED_UNATTESTED never clears",
            "point_in_time": "Agent-8 dim where certified",
            "factual_completeness": "P350 mandatory-dim conjunction",
            "owner_authorization": "NOT_GRANTED all records",
            "production_admission": "BLOCKED all records"},
        "methodology": ("session-level executed trades establish "
                        "tradability for that security-session only; "
                        "they do not fabricate historical lifecycle or "
                        "suspension clearance"),
        "rows_written": n_rows,
        "financial": {"budget_usd": 0, "paid_services": "NONE"},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    OUT_JSON.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({"dispositions": dict(dispo_counts),
                      "rows": n_rows}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
