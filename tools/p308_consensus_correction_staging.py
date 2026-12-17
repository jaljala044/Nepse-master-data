#!/usr/bin/env python3
"""P308 — correction staging + admission requests for the 14 P307
SECONDARY_CONSENSUS_REVIEW gap candidates.

Joins P306's consensus review package, P307's reconciliation/audit, P272's
ledger and P301's verdicts exactly by gap_id + field. Prepares proposed
corrected values only where evidence supports them; preserves original
values and evidence hashes; emits record-level admission requests that
require independent reviewer sign-off. Nothing is admitted or approved
here — admitted_records=0, production_activation=false.

Research-only. No interpolation, no fabricated values, no self-approval.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"

P266_CSV = EV / "p266_gap_inventory_2015_2016_2026-12-01.csv"
P272_CSV = EV / "p272_ohlcv_conflict_adjudication_2026-12-01.csv"
P301_CSV = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
P306_CSV = EV / "p306_consensus_review_package_2026-12-01.csv"
P306_JSON = EV / "p306_consensus_review_package_2026-12-01.json"
P307_AUDIT = EV / "p307_consensus_candidate_audit_2026-12-01.csv"
P307_LEDGER = EV / "p307_ohlcv_adjudication_reconciliation_2026-12-01.csv"
P248_CA = EV / "p248_ca_adjustment_readiness.json"
P286_AUDIT = EV / "p286_chronology_audit.json"
P217_CSV = EV / "p217_security_identity_master.csv"
P213_DIR = EV / "p213_reconstructed_ohlcv_v2"
VERIFIED_DIR = ROOT / "verified" / "ohlcv" / "daily"

OUT_FIELD_CSV = EV / f"p308_field_corrections_{STAMP}.csv"
OUT_FIELD_JSON = EV / f"p308_field_corrections_{STAMP}.json"
OUT_REQ_CSV = EV / f"p308_admission_requests_{STAMP}.csv"
OUT_REQ_JSON = EV / f"p308_admission_requests_{STAMP}.json"
DOC = ROOT / "docs" / f"P308_CONSENSUS_CORRECTION_STAGING_{STAMP}.md"

PINNED = {
    "p266_commit": "dd0dadf56e6625c30e38b428ce724234d5de6e14",
    "p272_commit": "af4a7fdd5a19e5f71259f156eee74a0df8c1d735",
    "p301_commit": "48061409078b19ec642aa162250af9f4c168f463",
    "p306_commit": "c64422617ff1af52d64d97b914277ac35aeb754d",
    "p307_commit": "074aee95c50b1b573c8840d4882e7ff1d3310d8c",
}

PINNED_P307_GIT_BLOBS = {
    "audit": "ae2d51d325640a11e7b3c4b6acf9e0f6f9756a86",
    "ledger": "40513cad276d82204f9e692b6655b4afcf70fe30",
}

ORDER_DEPENDENT = {"open", "close", "first_rate", "last_rate"}
PRICE_FIELDS = {"open", "high", "low", "close"}
LINEAGE = {"recon": "floorsheet_tape", "control": "chukul_nepse_api",
           "srijan": "sharesansar"}

FIELD_STATUSES = [
    "PROPOSED_PENDING_REVIEW",
    "BLOCKED_PROPOSED_VALUE_CONTRADICTS_CONSENSUS",
    "BLOCKED_CHRONOLOGY",
    "BLOCKED_CLOSE_SEMANTICS",
    "BLOCKED_CA_AMBIGUITY",
    "BLOCKED_INSUFFICIENT_EVIDENCE",
    "BLOCKED_IDENTITY",
]
REQ_STATUSES = ["PENDING_INDEPENDENT_REVIEW", "APPROVED", "REJECTED",
                "ADMITTED"]


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_obj(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True).encode()).hexdigest()


def git_blob_sha1(path: Path) -> str:
    """Return Git's blob object ID for exact bytes, independent of working-tree metadata."""
    raw = path.read_bytes()
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def verify_p307_pinned_evidence():
    """Fail closed unless loaded P307 evidence is byte-identical to the pinned commit."""
    expected = {
        "audit": (P307_AUDIT, PINNED_P307_GIT_BLOBS["audit"]),
        "ledger": (P307_LEDGER, PINNED_P307_GIT_BLOBS["ledger"]),
    }
    for name, (path, wanted) in expected.items():
        actual = git_blob_sha1(path)
        if actual != wanted:
            raise ValueError(
                f"P307 {name} evidence does not match pinned revision "
                f"{PINNED['p307_commit']}: expected {wanted}, got {actual}"
            )


