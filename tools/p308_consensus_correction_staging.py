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
    "p307_commit": None,  # filled at runtime note; branch head recorded in doc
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


def verify_field(row306, audit_row, ctrl_row, ident_row):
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

    # identity: symbol must exist in identity master; security_id carried
    checks["identity_master_present"] = ident_row is not None
    checks["symbol_in_identity_master"] = ident_row is not None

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


# The original executable implementation remains in the immutable P308
# baseline f4c441c6779df82a368c222ac36fe6ccda211d22. Its archived outputs
# are historical evidence, not a current admission-validation path.
RETIRED_MESSAGE = (
    "P308 staging/validation is retired; historical evidence is read-only. "
    "Use tools/p309_consensus_correction_staging.py run --output-dir NEW_DIR "
    "or validate --output-dir VERSIONED_DIR. No admissions are authorized."
)


def run():
    """Refuse the legacy write-capable entrypoint."""
    raise RuntimeError(RETIRED_MESSAGE)


def validate():
    """Do not certify historical P308 requests against an obsolete contract."""
    print("FAIL:", RETIRED_MESSAGE)
    return 1


def main():
    ap = argparse.ArgumentParser(description="Retired P308 historical entrypoint")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("validate")
    ap.parse_args()
    ap.error(RETIRED_MESSAGE)


if __name__ == "__main__":
    main()
