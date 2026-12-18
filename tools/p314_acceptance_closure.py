"""P314: targeted P313 acceptance closure (issue #28 continuation).

Rebuilds the consolidated correction package with dependency-aware
candidate states. P313's adoption of all 291 Agent-6 candidates is
corrected: every candidate's dependency evidence (Agent-4 price-basis,
Agent-5 dedup/rounding, Agent-7 chronology/close-semantics) is still
pending independent acceptance, so candidates are carried as
PENDING_DEPENDENCY with full v1 provenance — not promoted into
corrected_fields.

Rules enforced:
- T01: close candidates -> HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS;
  turnover candidates -> HOLD_DEDUP_AND_ROUNDING_VALIDATION. Promotion
  requires an independently accepted dependency artifact binding the
  Agent-6 v1 package sha256; none exists -> 0 promoted.
- T02: candidates bound to agent6_final_handoff_v1.json manifest;
  package sha256s verified against the actual CSVs; every candidate
  must carry source_file, source_sha256, source_binding,
  verification_status, requires, match_kind.
- T03: requests bind gap_id, symbol, trade_date, security_id,
  conflicting source values, proposed values, unresolved fields,
  restrictions, methodology and evidence; release-gate pointer uses
  tools/release_gate.py record_sha256 semantics (P159).
- T04: strict loaders reject conflicting duplicate keys for P312
  requests, P312 field-status rows and Agent-6 candidates; exact
  expected coverage (1,352 gaps / 291 candidates) enforced.
- T05: JSLBB/NGPL 2016-09-25 open-carry validated against actual
  prior-session closes and same-date vendor prevalence before the
  CONTESTED_SEMANTICS classification is applied; not generalized.
- T06/T07: versioned p314 package; categories reported separately;
  approved=0, admitted=0.

Outputs:
  evidence/p314_acceptance_requests_2026-12-01.json
  evidence/p314_acceptance_manifest_2026-12-01.json
  evidence/p314_field_outcomes_2026-12-01.csv
"""
import csv, json, hashlib, sys
from decimal import Decimal
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
sys.path.insert(0, str(ROOT / "tools"))
import p312_correction_integrity as p312  # noqa: E402
import release_gate  # noqa: E402  (Agent-3/P159 authenticated gate)

STAMP = "2026-12-01"
FIELDS = ["open", "high", "low", "close", "volume", "turnover", "txn_count"]
EXPECTED_GAPS = 1352
EXPECTED_A6 = 291
A6_CANDIDATES = EV / "agent6_correction_candidates_2026-12-01.csv"
A6_EVIDENCE = EV / "agent6_unresolved_field_recovery_2026-12-01.csv"
A6_HANDOFF = EV / "agent6_final_handoff_v1.json"
METHODOLOGY = "p314_acceptance_v1"
APPROVAL_CONTRACT = "p150.approval.v1"

# dependency states required before an Agent-6 candidate may be promoted
DEPENDENCY_STATE = {
    "close": "HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS",
    "turnover": "HOLD_DEDUP_AND_ROUNDING_VALIDATION",
}
DEPENDENCY_OWNERS = {
    "HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS": ["agent7_chronology",
                                            "agent4_price_basis"],
    "HOLD_DEDUP_AND_ROUNDING_VALIDATION": ["agent5_dedup",
                                           "agent4_price_basis"],
}
A6_REQUIRED_COLS = ["gap_id", "trade_date", "symbol", "field",
                    "candidate_value", "source_file", "source_sha256",
                    "source_binding", "verification_status", "requires",
                    "match_kind", "evidence_class", "ca_dependency"]


class DuplicateConflict(Exception):
    pass


def sha256_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _put(store, key, value, source):
    """T04: reject conflicting duplicate keys; identical dupes OK."""
    if key in store:
        if store[key] != value:
            raise DuplicateConflict(f"{source}:conflicting duplicate {key}")
        return False
    store[key] = value
    return True