def build_proposed_field(fr: dict, status: str, ca_flag: str) -> dict:
    """Apply the production blocked-value nulling transformation."""
    blocked = status.startswith("BLOCKED")
    return {
        "proposed_value": None if blocked else fr["proposed_consensus_value"],
        "status": status,
        "basis": "BLOCKED_EVIDENCE_ONLY" if blocked else "SECONDARY_CONSENSUS_REVIEW",
        "ca_flag": ca_flag,
    }


def build_proposed_record(gap_id: str, symbol: str, trade_date: str,
                          security_id: str, proposed_fields: dict,
                          ca_not_ready: bool) -> dict:
    """Build the exact record persisted and hashed by the staging run."""
    return {
        "gap_id": gap_id, "symbol": symbol, "trade_date": trade_date,
        "security_id": security_id,
        "fields": proposed_fields,
        "chronology_status": "ORDER_INDEPENDENT_FIELDS_ONLY",
        "ca_readiness": "NOT_READY" if ca_not_ready else "READY",
        "record_status": "RESEARCH_TIER_NOT_CANONICAL",
    }


def dec(v):
    try:
        if v in (None, ""):
            return None
        d = Decimal(str(v).replace(",", "").strip())
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def norm_field(f: str) -> str:
    return {"open": "open", "high": "high", "low": "low",
            "close": "close", "volume": "volume",
            "turnover": "turnover", "first_rate": "open",
            "last_rate": "close"}.get(f, f)


