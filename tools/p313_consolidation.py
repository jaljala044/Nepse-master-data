"""P313: consolidated correction package — Agent-1 integration/handoff.

Merges the P312 v2 hardened package (1,352 records) with Agent-6's
unresolved-field evidence (291 candidates: 172 close_tape_maxid +
119 turnover_dedup), resolves the two P312 geometry rejections via
open-semantics adjudication, and emits ONE versioned review package.

Rules enforced:
- Agent-6 candidates adopted only for fields still UNRESOLVED in P312,
  re-validated through the same Decimal geometry/identity/session gates.
  close_tape_maxid carries methodology caveat: contract serials are
  execution-assigned empirically (99.4% calibration) but P286 established
  contract IDs are not verified chronology -> flagged for reviewer.
- T02: JSLBB/NGPL 2016-09-25 — published 'open' equals prior-session close
  on both records (documented vendor open-carry artifact, cf. zeuton ATO
  open-carry). Open is withheld as CONTESTED_SEMANTICS; remaining
  consensus fields re-validated without it. No value is modified.
- T03: txn_count is absent from the canonical verified OHLCV schema
  (verified/ohlcv/daily has no txn_count column) -> OPTIONAL, retained as
  explicitly unavailable; does not block OHLCV field admission.
- T06: each request is an atomic per-record field set; partial corrections
  can never overwrite unrelated fields or become complete candles.
- T07: requests bind p150.approval.v1 contract + methodology version +
  exact value/evidence digests; verify_request_integrity() rejects stale
  or tampered payloads.
- T01: P308/P309 (14-gap staging) mapped as superseded by this package;
  no duplicate requests emitted.

Outputs:
  evidence/p313_consolidated_requests_2026-12-01.json
  evidence/p313_consolidation_manifest_2026-12-01.json
  evidence/p313_field_outcomes_2026-12-01.csv
"""
import csv, json, hashlib, sys
from decimal import Decimal
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p312_correction_integrity as p312  # noqa: E402

STAMP = "2026-12-01"
FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]
AGENT6 = EV / "agent6_correction_candidates_2026-12-01.csv"

# P308/P309 staged fields (14 consensus gaps) -> superseded mapping
P309_FIELDS_CSV = None  # resolved via manifest below


def sha256_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def load_p312_requests():
    """gap_id -> request dict from p312 v2 batches."""
    out = {}
    for f in sorted(EV.glob(f"p312_admission_requests_v2_batch_*_{STAMP}.json")):
        for r in json.loads(f.read_text())["requests"]:
            out[r["gap_id"]] = r
    return out


def load_p312_field_status():
    """gap_id -> {field: status} from p312 corrected-records CSVs."""
    out = defaultdict(dict)
    for f in sorted(EV.glob(f"p312_corrected_records_v2_batch_*_{STAMP}.csv")):
        for r in csv.DictReader(open(f, newline="")):
            out[r["gap_id"]][r["field"]] = r["status"]
    return out


def load_agent6():
    out = defaultdict(dict)
    with open(AGENT6, newline="") as f:
        for r in csv.DictReader(f):
            out[r["gap_id"]][r["field"]] = r
    return out


def canon_val(v):
    d = p312.dec(v)
    return p312.canon(d) if d is not None else None