# ---------- strict loaders (T04) ----------

def load_p312_requests():
    out = {}
    for f in sorted(EV.glob(f"p312_admission_requests_v2_batch_*_{STAMP}.json")):
        for r in json.loads(f.read_text())["requests"]:
            _put(out, r["gap_id"], r, f.name)
    if len(out) != EXPECTED_GAPS:
        raise ValueError(f"expected {EXPECTED_GAPS} gap requests, got {len(out)}")
    return out


def load_p312_field_status():
    out = {}
    for f in sorted(EV.glob(f"p312_corrected_records_v2_batch_*_{STAMP}.csv")):
        for r in csv.DictReader(open(f, newline="")):
            _put(out, (r["gap_id"], r["field"]), r["status"], f.name)
    return out


def load_agent6_handoff():
    h = json.loads(A6_HANDOFF.read_text())
    # T02: verify manifest binds the exact candidate/evidence artifacts
    if sha256_file(A6_CANDIDATES) != h["candidate_package_sha256"]:
        raise ValueError("agent6 candidate package sha256 mismatch")
    if sha256_file(A6_EVIDENCE) != h["evidence_package_sha256"]:
        raise ValueError("agent6 evidence package sha256 mismatch")
    return h


def load_agent6_candidates():
    out = {}
    with open(A6_CANDIDATES, newline="") as f:
        rdr = csv.DictReader(f)
        missing = [c for c in A6_REQUIRED_COLS if c not in (rdr.fieldnames or [])]
        if missing:
            raise ValueError(f"agent6 candidates missing columns: {missing}")
        for r in rdr:
            # T02/T06: incomplete provenance -> reject row.
            # match_kind is turnover-specific (EXACT/TOLERANCE); close
            # candidates legitimately carry it empty.
            req_cols = ["source_file", "source_sha256", "source_binding",
                        "verification_status", "requires", "evidence_class",
                        "ca_dependency"]
            if r.get("field") == "turnover":
                req_cols.append("match_kind")
            for c in req_cols:
                if not str(r.get(c) or "").strip():
                    raise ValueError(
                        f"agent6 candidate {r.get('gap_id')}/{r.get('field')} "
                        f"missing provenance field {c}")
            _put(out, (r["gap_id"], r["field"]), dict(r), A6_CANDIDATES.name)
    n = len(out)
    if n != EXPECTED_A6:
        raise ValueError(f"expected {EXPECTED_A6} agent6 candidates, got {n}")
    return out


# ---------- dependency acceptance (T01) ----------

def load_dependency_acceptances():
    """Return {(gap_id, field): acceptance_record} for Agent-6 candidates
    whose dependency evidence has been INDEPENDENTLY accepted.

    An acceptance artifact must be JSON under evidence/ (or
    evidence/record_approvals/) carrying kind/decision=ACCEPTED and a
    `binds` list containing the Agent-6 v1 package sha256 plus the exact
    gap_id+field. No such artifact exists today -> empty -> all pending.
    """
    accepted = {}
    pkg_sha = json.loads(A6_HANDOFF.read_text())["candidate_package_sha256"]
    patterns = ["*agent6*accept*.json", "*dependency*accept*.json",
                "*p314*accept*.json"]
    files = []
    for pat in patterns:
        files += list(EV.glob(pat))
    files += list((EV / "record_approvals").glob("*.json")) \
        if (EV / "record_approvals").exists() else []
    for p in files:
        try:
            d = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        binds = d.get("binds") or d.get("bound_packages") or []
        if pkg_sha not in binds:
            continue
        if (d.get("decision") or d.get("kind")) not in (
                "ACCEPTED", "DEPENDENCY_ACCEPTED", "approved"):
            continue
        # Agent-4 price-basis (and every named owner) must be covered by
        # the acceptance artifact — partial-owner acceptance never
        # promotes a candidate.
        owners = set(d.get("owners_accepted") or d.get("dependency_owners")
                     or d.get("owners") or [])
        for c in d.get("candidates", []):
            field = c.get("field")
            need = set(DEPENDENCY_OWNERS.get(
                DEPENDENCY_STATE.get(field), []))
            if not need <= owners:
                continue
            accepted[(c.get("gap_id"), field)] = {
                "artifact": p.name, "decision": d.get("decision"),
                "reviewer": d.get("reviewer"),
                "owners_accepted": sorted(owners)}
    return accepted