def parse_detail(detail: str):
    """'recon=13153|control=12603|srijan=12603' -> {src: Decimal}."""
    out = {}
    for part in (detail or "").split("|"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = dec(v)
    return out


def load_csv(path):
    return list(csv.DictReader(path.open(newline="")))


def load_json(path):
    return json.loads(path.read_text())


def control_rows_for(keys):
    out = {}
    for y in ("2015", "2016"):
        p = VERIFIED_DIR / f"ohlcv_verified_{y}.csv"
        if not p.is_file():
            continue
        for r in csv.DictReader(p.open(newline="")):
            if (r["symbol"], r["trade_date"]) in keys:
                out[(r["symbol"], r["trade_date"])] = r
    return out


def recon_row_for(sym, date):
    p = P213_DIR / f"{date}.csv"
    if not p.is_file():
        return None
    for r in csv.DictReader(p.open(newline="")):
        if r["symbol"] == sym:
            return r
    return None


def identity_map():
    return {r["symbol"]: r for r in load_csv(P217_CSV)}


def verify_field(row306, audit_row, ctrl_row, ident_row, recon_row=None, ca_ready=False):
    """Deterministic per-field verification. Returns (status, checks)."""
    checks = {}
    field = norm_field(row306["field"])
    checks["order_independent"] = field not in ORDER_DEPENDENT

    vals = parse_detail(row306["detail"])
    checks["three_sources_present"] = len(
        {k for k, v in vals.items() if v is not None}) >= 2
    # proposed value must equal a two-source agreement across distinct
    # lineages, and original must equal the recon value
    prop = dec(row306["proposed_consensus_value"])
    orig = dec(row306["original_recon_value"])
    checks["original_is_recon"] = vals.get("recon") == orig
    agreeing = []
    srcs = [s for s in ("recon", "control", "srijan")
            if vals.get(s) is not None]
    for i in range(len(srcs)):
        for j in range(i + 1, len(srcs)):
            a, b = srcs[i], srcs[j]
            if vals[a] == vals[b]:
                agreeing.append((a, b))
    checks["proposed_matches_agreement"] = any(
        prop == vals[a] for a, b in agreeing)
    checks["distinct_lineage_pair"] = any(
        LINEAGE[a] != LINEAGE[b] for a, b in agreeing)

    # P307 audit must have passed for this gap and recorded same values
    checks["p307_audit_passed"] = (
        audit_row is not None and audit_row.get("audit_passed") == "True")
    if audit_row is not None:
        try:
            frows = json.loads(audit_row["field_detail"])
            fr = next((x for x in frows if x["field"] == field), None)
            checks["p307_values_match"] = bool(fr) and all(
                dec(str(fr.get(k))) == vals.get(k)
                for k in ("recon", "control", "srijan"))
        except (json.JSONDecodeError, KeyError):
            checks["p307_values_match"] = False
    else:
        checks["p307_values_match"] = False

    field_value = norm_field(row306["field"])
    checks["recon_source_row_present"] = recon_row is not None and dec(recon_row.get(field_value)) == vals.get("recon")
    checks["control_source_row_present"] = ctrl_row is not None and dec(ctrl_row.get(field_value)) == vals.get("control")

    # identity: symbol must exist in identity master; security_id carried
    checks["identity_master_present"] = ident_row is not None
    checks["symbol_in_identity_master"] = ident_row is not None

    # Price proposals are blocked while corporate-action basis is NOT_READY.
    if field in PRICE_FIELDS:
        checks["control_price_basis_raw"] = (
            ctrl_row is not None and ctrl_row.get("price_basis") == "raw")
        checks["corporate_action_ready"] = bool(ca_ready)
    else:
        checks["control_price_basis_raw"] = True
        checks["corporate_action_ready"] = True

    # Lineage labels alone do not prove independent origin. Underlying source
    # manifests/URLs and timestamps are not pinned by this staging package.
    checks["independent_source_lineage_verified"] = False

    failed = [k for k, v in checks.items() if not v]
    if not failed:
        status = "PROPOSED_PENDING_REVIEW"
    elif (not checks["proposed_matches_agreement"] and
          set(failed).issubset({"proposed_matches_agreement",
                               "independent_source_lineage_verified"})):
        status = "BLOCKED_PROPOSED_VALUE_CONTRADICTS_CONSENSUS"
    else:
        status = "BLOCKED_INSUFFICIENT_EVIDENCE"
    return status, checks


def run():
    if PINNED["p307_commit"] != "074aee95c50b1b573c8840d4882e7ff1d3310d8c":
        raise SystemExit("P307 source commit pin mismatch")
    verify_p307_pinned_evidence()
    p306 = load_csv(P306_CSV)
    p307_audit = {r["gap_id"]: r for r in load_csv(P307_AUDIT)}
    p307_ledger = {r["gap_id"]: r for r in load_csv(P307_LEDGER)}
    p272 = {r["gap_id"]: r for r in load_csv(P272_CSV)}
    p301 = {r["gap_id"]: r for r in load_csv(P301_CSV)}
    gaps14 = sorted(g for g, a in p307_audit.items()
                    if a["audit_passed"] == "True")
    if len(gaps14) != 14:
        raise SystemExit(f"expected 14 audit-pass gaps, got {len(gaps14)}")

    # P306 rows for exactly these gaps, joined by gap_id+field
    staged = [r for r in p306 if r["gap_id"] in set(gaps14)]
    key_counts = Counter((r["gap_id"], r["field"]) for r in staged)
    dup_keys = [k for k, v in key_counts.items() if v > 1]
    if dup_keys:
        raise SystemExit(f"duplicate P306 gap+field keys: {dup_keys}")

    ctrl = control_rows_for(
        {(r["symbol"], r["trade_date"]) for r in staged})
    idents = identity_map()
    ca = load_json(P248_CA)
    ca_not_ready = "NOT_READY" in json.dumps(ca)

    field_rows = []
    req_rows = []
    for g in gaps14:
        grows = [r for r in staged if r["gap_id"] == g]
        gid_example = grows[0]
        sym, date = gid_example["symbol"], gid_example["trade_date"]
        c_row = ctrl.get((sym, date))
        ident = idents.get(sym)
        rr = recon_row_for(sym, date)
        p272r = p272.get(g, {})
        p301r = p301.get(g, {})
        audit = p307_audit.get(g, {})
        p307l = p307_ledger.get(g, {})

        # proposed record: consensus for staged fields; control (highest
        # tier) for non-conflicted fields; recon preserved as original
        proposed_fields = {}
        blocked_fields_g = []
        for fr in grows:
            status, checks = verify_field(fr, audit, c_row, ident, rr, ca_ready=not ca_not_ready)
            field = norm_field(fr["field"])
            if status.startswith("BLOCKED"):
                blocked_fields_g.append(field)
            price_field = field in PRICE_FIELDS
            # CA ambiguity: raw-basis price proposals carry review flag;
            # they remain blocked from canonical use while P248 NOT_READY
            ca_flag = ("RAW_BASIS_CA_NOT_READY_REVIEW_REQUIRED"
                       if price_field else "NOT_APPLICABLE")
            dv = parse_detail(fr["detail"])
            agreeing = "|".join(
                f"{a}+{b}" for a, b in (
                    ("recon", "control"), ("recon", "srijan"),
                    ("control", "srijan"))
                if dv.get(a) is not None and dv.get(a) == dv.get(b))
            proposed_fields[field] = build_proposed_field(fr, status, ca_flag)
            field_rows.append({
                "gap_id": g, "trade_date": date, "symbol": sym,
                "security_id": p272r.get("security_id", ""),
                "field": field,
                "original_recon_value": fr["original_recon_value"],
                "proposed_consensus_value":
                    fr["proposed_consensus_value"],
                "verdict": fr["verdict"],
                "agreeing_sources": agreeing,
                "dissent_detail": fr["detail"],
                "field_semantics": fr["field_semantics"],
                "chronology_status": fr["chronology_status"],
                "adjustment_basis": fr["adjustment_basis"],
                "ca_flag": ca_flag,
                "status": status,
                "failed_checks": "|".join(
                    k for k, v in checks.items() if not v),
                "p272_disposition": p272r.get("disposition", ""),
                "p301_disposition": p301r.get("p269_disposition", ""),
                "p307_disposition": p307l.get(
                    "reconciled_disposition", ""),
                "admitted_records": 0})

        # Do not copy non-conflicted single-source control values into the
        # correction payload. They remain available in their source evidence;
        # this payload contains only the staged fields whose decisions are
        # explicitly represented in the field-level adjudication rows.

        proposed_record = build_proposed_record(
            g, sym, date, p272r.get("security_id", ""),
            proposed_fields, ca_not_ready)
        req_hash = sha256_obj(proposed_record)
        req_rows.append({
            "request_id": f"P308-AR-{g.split('-', 2)[-1]}",
            "gap_id": g, "trade_date": date, "symbol": sym,
            "security_id": p272r.get("security_id", ""),
            "staged_field_count": len(grows),
            "blocked_fields": "|".join(blocked_fields_g),
            "proposed_record_sha256": req_hash,
            "proposed_record_json": json.dumps(proposed_record, sort_keys=True, separators=(",", ":")),
            "p306_package_sha256": sha256_file(P306_CSV),
            "p307_audit_sha256": sha256_file(P307_AUDIT),
            "p307_commit": PINNED["p307_commit"],
            "p272_ledger_sha256": sha256_file(P272_CSV),
            "p301_ledger_sha256": sha256_file(P301_CSV),
            "p286_audit_sha256": sha256_file(P286_AUDIT),
            "p248_ca_sha256": sha256_file(P248_CA),
            "control_provenance_ref": (c_row or {}).get(
                "provenance_ref", ""),
            "control_tier": (c_row or {}).get("tier", ""),
            "control_price_basis": (c_row or {}).get(
                "price_basis", ""),
            "identity_master_present": ident is not None,
            "chronology_basis": p301r.get("chronology_basis", ""),
            "ca_basis": p301r.get("ca_basis", ""),
            "required_signoffs":
                "independent_reviewer+release_gate_owner",
            "rejection_conditions":
                "reject if official control contradicts; reject if CA "
                "basis established; reject if identity mismatch "
                "confirmed; reject if lineage independence disproven; "
                "not canonical admission",
            "status": "PENDING_INDEPENDENT_REVIEW",
            "approved_by": "",
            "admitted_records": 0})

    inputs = {p.name: sha256_file(p) for p in (
        P266_CSV, P272_CSV, P301_CSV, P306_CSV, P306_JSON, P307_AUDIT,
        P307_LEDGER, P248_CA, P286_AUDIT, P217_CSV)}
    status_counts = Counter(r["status"] for r in field_rows)
    summary = {
        "artifact": "p308_consensus_correction_staging",
        "generated_at": utcnow(),
        "command": " ".join(sys.argv),
        "python_version": sys.version.split()[0],
        "pinned_commits": PINNED,
        "inputs_sha256": inputs,
        "coverage": {
            "p307_audit_pass_gaps": len(gaps14),
            "p306_rows_for_gaps": len(staged),
            "staged_field_corrections": len(field_rows),
            "admission_requests": len(req_rows),
            "p306_rows_out_of_scope_field_level":
                sum(1 for r in p306 if r["gap_id"] not in set(gaps14)),
        },
        "counts": {
            "proposed": status_counts.get("PROPOSED_PENDING_REVIEW", 0),
            "blocked": sum(v for k, v in status_counts.items()
                           if k.startswith("BLOCKED")),
            "approved": 0, "admitted": 0,
            "by_status": dict(status_counts),
            "requests_pending": len(req_rows),
            "requests_approved": 0, "requests_admitted": 0,
        },
        "ca_readiness": "NOT_READY" if ca_not_ready else "CHECK",
        "constraints": [
            "chronology-dependent open/close remain HOLD (not staged)",
            "close_semantics_difference rows untouched",
            "CA ambiguity flagged RAW_BASIS_CA_NOT_READY_REVIEW_REQUIRED",
            "no self-approval; independent reviewer sign-off required",
            "original values and evidence hashes preserved",
        ],
        "admitted_records": 0,
        "production_activation": False,
    }

    ffields = ["gap_id", "trade_date", "symbol", "security_id", "field",
               "original_recon_value", "proposed_consensus_value",
               "verdict", "agreeing_sources", "dissent_detail",
               "field_semantics", "chronology_status",
               "adjustment_basis", "ca_flag", "status",
               "failed_checks", "p272_disposition",
               "p301_disposition", "p307_disposition",
               "admitted_records"]
    with OUT_FIELD_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ffields)
        w.writeheader()
        w.writerows(field_rows)
    OUT_FIELD_JSON.write_text(json.dumps(
        {"summary": summary, "rows": field_rows}, indent=1))

    rfields = list(req_rows[0].keys())
    with OUT_REQ_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rfields)
        w.writeheader()
        w.writerows(req_rows)
    OUT_REQ_JSON.write_text(json.dumps(
        {"summary": {k: summary[k] for k in (
            "artifact", "generated_at", "pinned_commits",
            "inputs_sha256", "coverage", "counts", "constraints",
            "admitted_records", "production_activation")},
         "requests": req_rows}, indent=1))
    return summary


