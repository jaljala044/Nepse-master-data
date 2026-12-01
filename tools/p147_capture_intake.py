#!/usr/bin/env python3
"""P147 capture intake CLI.

Imports owner-supplied official-source captures described by a manifest that
conforms to evidence/p147_capture_manifest_schema.json. Preserves raw bytes
immutably under evidence/captures/<UTC-date>/, verifies SHA-256 and size,
records provenance, and rejects malformed input. Dry-run is the default;
--apply performs the copy. Never promotes lifecycle records: admitted_records
stays 0 and capture records are evidence-intake metadata only.

Usage:
  python3 tools/p147_capture_intake.py validate --manifest M.json
  python3 tools/p147_capture_intake.py import --manifest M.json [--apply]
  python3 tools/p147_capture_intake.py readiness
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "evidence" / "p147_capture_manifest_schema.json"
CAPTURES_ROOT = ROOT / "evidence" / "captures"
READINESS_OUT = ROOT / "evidence" / "p147_capture_readiness_2026-12-01.json"
MATRIX_JSON = ROOT / "evidence" / "p146_primary_evidence_matrix_2026-12-01.json"
QUEUE_CSV = ROOT / "evidence" / "p146_primary_evidence_request_matrix_2026-12-01.csv"

HEX64 = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REQUIRED_FIELDS = [
    "capture_id", "source_authority", "source_url_or_document_id",
    "retrieved_at", "capture_environment", "content_type",
    "sha256", "byte_size", "raw_path", "parser_version",
]
ALLOWED_FIELDS = set(REQUIRED_FIELDS) | {
    "parsed_path", "security_id", "isin", "symbol",
    "effective_date", "document_kind", "notes",
}
AUTHORITIES = {"official", "secondary", "synthetic"}
DOC_KINDS = {
    "security_classification", "listing_notice", "trading_commencement",
    "corporate_action", "isin_allotment", "daily_bulletin",
    "floorsheet", "other",
}


def _parse_ts(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def validate_manifest(manifest: dict, base_dir: Path) -> list[str]:
    """Return list of validation errors; empty means valid."""
    errors: list[str] = []
    if manifest.get("manifest_version") != "p147.v1":
        errors.append("manifest_version must be 'p147.v1'")
    gen = _parse_ts(str(manifest.get("generated_at", "")))
    if gen is None:
        errors.append("generated_at missing or not timezone-aware ISO-8601")
    if not manifest.get("generated_by"):
        errors.append("generated_by missing")
    captures = manifest.get("captures")
    if not isinstance(captures, list) or not captures:
        errors.append("captures must be a non-empty list")
        return errors

    seen_ids: set[str] = set()
    now = datetime.now(timezone.utc)
    for i, cap in enumerate(captures):
        tag = f"captures[{i}]"
        if not isinstance(cap, dict):
            errors.append(f"{tag}: not an object")
            continue
        cid = cap.get("capture_id", f"<{i}>")
        tag = f"capture {cid}"
        missing = [f for f in REQUIRED_FIELDS if f not in cap]
        if missing:
            errors.append(f"{tag}: missing fields {missing}")
        unknown = set(cap) - ALLOWED_FIELDS
        if unknown:
            errors.append(f"{tag}: unknown fields {sorted(unknown)}")
        if cap.get("capture_id") in seen_ids:
            errors.append(f"{tag}: duplicate capture_id")
        seen_ids.add(cap.get("capture_id"))
        if cap.get("source_authority") not in AUTHORITIES:
            errors.append(f"{tag}: source_authority must be one of {sorted(AUTHORITIES)}")
        ret = _parse_ts(str(cap.get("retrieved_at", "")))
        if ret is None:
            errors.append(f"{tag}: retrieved_at missing or not timezone-aware ISO-8601")
        elif ret > now:
            errors.append(f"{tag}: retrieved_at is in the future")
        sha = str(cap.get("sha256", ""))
        if not HEX64.match(sha):
            errors.append(f"{tag}: sha256 must be 64 lowercase hex chars")
        if not isinstance(cap.get("byte_size"), int) or cap.get("byte_size", 0) < 1:
            errors.append(f"{tag}: byte_size must be a positive integer")
        raw = cap.get("raw_path")
        if raw:
            p = (base_dir / raw).resolve()
            if not p.is_file():
                errors.append(f"{tag}: raw_path not found: {raw}")
            else:
                data = p.read_bytes()
                if len(data) != cap.get("byte_size"):
                    errors.append(f"{tag}: byte_size mismatch ({len(data)} != {cap['byte_size']})")
                if hashlib.sha256(data).hexdigest() != sha:
                    errors.append(f"{tag}: sha256 mismatch for {raw}")
        if cap.get("effective_date") and not DATE_RE.match(str(cap["effective_date"])):
            errors.append(f"{tag}: effective_date must be YYYY-MM-DD")
        if cap.get("isin") and cap["isin"] and not re.match(r"^NPE[0-9A-Z]{8}$", str(cap["isin"])):
            errors.append(f"{tag}: isin malformed")
        if cap.get("document_kind") and cap["document_kind"] not in DOC_KINDS:
            errors.append(f"{tag}: document_kind must be one of {sorted(DOC_KINDS)}")
        if cap.get("source_authority") == "synthetic" and cap.get("document_kind") in (
                "security_classification", "listing_notice", "trading_commencement",
                "isin_allotment", "daily_bulletin", "floorsheet"):
            errors.append(f"{tag}: synthetic source cannot claim official document_kind")
    return errors


def cmd_validate(args) -> int:
    mpath = Path(args.manifest)
    manifest = json.loads(mpath.read_text())
    errors = validate_manifest(manifest, mpath.parent)
    if errors:
        for e in errors:
            print(f"ERROR: {e}")
        return 1
    print(f"OK: {len(manifest['captures'])} capture(s) valid")
    return 0


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def cmd_import(args) -> int:
    mpath = Path(args.manifest)
    manifest = json.loads(mpath.read_text())
    errors = validate_manifest(manifest, mpath.parent)
    if errors:
        for e in errors:
            print(f"ERROR: {e}")
        return 1
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    dest_dir = CAPTURES_ROOT / stamp
    plan = []
    for cap in manifest["captures"]:
        src = (mpath.parent / cap["raw_path"]).resolve()
        dest = dest_dir / f"{cap['capture_id']}_{Path(cap['raw_path']).name}"
        plan.append((src, dest, cap))
    if not args.apply:
        print(f"DRY-RUN: would import {len(plan)} capture(s) to {_rel(dest_dir)}")
        for src, dest, cap in plan:
            print(f"  {cap['capture_id']} ({cap['source_authority']}/{cap.get('document_kind','-')}) "
                  f"{src.name} -> {_rel(dest)}")
        return 0
    dest_dir.mkdir(parents=True, exist_ok=True)
    imported = []
    for src, dest, cap in plan:
        if dest.exists():
            print(f"ERROR: destination exists, refusing overwrite: {dest}")
            return 1
        shutil.copyfile(src, dest)
        imported.append({"capture_id": cap["capture_id"], "stored_path": str(_rel(dest)),
                         "sha256": cap["sha256"], "byte_size": cap["byte_size"],
                         "source_authority": cap["source_authority"],
                         "document_kind": cap.get("document_kind"),
                         "symbol": cap.get("symbol"), "isin": cap.get("isin"),
                         "effective_date": cap.get("effective_date"),
                         "admitted_records": 0})
    index = dest_dir / "import_index.json"
    index.write_text(json.dumps({
        "admitted_records": 0,
        "artifact": "p147_capture_import_index",
        "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "manifest": str(mpath),
        "captures": imported,
    }, indent=1) + "\n")
    print(f"IMPORTED {len(imported)} capture(s) -> {_rel(dest_dir)}; admitted_records=0")
    return 0


def cmd_readiness(args) -> int:
    matrix = json.loads(MATRIX_JSON.read_text())
    rows = []
    for sym in matrix["symbols"]:
        missing = {
            "VERIFIED_PRIMARY": ["independent review sign-off"],
            "PARTIAL_PRIMARY": [
                "contemporaneous NEPSE security-classification snapshot at trading-start era",
                "trading-commencement circular",
                "ISIN/security-id record at start era",
            ],
            "COVERAGE_GAP": [
                "pre-2012 NEPSE daily bulletin or floorsheet archive",
                "contemporaneous listing/trading-commencement notices",
            ],
            "SECONDARY_ONLY": ["any official-source artifact"],
            "NO_EVIDENCE": ["all official-source artifacts"],
        }[sym["status"]]
        if sym["identity_boundary_case"]:
            missing += ["corporate-action/continuity record",
                        "historical ISIN change log"]
        if sym["sparse_or_relisted_review"]:
            missing += ["re-listing/restructuring record for pre-archive period"]
        rows.append({
            "symbol": sym["symbol"], "cohort": sym["cohort"],
            "p146_status": sym["status"], "tier": sym["tier"],
            "identity_boundary_case": sym["identity_boundary_case"],
            "missing_primary_artifacts": missing,
            "request_queue_priority": 1 if sym["status"] == "PARTIAL_PRIMARY" else 2,
            "admitted_records": 0,
        })
    order = {"scanner_unverified_62": 0, "masterdata_only_15": 1}
    cohort_rank = {"PARTIAL_PRIMARY": 0, "COVERAGE_GAP": 1,
                   "VERIFIED_PRIMARY": 2, "SECONDARY_ONLY": 3, "NO_EVIDENCE": 4}
    rows.sort(key=lambda r: (order[r["cohort"]], cohort_rank[r["p146_status"]], r["symbol"]))
    out = {
        "admitted_records": 0,
        "artifact": "p147_capture_readiness",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "basis": "p146_primary_evidence_matrix_2026-12-01.json",
        "capture_requests": len(rows),
        "symbols": rows,
    }
    READINESS_OUT.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(f"wrote {READINESS_OUT.relative_to(ROOT)} ({len(rows)} symbols)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pv = sub.add_parser("validate")
    pv.add_argument("--manifest", required=True)
    pv.set_defaults(fn=cmd_validate)
    pi = sub.add_parser("import")
    pi.add_argument("--manifest", required=True)
    pi.add_argument("--apply", action="store_true")
    pi.set_defaults(fn=cmd_import)
    pr = sub.add_parser("readiness")
    pr.set_defaults(fn=cmd_readiness)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
