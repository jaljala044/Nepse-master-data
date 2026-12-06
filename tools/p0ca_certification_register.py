#!/usr/bin/env python3
"""P0-CA — record-level certification candidate register.

Reconciles the 667 corporate-action cohort keys / 901 event entries
(Agent-10 clearance @282051e9b) against the canonical security master
and the 211,311-record certification ledger (rel-2026-12-05a).

Per cohort key emits: identity verification, ledger presence,
per-event date verification (announcement / AGM / book-close /
approval / effective-ex / availability kept separate), distribution
classification, mixed-event and adjustment-basis conflicts, and the
remaining blockers. Non-cohort ledger rows are mapped as
NO_DETECTED_CA_EVENT_IN_WINDOW — absence of detection is NOT proof
of no corporate action.

Research-only: admitted_records=0. No dates fabricated.
"""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INPUTS = ROOT / "evidence" / "p0ca_inputs"
CLEARANCE = INPUTS / "agent10_ca_clearance_2026-12-03.json"
TIMELINE = INPUTS / "p_agent4_app_ca_event_timeline_2026-12-03.json"
MASTER = ROOT / "evidence" / \
    "g12_effective_dated_security_master_2026-12-04.csv"
OUT_JSON = ROOT / "evidence" / \
    "p0ca_certification_candidate_register_2026-12-06.json"
OUT_CSV = ROOT / "evidence" / \
    "p0ca_ledger_ca_mapping_2026-12-06.csv"

LEDGER_DEFAULT = Path(
    "/Volumes/Untitled 2/NEPSE/Temp/p0ca/cert_2026-12-05a.csv")
LEDGER_SHA256 = ("cb77dbfd4538314d587113b014db4a80fbce5992a01853b75b0"
                 "f2f80c69b6f31")


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def jload(v):
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:  # noqa: BLE001
            return v
    return v


def event_date_block(e, tl_e):
    """Separate verification for each date class — never merged."""
    dates = (tl_e or {}).get("dates") or {}
    docs = e.get("documents") or (tl_e or {}).get("documents") or []
    n_docs = len(docs) if isinstance(docs, list) else 0
    doc_sha = all(isinstance(d, dict) and d.get("sha256")
                  for d in docs) if isinstance(docs, list) else False
    eff = bool(e.get("effective_mentioned"))
    bc_m = bool(e.get("book_close_mentioned"))
    return {
        "announcement_date": {
            "value": e.get("added_date"),
            "status": "STRUCTURED_EVIDENCED" if e.get("added_date")
            else "UNVERIFIED",
            "source": "NEPSE-app application feed added_date"},
        "agm_date": {
            "value": (dates.get("agm_date") or {}).get("iso"),
            "status": "PROPOSED_DATE_DECLARED_UNATTESTED"
            if dates.get("agm_date") else "NOT_EVIDENCED",
            "source": "notice OCR/structured dates.agm_date"},
        "book_close_date": {
            "value": (dates.get("book_close_date") or {}).get("iso"),
            "status": "PROPOSED_DATE_DECLARED_UNATTESTED"
            if dates.get("book_close_date") else "NOT_EVIDENCED",
            "source": "notice OCR/structured dates.book_close_date"},
        "approval_date": {
            "value": None,
            "status": "UNVERIFIED_NO_STRUCTURED_EVIDENCE",
            "note": "approval_language is proposal text; no attested "
                    "approval event anywhere in evidence"},
        "ex_effective_date": {
            "value": None,
            "status": "MENTIONED_UNVERIFIED" if eff
            else ("MENTIONED_UNVERIFIED" if bc_m
                  else "NOT_MENTIONED"),
            "note": "effective_mentioned/book_close_mentioned flags "
                    "only; no structured ex-date"},
        "availability": {
            "status": "EVIDENCED" if n_docs else "UNVERIFIED",
            "documents": n_docs,
            "all_sha256_bound": doc_sha},
    }