def validate_request_payload(request, payload, field_rows):
    """Reject actionable fields while independent lineage remains unverified."""
    if not isinstance(payload, dict) or not isinstance(payload.get("fields"), dict):
        return [f"invalid payload {request['gap_id']}"]
    errors = []
    gap = request["gap_id"]
    for key in ("gap_id", "symbol", "trade_date", "security_id"):
        if payload.get(key) != request.get(key):
            errors.append(f"payload identity mismatch {gap}:{key}")
    fields = payload["fields"]
    expected = {"open", "high", "low", "close", "volume", "turnover"}
    staged = {norm_field(row["field"]) for row in field_rows
              if row["gap_id"] == gap}
    expected |= staged
    declared = set(filter(None, request["blocked_fields"].split("|")))
    if set(fields) != expected or declared != expected:
        errors.append(f"blocked field coverage mismatch {gap}")
    for field in expected:
        item = fields.get(field)
        if (not isinstance(item, dict) or "proposed_value" not in item
                or item["proposed_value"] is not None
                or item.get("status") not in FIELD_STATUSES
                or not item["status"].startswith("BLOCKED")
                or item.get("basis") != "BLOCKED_EVIDENCE_ONLY"):
            errors.append(f"blocked value leakage {gap}:{field}")
    return errors