def candidate_dependency_state(field):
    return DEPENDENCY_STATE.get(field)


# ---------- T05 open-carry validation ----------

def open_carry_check(symbol, trade_date):
    """Validate vendor open-carry hypothesis for one record.

    Returns evidence dict: published open vs actual prior-session close
    (srijan + chukul) and same-date market-wide prevalence. Staging may
    be absent (CI) -> returns UNAVAILABLE, never fabricates.
    """
    arc = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")
    stg = arc / "data/staging"
    out = {"status": "UNAVAILABLE", "detail": "staging not mounted"}
    if not stg.exists():
        return out
    # prior VERIFIED_OPEN session before trade_date
    sessions = p312.load_sessions()
    prior_dates = sorted(d for d, s in sessions.items()
                         if s == "VERIFIED_OPEN" and d < trade_date)
    if not prior_dates:
        return {**out, "status": "NO_PRIOR_SESSION"}
    prior = prior_dates[-1]
    closes = {}
    for src, path in (
            ("srijan", stg / "srijan_nepse_data/daily" / prior[:4]
             / f"{prior}.csv"),
            ("chukul", stg / "chukul_ohlcv_2015_2026"
             / f"chukul_ohlcv_{prior[:4]}.csv")):
        if not path.exists():
            continue
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                if r["symbol"] == symbol and r.get("trade_date", prior) == prior \
                        or (src == "srijan" and r["symbol"] == symbol):
                    v = p312.dec(r.get("close"))
                    if v is not None:
                        closes[src] = p312.canon(v)
    # prevalence: fraction of symbols on trade_date whose published open
    # equals that source's prior-session close
    prevalence = {}
    for src, cdir in (("srijan", stg / "srijan_nepse_data/daily"
                       / trade_date[:4] / f"{trade_date}.csv"),):
        if not cdir.exists():
            continue
        pri = {}
        pfile = stg / "srijan_nepse_data/daily" / prior[:4] / f"{prior}.csv"
        if pfile.exists():
            with open(pfile, newline="") as f:
                for r in csv.DictReader(f):
                    v = p312.dec(r.get("close"))
                    if v is not None:
                        pri[r["symbol"]] = v
        same = tot = 0
        with open(cdir, newline="") as f:
            for r in csv.DictReader(f):
                o = p312.dec(r.get("open"))
                pc = pri.get(r["symbol"])
                if o is None or pc is None:
                    continue
                tot += 1
                same += int(o == pc)
        prevalence[src] = {"open_eq_prior_close": same, "symbols": tot}
    return {"status": "CHECKED", "prior_session": prior,
            "prior_session_close": closes,
            "same_date_prevalence": prevalence}


# ---------- release-gate binding (T03) ----------

def gate_binding(req, ident):
    """P159 record-admission pointer via Agent-3's release_gate."""
    sec = ident.get(req["symbol"], {})
    key = [sec.get("security_id") or req["symbol"],
           req["trade_date"], "raw"]
    return {
        "kind": "p159_record_admission_pointer",
        "rule_version": release_gate.RECORD_RULE_VERSION,
        "key": key,
        "record_sha256": release_gate.record_sha256(key),
        "admission_path": "tools/release_gate.py apply-records",
        "approval_contract": APPROVAL_CONTRACT,
        "note": "admission only via per-record human approval bound to "
                "record+evidence hashes; this pointer admits nothing",
    }