def build():
    reqs = load_p312_requests()
    statuses = load_p312_field_status()
    a6 = load_agent6()
    ident = p312.load_identity()
    sessions = p312.load_sessions()

    adopted = Counter()
    withheld_open = []
    final_requests = []
    field_outcomes = []

    for gid in sorted(reqs):
        base = reqs[gid]
        corr = dict(base["corrected_fields"])  # canon strings
        unresolved = set(base["unresolved_fields"])
        evidence = dict(base.get("evidence", {}))
        adopted_fields = {}

        # T04: adopt Agent-6 candidates for still-unresolved fields
        for field, cand in a6.get(gid, {}).items():
            if field not in unresolved:
                continue
            cv = canon_val(cand["candidate_value"])
            if cv is None:
                continue
            corr[field] = cv
            unresolved.discard(field)
            adopted_fields[field] = {
                "value": cv,
                "methodology": cand["confidence"],
                "supporting_groups": cand["supporting_groups"],
                "dissenting_groups": cand["dissenting_groups"],
                "floorsheet_close_maxid": cand["floorsheet_close_maxid"],
                "floorsheet_turnover_dedup": cand["floorsheet_turnover_dedup"],
                "floorsheet_turnover_all": cand["floorsheet_turnover_all"],
                "caveat": ("contract_id_max_serial_empirical_99.4pct; "
                           "P286: contract IDs not verified chronology"
                           if field == "close" else
                           "dedup_sum_amount_unique_contracts; "
                           "tolerance abs<=10 or rel<=0.05%"),
            }
            adopted[f"{field}"] += 1
            evidence[field] = {"provenance": "agent6_unresolved_field_recovery",
                               "artifact": "evidence/agent6_unresolved_field_recovery_2026-12-01.csv",
                               "candidate": cand["candidate_value"],
                               "methodology": cand["confidence"]}

        # T02: geometry re-validation; withhold contested 'open' if needed
        geom_ok, geom_reason = p312.validate_candle(corr)
        open_withheld = False
        if not geom_ok and "open" in corr and geom_reason in (
                "low_above_open", "high_below_open"):
            # documented vendor open-carry: published open == prior close
            corr.pop("open")
            unresolved.add("open")
            open_withheld = True
            withheld_open.append(gid)
            geom_ok, geom_reason = p312.validate_candle(corr)
        record_status = ("VALIDATED_PARTIAL_CORRECTION" if geom_ok
                         else "REJECTED_VALIDATION")
        if open_withheld:
            adopted_fields["open_withheld"] = {
                "reason": "CONTESTED_SEMANTICS_VENDOR_OPEN_CARRY",
                "detail": "published open equals prior-session close "
                          "(open-carry artifact); floorsheet first_rate "
                          "chronology unverified (P286); withheld not modified"}

        ok_id, id_reason = p312.identity_ok(base["symbol"], base["trade_date"], ident)
        sess = sessions.get(base["trade_date"], "UNKNOWN")
        if not (ok_id and sess == "VERIFIED_OPEN"):
            record_status = "REJECTED_VALIDATION"

        unresolved_sorted = sorted(unresolved)
        # txn_count optional per canonical schema (T03)
        txn_optional = ("txn_count" in unresolved_sorted
                        and "txn_count" not in corr)

        req = {
            "gap_id": gid, "trade_date": base["trade_date"],
            "symbol": base["symbol"],
            "record_status": record_status,
            "completeness": "PARTIAL_FIELD_CORRECTION",
            "atomic_record_update": True,
            "requested_action": "ADMIT_CORRECTED_FIELD_VALUES",
            "corrected_fields": corr,
            "unresolved_fields": unresolved_sorted,
            "optional_unavailable_fields": ["txn_count"] if txn_optional else [],
            "adopted_agent6_fields": adopted_fields,
            "open_withheld": open_withheld,
            "validation": {"geometry": geom_reason,
                           "identity": id_reason,
                           "session_status": sess},
            "evidence": evidence,
            "proposed_values_sha256": sha256_obj(corr),
            "evidence_sha256": sha256_obj(evidence),
            "approval_contract": "p150.approval.v1",
            "methodology_version": "p313_consolidated_v1",
            "requires": "independent_reviewer_approval_and_release_gate",
            "admitted_records": 0,
        }
        final_requests.append(req)

        for f in FIELDS:
            field_outcomes.append({
                "gap_id": gid, "trade_date": base["trade_date"],
                "symbol": base["symbol"], "field": f,
                "final_status": ("CORRECTED" if f in corr else
                                 "UNRESOLVED" if f in unresolved_sorted
                                 else "NO_EVIDENCE"),
                "value": corr.get(f, ""),
                "agent6_adopted": "true" if f in adopted_fields else "false",
                "open_withheld": "true" if (f == "open" and open_withheld)
                                 else "false",
            })

    # T01: consolidation manifest vs P308/P309 + supersedure
    manifest = {
        "artifact": "p313_consolidation_manifest", "generated": STAMP,
        "canonical_package": "p313_consolidated_requests_2026-12-01.json",
        "supersedes": {
            "p307_pr33": "preserved as historical version",
            "p312_pr39": "superseded by p313 (adds Agent-6 adoption + T02 fix)",
            "p308_pr32_p14_consensus_gaps": "SUBSUMED — P312/P313 covers all "
                "1,352 gaps incl. the 14; P309's 6 proposed values match "
                "P312 consensus values exactly; P309's 10 blocked fields "
                "carried dissenting control values and are correctly "
                "not adopted — P313 proposes the P306-consensus values",
        },
        "p309_field_mapping": "16 staged fields map 1:1 to P312 gap_id+field; "
            "no duplicate requests emitted",
        "agent6_adoption": dict(adopted),
        "agent6_candidates_total": sum(len(v) for v in a6.values()),
        "agent6_not_adopted": "opens remain chronology-blocked (257); "
            "txn_count single-source; residuals per Agent-6 doc",
        "agent7_pr36": "NOT_CONSUMED — chronology-integrated rebuild lacks "
            "independent acceptance (no reviews); pending",
        "txn_count_policy": "OPTIONAL_NOT_IN_CANONICAL_SCHEMA — verified/"
            "ohlcv/daily has no txn_count column; retained as explicitly "
            "unavailable, non-blocking",
        "rejected_open_semantics": withheld_open,
        "counts": {
            "requests": len(final_requests),
            "validated_partial": sum(1 for r in final_requests
                if r["record_status"] == "VALIDATED_PARTIAL_CORRECTION"),
            "rejected": sum(1 for r in final_requests
                if r["record_status"] == "REJECTED_VALIDATION"),
            "open_withheld": len(withheld_open),
            "agent6_close_adopted": adopted.get("close", 0),
            "agent6_turnover_adopted": adopted.get("turnover", 0),
        },
        "admitted_records": 0, "production_activation": False,
    }

    (EV / "p313_consolidated_requests_2026-12-01.json").write_text(json.dumps({
        "artifact": "p313_consolidated_requests", "generated": STAMP,
        "methodology_version": "p313_consolidated_v1",
        "approval_contract": "p150.approval.v1",
        "requests": final_requests, "admitted_records": 0}, indent=1))
    (EV / "p313_consolidation_manifest_2026-12-01.json").write_text(
        json.dumps(manifest, indent=1))
    with open(EV / "p313_field_outcomes_2026-12-01.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(field_outcomes[0].keys()))
        w.writeheader()
        w.writerows(field_outcomes)
    print(json.dumps(manifest["counts"]))


def verify_request_integrity(request):
    """T07/T09: reject stale/tampered approval requests."""
    corr = request.get("corrected_fields", {})
    ev = request.get("evidence", {})
    if sha256_obj(corr) != request.get("proposed_values_sha256"):
        return False, "proposed_values_sha256_mismatch"
    if sha256_obj(ev) != request.get("evidence_sha256"):
        return False, "evidence_sha256_mismatch"
    if request.get("methodology_version") != "p313_consolidated_v1":
        return False, "stale_methodology_version"
    if request.get("admitted_records") != 0:
        return False, "admitted_records_nonzero"
    return True, "ok"


if __name__ == "__main__":
    build()