def validate():
    problems = []
    try:
        verify_p307_pinned_evidence()
    except (OSError, ValueError) as exc:
        problems.append(f"P307 pinned evidence verification failed: {exc}")
    frows = list(csv.DictReader(OUT_FIELD_CSV.open(newline="")))
    rrows = list(csv.DictReader(OUT_REQ_CSV.open(newline="")))
    if len(frows) != 16:
        problems.append(f"field corrections {len(frows)} != 16")
    if len(rrows) != 14:
        problems.append(f"admission requests {len(rrows)} != 14")
    keys = [(r["gap_id"], r["field"]) for r in frows]
    if len(set(keys)) != len(keys):
        problems.append("duplicate gap+field staging rows")
    for r in frows + rrows:
        if r["admitted_records"] != "0":
            problems.append(f"admitted_records!=0 {r.get('gap_id')}")
    for r in rrows:
        try:
            payload = json.loads(r["proposed_record_json"])
            if not isinstance(payload, dict):
                raise ValueError("payload root must be an object")
            if sha256_obj(payload) != r["proposed_record_sha256"]:
                problems.append(f"payload hash mismatch {r['gap_id']}")
            payload_fields = payload.get("fields")
            if not isinstance(payload_fields, dict):
                raise ValueError("payload fields must be an object")
            request_rows = [row for row in frows
                            if row["gap_id"] == r["gap_id"]]
            staged_fields = {row["field"] for row in request_rows}
            derived = {row["field"] for row in request_rows
                       if row["status"].startswith("BLOCKED")}
            declared = set(filter(None, r["blocked_fields"].split("|")))
            payload_blocked = {
                field for field, item in payload_fields.items()
                if isinstance(item, dict)
                and str(item.get("status", "")).startswith("BLOCKED")
            }
            if derived != staged_fields:
                problems.append(f"unblocked staged field {r['gap_id']}")
            if declared != derived:
                problems.append(f"blocked membership mismatch {r['gap_id']}")
            if set(payload_fields) != staged_fields:
                problems.append(f"payload field set mismatch {r['gap_id']}")
            if payload_blocked != derived:
                problems.append(f"payload blocked status mismatch {r['gap_id']}")
            for field in staged_fields | payload_blocked:
                item = payload_fields.get(field)
                if (not isinstance(item, dict)
                        or "proposed_value" not in item
                        or item.get("proposed_value") is not None
                        or not str(item.get("status", "")).startswith("BLOCKED")
                        or item.get("basis") != "BLOCKED_EVIDENCE_ONLY"):
                    problems.append(f"blocked value leakage {r['gap_id']}:{field}")
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            problems.append(f"invalid payload {r['gap_id']}")
        if r["status"] != "PENDING_INDEPENDENT_REVIEW":
            problems.append(f"request not pending {r['gap_id']}")
        if r["approved_by"]:
            problems.append(f"self-approved {r['gap_id']}")
    # staged fields must be exactly the P306 rows for the 14 gaps
    p306 = load_csv(P306_CSV)
    audit = {r["gap_id"] for r in load_csv(P307_AUDIT)
             if r["audit_passed"] == "True"}
    expected = {(r["gap_id"], r["field"]) for r in p306
                if r["gap_id"] in audit}
    if set(keys) != expected:
        problems.append("staged key set != P306 keys for 14 gaps")
    # every staged field must be order-independent
    for r in frows:
        if norm_field(r["field"]) in ORDER_DEPENDENT:
            problems.append(f"order-dependent staged {r['gap_id']}")
    if problems:
        for p in problems:
            print("FAIL:", p)
        return 1
    print(f"OK: {len(frows)} field corrections, {len(rrows)} requests, "
          f"all PENDING_INDEPENDENT_REVIEW, admitted_records=0")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("validate")
    args = ap.parse_args()
    if args.cmd == "run":
        s = run()
        print(json.dumps(s["counts"], indent=1))
        print(json.dumps(s["coverage"], indent=1))
    else:
        sys.exit(validate())


if __name__ == "__main__":
    main()
