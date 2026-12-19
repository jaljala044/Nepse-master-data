#!/usr/bin/env python3
"""P309 — correction staging + admission requests for the 14 P307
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
import io
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-15"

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

OUT_FIELD_CSV = EV / f"p309_field_corrections_{STAMP}.csv"
OUT_FIELD_JSON = EV / f"p309_field_corrections_{STAMP}.json"
OUT_REQ_CSV = EV / f"p309_admission_requests_{STAMP}.csv"
OUT_REQ_JSON = EV / f"p309_admission_requests_{STAMP}.json"
DOC = ROOT / "docs" / f"P309_CONSENSUS_CORRECTION_STAGING_{STAMP}.md"

PINNED = {
    "p266_commit": "dd0dadf56e6625c30e38b428ce724234d5de6e14",
    "p272_commit": "af4a7fdd5a19e5f71259f156eee74a0df8c1d735",
    "p301_commit": "48061409078b19ec642aa162250af9f4c168f463",
    "p306_commit": "c64422617ff1af52d64d97b914277ac35aeb754d",
    "p307_commit": "074aee95c50b1b573c8840d4882e7ff1d3310d8c",
}

SOURCE_PINS = {
    "p266_gap_inventory_2015_2016_2026-12-01.csv": "cdcec98eeff7f5ac2aab8a5b7e4571c56be6530e2a890fedd1f9c953f25c6c2f",
    "p272_ohlcv_conflict_adjudication_2026-12-01.csv": "9bf3236c37df109fc1f2038cc7eaab737df5cb8535e23a32409e7f7afb6b4a74",
    "p301_ohlcv_conflict_adjudication_2026-12-01.csv": "da7e1697d844d9c1ec501469a9e99fc4905d774eb81048690fd2efac75483117",
    "p306_consensus_review_package_2026-12-01.csv": "04ee582a19777ed83a892007c3b7ccb17d4036ba337a92de0f0227dd3bf70935",
    "p306_consensus_review_package_2026-12-01.json": "286c30a58df86676f3efcf13bf658625a433e0c4debfb6f74df963f97521cc6e",
    "p307_consensus_candidate_audit_2026-12-01.csv": "fe52ac28c0f58415e407e2c5391b5df9b1104cfde829f5cd929e5b6d0943dcca",
    "p307_ohlcv_adjudication_reconciliation_2026-12-01.csv": "27b9b5ac1932af17e133d4d7e1cef4c9850b58c07b90b454d5d68918dc35833e",
    "p248_ca_adjustment_readiness.json": "6c9c37ab1cc908eddd2cbaebf7a8ec91a65cbc59047b39294d4656ea22d2ae94",
    "p286_chronology_audit.json": "5081ab5fcf5af48e2491e93f4cef4f3a3cbc247d954e812d2890d2f07fb47d3c",
    "p217_security_identity_master.csv": "78d92c65705aa1c4616f139f231aca7746c19071d2df4363f7656d965029cfc8"
}


# Git blob identities retrieved from the immutable review baseline, not
# evidence of independent upstream origin.
SOURCE_BLOB_BASELINE = "1ab12830fbc4a3bb7ad0df428c44e8329f1ea47a"
SOURCE_BLOB_PINS = {
    "evidence/p213_reconstructed_ohlcv_v2/2015-08-06.csv": "7c441f0f6499b05f9ebe4085708234a21be43e67",
    "evidence/p213_reconstructed_ohlcv_v2/2015-11-03.csv": "67811b1747f01a4a728c7951b581d3f8c6be5fea",
    "evidence/p213_reconstructed_ohlcv_v2/2015-11-29.csv": "dd8beb544fd6a3cca9175b303f12182c7c6bf4e6",
    "evidence/p213_reconstructed_ohlcv_v2/2016-01-17.csv": "496c336dfd64852e061adcecc6cfa1dcc8bb3562",
    "evidence/p213_reconstructed_ohlcv_v2/2016-05-12.csv": "b3a2ea3b6d61d97dd3a9042865bf19344ea1a825",
    "evidence/p213_reconstructed_ohlcv_v2/2016-06-09.csv": "481e6abb25a05cdf8877000e3eeed4b02af5c752",
    "evidence/p213_reconstructed_ohlcv_v2/2016-07-04.csv": "ea398449319b6b768b4b6d16d585b951a72ef68b",
    "evidence/p213_reconstructed_ohlcv_v2/2016-07-25.csv": "32db532c711e4980b65b8cdbe2530752d86d9e9c",
    "evidence/p213_reconstructed_ohlcv_v2/2016-11-08.csv": "444463c7706ccc39ee51007a9b1ce83565ebfee5",
    "verified/ohlcv/daily/ohlcv_verified_2015.csv": "a2e6c82bf743d8afb0157aa9eb5719fdc4f9e9b4",
    "verified/ohlcv/daily/ohlcv_verified_2016.csv": "0de3ee7d29cc96f305b8b90762cb7c354ab0580a"
}


# SHA-256 of the same Git-blob-qualified bytes, hosted CI 50099623686.
UNDERLYING_SHA256_PINS = {
    "evidence/p213_reconstructed_ohlcv_v2/2015-08-06.csv": "1ef111736dbe6d7c3e4112391b2d0bcb03eef722a5d7b2be3242a6cbc280f1e8",
    "evidence/p213_reconstructed_ohlcv_v2/2015-11-03.csv": "dbb8f25fdcb77d83a933890bc80622fde131be47302e9bddb723df2112d78045",
    "evidence/p213_reconstructed_ohlcv_v2/2015-11-29.csv": "c257627ba620a188a92f05a0b069a6bd577c0b2eccb377a213b4b1e40cb507e7",
    "evidence/p213_reconstructed_ohlcv_v2/2016-01-17.csv": "9181317cf69ed5075e56e63fc46288cbf7a562916d24f7e5368e22371223b4b2",
    "evidence/p213_reconstructed_ohlcv_v2/2016-05-12.csv": "0f172eb368a4e8d1ac405cd86b655749976994017873b42f694c6a0b71cdcb51",
    "evidence/p213_reconstructed_ohlcv_v2/2016-06-09.csv": "4300e6278d43f9183dc2d2010ab12bf8aa383556d441da3d3e09cf37103e34f5",
    "evidence/p213_reconstructed_ohlcv_v2/2016-07-04.csv": "18602abee0db61df501f27c0c6a051ba371102a94b9770576d15909e556d5a43",
    "evidence/p213_reconstructed_ohlcv_v2/2016-07-25.csv": "ea66fe66e9a8cd877ffb4173bb6975b433fc5c2cf303e866570e98404875950e",
    "evidence/p213_reconstructed_ohlcv_v2/2016-11-08.csv": "ee5fe1083fa82d259548c11c8e86168afacd5ae07e74ed3823674c4093d7ec36",
    "verified/ohlcv/daily/ohlcv_verified_2015.csv": "e96090c8e3d5fa93a9563258812549ece196231b56a3e5528d433dc751131f0e",
    "verified/ohlcv/daily/ohlcv_verified_2016.csv": "56e4bf191a6af48920cd51a6e6add5da0f73f45a7e1a3d8790970da125f3c65d"
}


def pinned_source_rows(path):
    key = path.relative_to(ROOT).as_posix()
    expected = SOURCE_BLOB_PINS.get(key)
    if expected is None:
        raise ValueError("unpinned underlying source: " + key)
    raw = path.read_bytes()
    # Git's object identity includes the blob header; verify the exact
    # snapshot that will be parsed, not a second filesystem read.
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    if blob != expected:
        raise ValueError("underlying source blob mismatch: " + key)
    if hashlib.sha256(raw).hexdigest() != UNDERLYING_SHA256_PINS.get(key):
        raise ValueError("underlying source SHA-256 mismatch: " + key)
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline="")))


def verify_input_pins():
    """Read each pinned ledger once; return the exact verified bytes."""
    snapshots = {}
    for name, expected in SOURCE_PINS.items():
        raw = (EV / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("source digest mismatch: " + name)
        snapshots[name] = raw
    return snapshots


def ledger_csv(snapshots, path):
    return list(csv.DictReader(io.StringIO(
        snapshots[path.name].decode("utf-8-sig"), newline="")))


def ledger_json(snapshots, path):
    return json.loads(snapshots[path.name])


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
        for r in pinned_source_rows(p):
            key = (r["symbol"], r["trade_date"])
            if key in keys:
                if key in out:
                    raise ValueError("duplicate control source row: " + str(key))
                out[key] = r
    return out


def recon_row_for(sym, date):
    p = P213_DIR / f"{date}.csv"
    matches = [r for r in pinned_source_rows(p) if r["symbol"] == sym]
    if len(matches) > 1:
        raise ValueError("duplicate reconstruction source row: " + str((sym, date)))
    return matches[0] if matches else None


def identity_map(snapshots):
    return {r["symbol"]: r for r in ledger_csv(snapshots, P217_CSV)}


def verify_field(row306, audit_row, ctrl_row, ident_row):
    """Deterministic per-field verification. Returns (status, checks)."""
    checks = {}
    field = norm_field(row306["field"])
    checks["order_independent"] = field not in ORDER_DEPENDENT

    vals = parse_detail(row306["detail"])
    checks["three_sources_present"] = all(
        vals.get(source) is not None for source in ("recon", "control", "srijan"))
    # proposed value must equal a two-source agreement across distinct
    # lineages, and original must equal the recon value
    prop = dec(row306["proposed_consensus_value"])
    orig = dec(row306["original_recon_value"])
    checks["original_is_recon"] = orig is not None and vals.get("recon") == orig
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
                vals.get(k) is not None and dec(str(fr.get(k))) == vals.get(k)
                for k in ("recon", "control", "srijan"))
        except (json.JSONDecodeError, KeyError):
            checks["p307_values_match"] = False
    else:
        checks["p307_values_match"] = False

    # identity: symbol must exist in identity master; security_id carried
    checks["identity_master_present"] = ident_row is not None
    checks["symbol_in_identity_master"] = ident_row is not None

    checks["control_value_matches"] = (ctrl_row is not None and vals.get("control") is not None
                                       and dec(ctrl_row.get(field)) == vals["control"])
    # price basis: control must be raw; CA unresolved -> flag, not block
    if field in PRICE_FIELDS:
        checks["control_price_basis_raw"] = (
            ctrl_row is not None and ctrl_row.get("price_basis") == "raw")
    else:
        checks["control_price_basis_raw"] = True

    failed = [k for k, v in checks.items() if not v]
    if not failed:
        status = "PROPOSED_PENDING_REVIEW"
    elif failed == ["proposed_matches_agreement"]:
        # P306's proposed value contradicts its own consensus verdict
        # (e.g. FLOORSHEET_SRIJAN rows carry the dissenting control value)
        status = "BLOCKED_PROPOSED_VALUE_CONTRADICTS_CONSENSUS"
    else:
        status = "BLOCKED_INSUFFICIENT_EVIDENCE"
    return status, checks


def run(output_dir=None):
    if output_dir is None:
        raise ValueError("a new versioned output directory is required")
    output_dir = Path(output_dir).resolve()
    if output_dir.exists():
        raise FileExistsError(output_dir)
    snapshots = verify_input_pins()
    inputs = {name: hashlib.sha256(raw).hexdigest()
              for name, raw in snapshots.items()}
    p306 = ledger_csv(snapshots, P306_CSV)
    p307_audit = {r["gap_id"]: r for r in ledger_csv(snapshots, P307_AUDIT)}
    p307_ledger = {r["gap_id"]: r for r in ledger_csv(snapshots, P307_LEDGER)}
    p272 = {r["gap_id"]: r for r in ledger_csv(snapshots, P272_CSV)}
    p301 = {r["gap_id"]: r for r in ledger_csv(snapshots, P301_CSV)}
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
    idents = identity_map(snapshots)
    ca = ledger_json(snapshots, P248_CA)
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
            status, checks = verify_field(fr, audit, c_row, ident)
            # No independent source-lineage verification is available yet.
            # Withhold every actionable value until that gate is qualified.
            if status == "PROPOSED_PENDING_REVIEW":
                status = "BLOCKED_INSUFFICIENT_EVIDENCE"
                checks["independent_source_lineage_verified"] = False
            field = norm_field(fr["field"])
            expected_recon = parse_detail(fr["detail"]).get("recon")
            checks["reconstruction_value_matches"] = (rr is not None and expected_recon is not None and dec(rr.get(field)) == expected_recon)
            checks["independent_source_lineage_verified"] = False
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
            proposed_fields[field] = {
                "proposed_value": None,
                "status": status,
                "basis": "SECONDARY_CONSENSUS_REVIEW",
                "ca_flag": ca_flag}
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

        # non-conflicted fields from control row (single-source research)
        all_fields = ["open", "high", "low", "close", "volume",
                      "turnover"]
        for f in all_fields:
            if f in proposed_fields:
                continue
            proposed_fields[f] = {
                "proposed_value": None,
                "status": "BLOCKED_INSUFFICIENT_EVIDENCE",
                "basis": "CONTROL_SINGLE_SOURCE_RESEARCH",
                "ca_flag": ("RAW_BASIS_CA_NOT_READY_REVIEW_REQUIRED"
                            if f in PRICE_FIELDS else "NOT_APPLICABLE")}

        blocked_fields_g = sorted(proposed_fields)
        proposed_record = {
            "gap_id": g, "symbol": sym, "trade_date": date,
            "security_id": p272r.get("security_id", ""),
            "fields": proposed_fields,
            "chronology_status": "ORDER_INDEPENDENT_FIELDS_ONLY",
            "ca_readiness": "NOT_READY" if ca_not_ready else "READY",
            "record_status": "RESEARCH_TIER_NOT_CANONICAL"}
        req_hash = sha256_obj(proposed_record)
        req_rows.append({
            "request_id": f"P309-AR-{g.split('-', 2)[-1]}",
            "gap_id": g, "trade_date": date, "symbol": sym,
            "security_id": p272r.get("security_id", ""),
            "staged_field_count": len(grows),
            "blocked_fields": "|".join(blocked_fields_g),
            "proposed_record_sha256": req_hash,
            "proposed_record": proposed_record,
            "p306_package_sha256": inputs[P306_CSV.name],
            "p307_audit_sha256": inputs[P307_AUDIT.name],
            "p272_ledger_sha256": inputs[P272_CSV.name],
            "p301_ledger_sha256": inputs[P301_CSV.name],
            "p286_audit_sha256": inputs[P286_AUDIT.name],
            "p248_ca_sha256": inputs[P248_CA.name],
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
            "status": "BLOCKED_SOURCE_VERIFICATION",
            "approved_by": "",
            "admitted_records": 0})

    status_counts = Counter(r["status"] for r in field_rows)
    summary = {
        "artifact": "p309_consensus_correction_staging",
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
            "fields_verified_from_pinned_sources": 0,
            "request_payloads_reproducible": len(req_rows),
            "source_lineages_independently_established": 0,
            "approved": 0, "admitted": 0,
            "by_status": dict(status_counts),
            "requests_pending": 0,
            "requests_blocked": len(req_rows),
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
    output_dir.mkdir(parents=True, exist_ok=False)
    with (output_dir / OUT_FIELD_CSV.name).open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ffields)
        w.writeheader()
        w.writerows(field_rows)
    with (output_dir / OUT_FIELD_JSON.name).open("x") as f:
        json.dump({"summary": summary, "rows": field_rows}, f, indent=1)

    rfields = list(req_rows[0].keys())
    with (output_dir / OUT_REQ_CSV.name).open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rfields)
        w.writeheader()
        w.writerows([{**r, "proposed_record": json.dumps(r["proposed_record"], sort_keys=True)} for r in req_rows])
    with (output_dir / OUT_REQ_JSON.name).open("x") as f:
        json.dump({"summary": {k: summary[k] for k in (
            "artifact", "generated_at", "pinned_commits",
            "inputs_sha256", "coverage", "counts", "constraints",
            "admitted_records", "production_activation")},
         "requests": req_rows}, f, indent=1)
    return summary


def validate_blocked_payload(request, payload):
    """Validate the complete blocked payload, not just its self-reported digest."""
    problems = []
    if not isinstance(payload, dict):
        return ["invalid payload object"]
    expected_keys = {"gap_id", "symbol", "trade_date", "security_id", "fields",
                     "chronology_status", "ca_readiness", "record_status"}
    if set(payload) != expected_keys:
        return ["unexpected payload keys"]
    if sha256_obj(payload) != request["proposed_record_sha256"]:
        problems.append("payload hash mismatch")
    if any(payload[k] != request[k] for k in ("gap_id", "symbol", "trade_date", "security_id")):
        problems.append("payload identity mismatch")
    if payload["record_status"] != "RESEARCH_TIER_NOT_CANONICAL":
        problems.append("invalid record status")
    if payload["chronology_status"] != "ORDER_INDEPENDENT_FIELDS_ONLY":
        problems.append("invalid chronology status")
    if payload["ca_readiness"] != "NOT_READY":
        problems.append("invalid CA readiness")
    expected_request_id = f"P309-AR-{payload['gap_id'].split('-', 2)[-1]}"
    if request.get("request_id") != expected_request_id:
        problems.append("request ID mismatch")
    fields = payload["fields"]
    if not isinstance(fields, dict) or set(fields) != {"open", "high", "low", "close", "volume", "turnover"}:
        return problems + ["invalid field coverage"]
    if set(request["blocked_fields"].split("|")) != set(fields):
        problems.append("blocked field coverage mismatch")
    for field, value in fields.items():
        if not isinstance(value, dict) or set(value) != {"proposed_value", "status", "basis", "ca_flag"}:
            problems.append("invalid blocked field schema")
            continue
        if value["proposed_value"] is not None:
            problems.append("actionable value in blocked payload")
        if value["status"] not in FIELD_STATUSES or not value["status"].startswith("BLOCKED"):
            problems.append("invalid blocked field status")
        expected_ca_flag = ("RAW_BASIS_CA_NOT_READY_REVIEW_REQUIRED"
                            if field in PRICE_FIELDS else "NOT_APPLICABLE")
        if value["ca_flag"] != expected_ca_flag:
            problems.append("invalid CA flag")
    return problems


def validate_output_bindings(frows, rrows, field_doc, request_doc,
                             p306, p272, audit):
    """Bind all four outputs to each other and to the pinned input identities."""
    problems = []
    expected = {}
    identities = {}
    security = {}
    for row in p272:
        gap = row["gap_id"]
        if gap in audit:
            if gap in security:
                problems.append("duplicate pinned P272 gap " + gap)
            security[gap] = row["security_id"]
    for row in p306:
        gap = row["gap_id"]
        if gap not in audit:
            continue
        key = (gap, row["field"])
        if key in expected:
            problems.append("duplicate pinned field " + str(key))
        expected[key] = row
        identity = (row["symbol"], row["trade_date"], security.get(gap))
        if gap in identities and identities[gap] != identity:
            problems.append("inconsistent pinned identity " + gap)
        identities[gap] = identity
    if set(identities) != audit or set(security) != audit:
        problems.append("incomplete pinned gap identities")
    if len(rrows) != len(audit) or {r["gap_id"] for r in rrows} != audit:
        problems.append("request gap set mismatch")
    if len(frows) != len(expected) or {(r["gap_id"], r["field"]) for r in frows} != set(expected):
        problems.append("staged field key set mismatch")
    def csv_form(row):
        return {k: (json.dumps(v, sort_keys=True) if k == "proposed_record"
                    else "" if v is None else str(v)) for k, v in row.items()}
    for rows, doc, name, key in (
        (frows, field_doc, "rows", lambda r: (r["gap_id"], r["field"])),
        (rrows, request_doc, "requests", lambda r: r["request_id"]),
    ):
        other = doc[name]
        by_key = {key(r): r for r in other}
        if len(other) != len(rows) or len(by_key) != len(other):
            problems.append("JSON/CSV count or duplicate mismatch " + name)
        for row in rows:
            counterpart = by_key.get(key(row))
            if counterpart is None or csv_form(counterpart) != row:
                problems.append("JSON/CSV row mismatch " + name + " " + row["gap_id"])
            if counterpart is not None and (type(counterpart.get("admitted_records")) is not int
                                            or counterpart["admitted_records"] != 0):
                problems.append("JSON admission marker mismatch " + name)
            if name == "requests" and counterpart is not None and counterpart.get("approved_by") != "":
                problems.append("JSON approval marker mismatch")
    fs, rs = field_doc["summary"], request_doc["summary"]
    if not rs or any(k not in fs or fs[k] != v for k, v in rs.items()):
        problems.append("output generation summary mismatch")
    for summary in (fs, rs):
        if (type(summary.get("admitted_records")) is not int
                or summary["admitted_records"] != 0
                or summary.get("production_activation") is not False):
            problems.append("unsafe output summary")
        if summary.get("pinned_commits") != PINNED or summary.get("inputs_sha256") != SOURCE_PINS:
            problems.append("output summary source pins mismatch")
    expected_counts = {
        "proposed": 0, "blocked": len(frows),
        "fields_verified_from_pinned_sources": 0,
        "request_payloads_reproducible": len(rrows),
        "source_lineages_independently_established": 0,
        "approved": 0, "admitted": 0, "requests_pending": 0,
        "requests_blocked": len(rrows), "requests_approved": 0,
        "requests_admitted": 0,
        "by_status": dict(Counter(r["status"] for r in frows)),
    }
    for summary in (fs, rs):
        counts = summary.get("counts", {})
        if counts != expected_counts or any(type(counts.get(k)) is not int
                for k in expected_counts if k != "by_status"):
            problems.append("summary count mismatch")
    request_pins = {
        "p306_package_sha256": P306_CSV.name,
        "p307_audit_sha256": P307_AUDIT.name,
        "p272_ledger_sha256": P272_CSV.name,
        "p301_ledger_sha256": P301_CSV.name,
        "p286_audit_sha256": P286_AUDIT.name,
        "p248_ca_sha256": P248_CA.name,
    }
    for row in rrows:
        for key, name in request_pins.items():
            if row.get(key) != SOURCE_PINS[name]:
                problems.append("request source digest mismatch " + key)
    for row in frows + rrows:
        gap = row["gap_id"]
        if (row["symbol"], row["trade_date"], row["security_id"]) != identities.get(gap):
            problems.append("pinned source identity mismatch " + gap)
        if row["admitted_records"] != "0":
            problems.append("admitted_records!=0 " + gap)
    for row in frows:
        source = expected.get((row["gap_id"], row["field"]))
        if source is not None:
            for out_key, in_key in (
                ("original_recon_value", "original_recon_value"),
                ("proposed_consensus_value", "proposed_consensus_value"),
                ("verdict", "verdict"), ("dissent_detail", "detail"),
                ("field_semantics", "field_semantics"),
                ("chronology_status", "chronology_status"),
                ("adjustment_basis", "adjustment_basis"),
            ):
                if row[out_key] != source[in_key]:
                    problems.append("pinned field value mismatch " + row["gap_id"] + " " + out_key)
        if row["status"] not in FIELD_STATUSES or not row["status"].startswith("BLOCKED"):
            problems.append("invalid field status " + row["gap_id"])
        if norm_field(row["field"]) in ORDER_DEPENDENT:
            problems.append("order-dependent staged " + row["gap_id"])
    correction_status = {(row["gap_id"], norm_field(row["field"])): row["status"]
                         for row in frows}
    for row in rrows:
        if row["status"] != "BLOCKED_SOURCE_VERIFICATION" or row["approved_by"] != "":
            problems.append("unsafe request status " + row["gap_id"])
        if row.get("required_signoffs") != "independent_reviewer+release_gate_owner":
            problems.append("invalid required signoffs " + row["gap_id"])
        rejection_conditions = row.get("rejection_conditions")
        if not isinstance(rejection_conditions, str) or not rejection_conditions.strip():
            problems.append("missing rejection conditions " + row["gap_id"])
        payload = json.loads(row["proposed_record"])
        problems.extend(validate_blocked_payload(row, payload))
        if isinstance(payload, dict) and isinstance(payload.get("fields"), dict):
            for (gap, field_name), expected_status in correction_status.items():
                if gap == row["gap_id"]:
                    payload_status = payload["fields"].get(field_name, {}).get("status")
                    if payload_status != expected_status:
                        problems.append("request payload status mismatch " + gap + " " + field_name)
    return problems


def validate(output_dir=None):
    output_dir = Path(output_dir) if output_dir is not None else EV
    try:
        snapshots = verify_input_pins()
        frows = load_csv(output_dir / OUT_FIELD_CSV.name)
        rrows = load_csv(output_dir / OUT_REQ_CSV.name)
        audit = {r["gap_id"] for r in ledger_csv(snapshots, P307_AUDIT)
                 if r["audit_passed"] == "True"}
        problems = validate_output_bindings(
            frows, rrows, load_json(output_dir / OUT_FIELD_JSON.name), load_json(output_dir / OUT_REQ_JSON.name),
            ledger_csv(snapshots, P306_CSV), ledger_csv(snapshots, P272_CSV), audit)
        if len(frows) != 16 or len(rrows) != 14 or len(audit) != 14:
            problems.append("unexpected P309 denominator")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        problems = ["invalid or incomplete output set: " + str(exc)]
    if problems:
        for p in problems:
            print("FAIL:", p)
        return 1
    print(f"OK: {len(frows)} field corrections, {len(rrows)} requests, "
          f"all BLOCKED_SOURCE_VERIFICATION, admitted_records=0")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run").add_argument("--output-dir", required=True, type=Path)
    sub.add_parser("validate").add_argument("--output-dir", type=Path)
    args = ap.parse_args()
    if args.cmd == "run":
        s = run(args.output_dir)
        print(json.dumps(s["counts"], indent=1))
        print(json.dumps(s["coverage"], indent=1))
    else:
        sys.exit(validate(args.output_dir))


if __name__ == "__main__":
    main()