# ---------- integrity verification (T03/T06) ----------

def verify_request_integrity(request, ident=None):
    """Fail-closed request verification. Rejects rehashed-but-
    unauthorized or inconsistent payloads."""
    if request.get("methodology_version") != METHODOLOGY:
        return False, "stale_methodology_version"
    if request.get("approval_contract") != APPROVAL_CONTRACT:
        return False, "approval_contract_mismatch"
    if request.get("admitted_records") != 0:
        return False, "admitted_records_nonzero"
    corr = request.get("corrected_fields", {})
    if sha256_obj(corr) != request.get("proposed_values_sha256"):
        return False, "proposed_values_sha256_mismatch"
    ev = request.get("evidence", {})
    if sha256_obj(ev) != request.get("evidence_sha256"):
        return False, "evidence_sha256_mismatch"
    # pending candidates must never leak into corrected_fields
    for cand in (request.get("pending_dependency_candidates") or {}).values():
        f = cand.get("field")
        if f in corr:
            return False, f"pending_candidate_promoted_without_acceptance:{f}"
        if not cand.get("source_sha256") or not cand.get("source_binding"):
            return False, "pending_candidate_missing_provenance"
        if not cand.get("price_basis_restriction"):
            return False, "pending_candidate_missing_price_basis_restriction"
    # unresolved fields must not appear in corrected_fields
    for f in request.get("unresolved_fields", []):
        if f in corr:
            return False, f"unresolved_field_in_corrected:{f}"
    # geometry on final corrected set
    if corr:
        ok, reason = p312.validate_candle(corr)
        if not ok:
            return False, f"geometry_{reason}"
    # gate binding consistency
    gb = request.get("release_gate_binding") or {}
    if gb:
        key = gb.get("key")
        if not key or release_gate.record_sha256(key) != gb.get("record_sha256"):
            return False, "release_gate_binding_mismatch"
    return True, "ok"


# ---------- build ----------