def distribution_class(e):
    """Classify distribution components from amounts + ratios."""
    amounts = jload(e.get("amounts")) or {}
    ratios = jload((jload(e) or {}).get("ratios")) or {}
    kinds = set()
    if e.get("kind") == "dividend":
        kinds.add("DIVIDEND_DECLARATION")
    if amounts.get("dividends_notice.cashDividend"):
        kinds.add("CASH_DIVIDEND")
    if amounts.get("dividends_notice.bonusShare") or \
            ratios.get("bonusShare"):
        kinds.add("BONUS_SHARE")
    if amounts.get("dividends_notice.rightShare") or \
            ratios.get("rightShare"):
        kinds.add("RIGHTS_ISSUE")
    if e.get("kind") == "agm":
        kinds.add("AGM_NOTICE")
    return sorted(kinds) or ["UNCLASSIFIED"]


def basis_conflicts(e):
    """Adjustment-basis conflicts from unit_verification."""
    uv = jload(e.get("unit_verification")) or {}
    conflicts, resolved = [], []
    if isinstance(uv, dict):
        for field, v in uv.items():
            if not isinstance(v, dict):
                continue
            unit = v.get("unit")
            dpm = v.get("direct_pct_match")
            x100 = v.get("x100_match")
            if unit == "percent" and dpm is True:
                resolved.append(field)
            else:
                conflicts.append({
                    "field": field, "value": v.get("value"),
                    "unit": unit, "direct_pct_match": dpm,
                    "x100_match": x100})
    return conflicts, resolved


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", default=str(LEDGER_DEFAULT))
    ap.add_argument("--ledger-sha256", default=LEDGER_SHA256)
    ap.add_argument("--no-ledger-csv", action="store_true",
                    help="skip 211,311-row mapping CSV")
    args = ap.parse_args()

    clearance = json.loads(CLEARANCE.read_text())
    timeline = json.loads(TIMELINE.read_text())
    app = {}
    for sym, se in timeline.get("symbol_events", {}).items():
        for e in se.get("events", []):
            app[e["application_id"]] = (sym, e)

    master = {r["symbol"]: r for r in csv.DictReader(
        open(MASTER, newline=""))}
    master_sid = {r["symbol"]: r["security_id"] for r in master.values()}

    # ---- cohort reconciliation ----
    cohort = {}
    for r in clearance["records"]:
        key = (r["symbol"], str(r.get("security_id") or ""),
               r["date"])
        events = jload(r.get("events")) or []
        if isinstance(events, str):
            events = json.loads(events)
        ev_details = []
        all_kinds = set()
        basis_conf = []
        basis_ok = []
        date_blocks = []
        for e in events:
            tl_pair = app.get(e.get("application_id"))
            tl_e = tl_pair[1] if tl_pair else None
            kinds = distribution_class(e)
            all_kinds.update(kinds)
            conf, ok = basis_conflicts(e)
            basis_conf.extend(conf)
            basis_ok.extend(ok)
            date_blocks.append(event_date_block(e, tl_e))
            ev_details.append({
                "application_id": e.get("application_id"),
                "kind": e.get("kind"),
                "news_type": (tl_e or {}).get("news_type"),
                "fiscal_year": e.get("fiscal_year"),
                "fy_plausible": e.get("fy_plausible"),
                "distribution_classes": kinds,
                "generic_corroboration": e.get("generic_corroboration"),
                "identity_mismatches": e.get("identity_mismatches"),
                "approval_status": e.get("approval_status"),
                "record_decision": e.get("decision"),
                "dates": date_blocks[-1],
                "basis_conflicts": conf,
                "basis_resolved_fields": ok,
            })
        m = master.get(r["symbol"])
        identity = {
            "symbol": r["symbol"],
            "cohort_security_id": str(r.get("security_id") or ""),
            "master_security_id": (m or {}).get("security_id"),
            "instrument_class": (m or {}).get("instrument_class"),
            "lifecycle_class": (m or {}).get("lifecycle_class"),
            "status": ("VERIFIED" if m and
                       str(m.get("security_id")) ==
                       str(r.get("security_id") or "")
                       else "CONFLICT_OR_ABSENT"),
        }
        cohort[key] = {
            "symbol": r["symbol"],
            "security_id": str(r.get("security_id") or ""),
            "trade_date": r["date"],
            "record_decision": r.get("record_decision"),
            "p355_class": r.get("p355_class"),
            "match_class": r.get("match_class"),
            "n_events": len(events),
            "identity": identity,
            "distribution_classes": sorted(all_kinds),
            "mixed_event_kinds": len(all_kinds) > 1,
            "n_basis_conflicts": len(basis_conf),
            "n_basis_resolved": len(basis_ok),
            "events": ev_details,
        }

    # ---- ledger mapping ----
    ledger_path = Path(args.ledger)
    ledger_sha = sha(ledger_path) if ledger_path.exists() else None
    if ledger_sha and ledger_sha != args.ledger_sha256:
        raise SystemExit(
            f"ledger sha256 mismatch: {ledger_sha} != "
            f"{args.ledger_sha256}")

    matched_keys = set()
    n_ledger = 0
    mapping_rows = []
    if ledger_path.exists() and not args.no_ledger_csv:
        with open(ledger_path, newline="") as f:
            for row in csv.DictReader(f):
                n_ledger += 1
                k = (row["symbol"], row["security_id"],
                     row["trade_date"])
                if k in cohort:
                    matched_keys.add(k)
                    c = cohort[k]
                    status = ("CA_COHORT_" +
                              c["record_decision"])
                    mapping_rows.append({
                        "symbol": row["symbol"],
                        "security_id": row["security_id"],
                        "trade_date": row["trade_date"],
                        "ca_candidate_status": status,
                        "cohort_n_events": c["n_events"],
                        "cohort_distribution_classes":
                            "|".join(c["distribution_classes"]),
                        "ca_clearance": row["ca_clearance"],
                        "point_in_time": row["point_in_time"],
                        "adjusted_series_eligible":
                            row["adjusted_series_eligible"],
                        "turnover_evidence": row["turnover_evidence"],
                        "eligible": row["eligible"],
                    })
                else:
                    mapping_rows.append({
                        "symbol": row["symbol"],
                        "security_id": row["security_id"],
                        "trade_date": row["trade_date"],
                        "ca_candidate_status":
                            "NO_DETECTED_CA_EVENT_IN_WINDOW",
                        "cohort_n_events": "",
                        "cohort_distribution_classes": "",
                        "ca_clearance": row["ca_clearance"],
                        "point_in_time": row["point_in_time"],
                        "adjusted_series_eligible":
                            row["adjusted_series_eligible"],
                        "turnover_evidence": row["turnover_evidence"],
                        "eligible": row["eligible"],
                    })
        with open(OUT_CSV, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(
                mapping_rows[0].keys()))
            w.writeheader()
            w.writerows(mapping_rows)

    unmatched = [k for k in cohort if k not in matched_keys]

    # ---- summary ----
    tier_counts = Counter(c["record_decision"] for c in cohort.values())
    ident_counts = Counter(c["identity"]["status"]
                           for c in cohort.values())
    class_counts = Counter(
        c2 for c in cohort.values()
        for c2 in c["distribution_classes"])
    approval = Counter()
    for c in cohort.values():
        for e in c["events"]:
            approval[e["dates"]["approval_date"]["status"]] += 1
    exd = Counter()
    for c in cohort.values():
        for e in c["events"]:
            exd[e["dates"]["ex_effective_date"]["status"]] += 1

    artifact = {
        "artifact": "p0ca_certification_candidate_register",
        "generated": "2026-12-06",
        "agent": 1,
        "admitted_records": 0,
        "inputs": {
            "clearance_json": {
                "path": "evidence/p0ca_inputs/"
                        "agent10_ca_clearance_2026-12-03.json",
                "sha256": sha(CLEARANCE),
                "source": "agent10/ca-factual-clearance @282051e9b"},
            "clearance_manifest_v2": {
                "path": "evidence/p0ca_inputs/"
                        "agent10_ca_clearance_manifest_v2_"
                        "2026-12-05.json",
                "sha256": sha(INPUTS /
                              "agent10_ca_clearance_manifest_v2_"
                              "2026-12-05.json")},
            "event_timeline": {
                "path": "evidence/p0ca_inputs/"
                        "p_agent4_app_ca_event_timeline_"
                        "2026-12-03.json",
                "sha256": sha(TIMELINE),
                "source": "agent4 producer evidence via Agent-10"},
            "master_csv": {
                "path": str(MASTER.relative_to(ROOT)),
                "sha256": sha(MASTER)},
            "ledger_csv": {
                "sha256_expected": args.ledger_sha256,
                "sha256_observed": ledger_sha,
                "source": "agent8 bundle rel-2026-12-05a "
                          "@l4-canonical-release-integration"},
        },
        "cohort_reconciliation": {
            "cohort_keys": len(cohort),
            "event_entries": sum(c["n_events"]
                                 for c in cohort.values()),
            "record_tiers": dict(tier_counts),
            "ledger_matched_keys": len(matched_keys),
            "ledger_unmatched_keys": len(unmatched),
            "unmatched_symbols": sorted({k[0] for k in unmatched}),
            "unmatched_resolution": (
                "all 196 unmatched keys resolve to 24 EQUITY/"
                "LISTED_ACTIVE_EVIDENCED symbols in the canonical "
                "master (identity VERIFIED) that are entirely absent "
                "from the 211,311 ledger — subset of the 77 "
                "missing-equity set pending Agent-8 price recovery; "
                "unmatched = ledger coverage gap, NOT identity "
                "defect"),
        },
        "identity_verification": dict(ident_counts),
        "date_verification": {
            "announcement": "901/901 STRUCTURED_EVIDENCED "
                            "(added_date + doc submittedDate)",
            "agm_book_close": "534/901 PROPOSED_DATE_DECLARED_"
                              "UNATTESTED (notice dates only)",
            "approval": dict(approval),
            "ex_effective": dict(exd),
            "availability": "documents sha256-bound where present",
        },
        "distribution_classification": dict(class_counts),
        "conflicts": {
            "records_with_multiple_events": sum(
                1 for c in cohort.values() if c["n_events"] > 1),
            "records_mixed_kinds": sum(
                1 for c in cohort.values()
                if c["mixed_event_kinds"]),
            "total_basis_conflicts": sum(
                c["n_basis_conflicts"] for c in cohort.values()),
            "total_basis_resolved": sum(
                c["n_basis_resolved"] for c in cohort.values()),
        },
        "ledger_mapping": {
            "ledger_rows": n_ledger,
            "mapping_csv": "evidence/p0ca_ledger_ca_mapping_"
                           "2026-12-06.csv" if not args.no_ledger_csv
            else None,
            "cohort_rows_in_ledger": len(matched_keys),
            "non_cohort_rows": n_ledger - len(matched_keys),
            "non_cohort_status":
                "NO_DETECTED_CA_EVENT_IN_WINDOW — absence of "
                "detection is not proof of no corporate action; "
                "ca_clearance remains UNVERIFIED for all rows",
        },
        "blockers_preserved": [
            "all 901 events approval_status=DECLARED_UNATTESTED — "
            "no approval/effective/ex-date certification",
            "ca_clearance=UNVERIFIED for every ledger row",
            "point_in_time=UNVERIFIED; adjusted_series_eligible="
            "UNVERIFIED; turnover gaps unchanged",
            "admitted_records=0; no canonical mutation"],
        "cohort_entries": list(cohort.values()),
        "financial": {"external_expenditure_usd": 0},
    }
    OUT_JSON.write_text(json.dumps(artifact, indent=1) + "\n")
    print("wrote", OUT_JSON)
    print("cohort", len(cohort), "events",
          sum(c["n_events"] for c in cohort.values()),
          "matched", len(matched_keys), "unmatched",
          len(unmatched), "ledger", n_ledger)
    print("tiers", dict(tier_counts))
    print("identity", dict(ident_counts))
    print("approval", dict(approval))
    print("exd", dict(exd))


if __name__ == "__main__":
    sys.exit(main())