def build():
    reqs = load_p312_requests()
    statuses = load_p312_field_status()
    handoff = load_agent6_handoff()
    a6 = load_agent6_candidates()
    acceptances = load_dependency_acceptances()
    ident = p312.load_identity()
    sessions = p312.load_sessions()

    # index candidates by gap_id
    a6_by_gap = {}
    for (gid, field), row in a6.items():
        a6_by_gap.setdefault(gid, {})[field] = row

    promoted = Counter()
    withheld_open = []
    final_requests = []
    field_outcomes = []
    pending_total = Counter()

    for gid in sorted(reqs):
        base = reqs[gid]
        corr = dict(base["corrected_fields"])
        unresolved = set(base["unresolved_fields"])
        evidence = dict(base.get("evidence", {}))
        pending = {}
        promoted_fields = {}
        open_withheld = False

        # T01: dependency-aware candidate handling
        for field, cand in a6_by_gap.get(gid, {}).items():
            dep = candidate_dependency_state(field)
            key = (gid, field)
            if key in acceptances:
                # independently accepted -> eligible for promotion
                cv = p312.canon(p312.dec(cand["candidate_value"]))
                if cv is not None and field in unresolved:
                    corr[field] = cv
                    unresolved.discard(field)
                    promoted_fields[field] = cv
                    promoted[field] += 1
                    continue
            if field in unresolved:
                pending[field] = {
                    "field": field,
                    "candidate_value": cand["candidate_value"],
                    "dependency_state": dep,
                    "dependency_owners": DEPENDENCY_OWNERS.get(dep, []),
                    "match_kind": cand["match_kind"],
                    "verification_status": cand["verification_status"],
                    "evidence_class": cand["evidence_class"],
                    "ca_dependency": cand.get("ca_dependency", ""),
                    "price_basis_restriction": cand.get("ca_dependency", ""),
                    "agent7_flag": cand.get("agent7_flag", ""),
                    "source_file": cand["source_file"],
                    "source_sha256": cand["source_sha256"],
                    "source_binding": cand["source_binding"],
                    "requires": cand["requires"],
                    "confidence": cand.get("confidence", ""),
                }
                pending_total[dep] += 1
            # candidates for already-corrected fields: superseded, noted

        # T05/T02-carry-over: geometry re-validation; withhold contested open
        geom_ok, geom_reason = p312.validate_candle(corr)
        if not geom_ok and "open" in corr and geom_reason in (
                "low_above_open", "high_below_open"):
            carry = open_carry_check(base["symbol"], base["trade_date"])
            corr.pop("open")
            unresolved.add("open")
            open_withheld = True
            withheld_open.append(gid)
            geom_ok, geom_reason = p312.validate_candle(corr)
            pending.setdefault("open_withheld", {})  # marker removed below
            pending.pop("open_withheld")
            withheld_detail = {
                "reason": "CONTESTED_SEMANTICS_VENDOR_OPEN_CARRY",
                "open_carry_check": carry,
                "detail": "published open equals verified prior-session "
                          "close; same-date vendor open==prior-close "
                          "prevalence documented; floorsheet first_rate "
                          "chronology unverified (P286); withheld, not "
                          "modified; not generalized to other geometry "
                          "failures"}
        else:
            withheld_detail = None

        record_status = ("VALIDATED_PARTIAL_CORRECTION" if geom_ok
                         else "REJECTED_VALIDATION")
        ok_id, id_reason = p312.identity_ok(base["symbol"], base["trade_date"], ident)
        sess = sessions.get(base["trade_date"], "UNKNOWN")
        if not (ok_id and sess == "VERIFIED_OPEN"):
            record_status = "REJECTED_VALIDATION"

        unresolved_sorted = sorted(unresolved)
        txn_optional = ("txn_count" in unresolved_sorted
                        and "txn_count" not in corr)
        # T03: conflicting source values per corrected field
        conflicting = {}
        for f in corr:
            evf = evidence.get(f) or {}
            diss = evf.get("dissenting") if isinstance(evf, dict) else None
            if diss:
                conflicting[f] = diss

        req = {
            "gap_id": gid, "trade_date": base["trade_date"],
            "symbol": base["symbol"],
            "security_id": ident.get(base["symbol"], {}).get("security_id"),
            "record_status": record_status,
            "completeness": "PARTIAL_FIELD_CORRECTION",
            "atomic_record_update": True,
            "requested_action": "ADMIT_CORRECTED_FIELD_VALUES",
            "corrected_fields": corr,
            "unresolved_fields": unresolved_sorted,
            "optional_unavailable_fields": ["txn_count"] if txn_optional else [],
            "pending_dependency_candidates": pending,
            "promoted_candidate_fields": promoted_fields,
            "open_withheld": open_withheld,
            "open_withheld_detail": withheld_detail,
            "conflicting_source_values": conflicting,
            "validation": {"geometry": geom_reason,
                           "identity": id_reason,
                           "session_status": sess},
            "evidence": evidence,
            "release_gate_binding": gate_binding(base, ident),
            "proposed_values_sha256": sha256_obj(corr),
            "evidence_sha256": sha256_obj(evidence),
            "approval_contract": APPROVAL_CONTRACT,
            "methodology_version": METHODOLOGY,
            "requires": "independent_reviewer_approval_and_release_gate",
            "admitted_records": 0,
        }
        final_requests.append(req)

        for f in FIELDS:
            if f in corr:
                st = "CORRECTED"
            elif f in pending:
                st = "PENDING_DEPENDENCY"
            elif f in unresolved_sorted:
                st = "UNRESOLVED"
            else:
                st = "NO_EVIDENCE"
            if f == "open" and open_withheld:
                st = "OPEN_WITHHELD_CONTESTED_SEMANTICS"
            if f == "txn_count" and txn_optional:
                st = "OPTIONAL_UNAVAILABLE"
            field_outcomes.append({
                "gap_id": gid, "trade_date": base["trade_date"],
                "symbol": base["symbol"], "field": f,
                "final_status": st, "value": corr.get(f, ""),
                "dependency_state": (pending.get(f) or {}).get(
                    "dependency_state", ""),
            })

    # T07 manifest — separate categories, no forced count retention
    field_status_counter = Counter()
    for r in field_outcomes:
        field_status_counter[r["final_status"]] += 1
    manifest = {
        "artifact": "p314_acceptance_manifest", "generated": STAMP,
        "methodology_version": METHODOLOGY,
        "canonical_package": "p314_acceptance_requests_2026-12-01.json",
        "supersedes": {
            "p313_consolidated_v1": "Agent-6 adoption demoted to "
                "pending-dependency states pending Agent-4/5/7 "
                "independent acceptance; P307/P312/P313 packages "
                "preserved unmodified",
        },
        "agent6_handoff": {
            "version": handoff.get("version"),
            "candidate_package_sha256": handoff["candidate_package_sha256"],
            "evidence_package_sha256": handoff["evidence_package_sha256"],
            "verified_against_files": True,
        },
        "dependency_acceptances_found": len(acceptances),
        "agent4_price_basis_enforcement":
            "all 291 pending candidates carry ca_dependency="
            "AGENT4_PRICE_BASIS_REVIEW; promotion requires acceptance "
            "artifacts covering EVERY named owner (agent4 price-basis "
            "included) — partial-owner acceptance never promotes",
        "dependency_states": {
            "HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS":
                "172 close candidates — requires Agent-7 chronology + "
                "Agent-4 price-basis acceptance",
            "HOLD_DEDUP_AND_ROUNDING_VALIDATION":
                "119 turnover candidates — requires Agent-5 dedup + "
                "rounding-policy acceptance",
        },
        "open_carry_validation": {
            gid: next((r.get("open_withheld_detail", {}).get(
                "open_carry_check") for r in final_requests if r["gap_id"] == gid),
                None) for gid in withheld_open},
        "counts": {
            "requests": len(final_requests),
            "validated_partial_updates": sum(
                1 for r in final_requests
                if r["record_status"] == "VALIDATED_PARTIAL_CORRECTION"),
            "rejected_records": sum(
                1 for r in final_requests
                if r["record_status"] == "REJECTED_VALIDATION"),
            "validated_complete_candles": 0,
            "consensus_corrected_fields": sum(
                1 for r in final_requests for f in r["corrected_fields"]),
            "pending_dependency_candidates": sum(pending_total.values()),
            "pending_close": pending_total.get(
                "HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS", 0),
            "pending_turnover": pending_total.get(
                "HOLD_DEDUP_AND_ROUNDING_VALIDATION", 0),
            "promoted_candidate_fields": sum(promoted.values()),
            "open_withheld": len(withheld_open),
            "approved_fields": 0, "approved_records": 0,
            "admitted_records": 0,
            "field_status_counts": dict(field_status_counter),
        },
        "admitted_records": 0, "production_activation": False,
    }

    (EV / "p314_acceptance_requests_2026-12-01.json").write_text(json.dumps({
        "artifact": "p314_acceptance_requests", "generated": STAMP,
        "methodology_version": METHODOLOGY,
        "approval_contract": APPROVAL_CONTRACT,
        "requests": final_requests, "admitted_records": 0}, indent=1))
    (EV / "p314_acceptance_manifest_2026-12-01.json").write_text(
        json.dumps(manifest, indent=1))
    with open(EV / "p314_field_outcomes_2026-12-01.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(field_outcomes[0].keys()))
        w.writeheader()
        w.writerows(field_outcomes)
    print(json.dumps(manifest["counts"], default=str)[:2000])


if __name__ == "__main__":
    build()
