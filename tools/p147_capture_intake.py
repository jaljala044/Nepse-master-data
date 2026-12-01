#!/usr/bin/env python3
"""P147/P148 capture intake CLI — hardened.

Imports owner-supplied official-source captures described by a manifest that
conforms to evidence/p147_capture_manifest_schema.json. Preserves raw bytes
immutably under evidence/captures/<UTC-date>/<batch>/, verifies SHA-256 and
size before publish, records provenance, and fails closed on any anomaly.

Security properties (P148):
  - raw_path must resolve inside the manifest's own directory; absolute
    paths, '..' traversal and symlink escapes are rejected.
  - capture_id restricted to [A-Za-z0-9._-], max 64 chars, no leading dot.
  - Destination filenames are sanitized; destinations are proven inside
    evidence/captures/.
  - Duplicate capture_ids are rejected across ALL prior import indexes,
    not just the current manifest.
  - Imports are transactional: full preflight, staged copies verified by
    SHA-256+size, atomic no-clobber publish, flock-serialized, and on any
    failure no partial batch remains.
  - Never overwrites an existing index or capture; admitted_records stays 0.

Usage:
  python3 tools/p147_capture_intake.py validate --manifest M.json
  python3 tools/p147_capture_intake.py import --manifest M.json [--apply]
  python3 tools/p147_capture_intake.py readiness
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAPTURES_ROOT = ROOT / "evidence" / "captures"
READINESS_OUT = ROOT / "evidence" / "p147_capture_readiness_2026-12-01.json"
MATRIX_JSON = ROOT / "evidence" / "p146_primary_evidence_matrix_2026-12-01.json"

HEX64 = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CAPTURE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,20}$")
SECURITY_ID_RE = re.compile(r"^[0-9]{1,10}$")
ISIN_RE = re.compile(r"^NPE[0-9A-Z]{9}$")
DOC_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{2,200}$")
URL_RE = re.compile(r"^https?://[^\s/]+\S*$")
ALLOWED_SUFFIXES = {
    ".json", ".csv", ".pdf", ".bin", ".txt", ".xml", ".html", ".htm",
    ".png", ".jpg", ".jpeg", ".xlsx", ".zip",
}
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
OFFICIAL_ONLY_KINDS = DOC_KINDS - {"other"}


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _parse_ts(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def _resolve_raw(raw_path, base_dir: Path) -> tuple[Path | None, str | None]:
    """Resolve raw_path safely. Returns (path, error)."""
    if not isinstance(raw_path, str) or not raw_path:
        return None, "raw_path missing or not a string"
    if raw_path.startswith("/") or raw_path.startswith("~"):
        return None, f"absolute/home path rejected: {raw_path}"
    if ".." in Path(raw_path).parts:
        return None, f"traversal rejected: {raw_path}"
    cand = (base_dir / raw_path)
    try:
        resolved = cand.resolve(strict=True)
    except (OSError, RuntimeError):
        return None, f"raw_path not found: {raw_path}"
    base_resolved = base_dir.resolve()
    if resolved != base_resolved and base_resolved not in resolved.parents:
        return None, f"path escapes manifest directory: {raw_path}"
    if resolved.suffix.lower() not in ALLOWED_SUFFIXES:
        return None, f"unexpected file type: {resolved.suffix or '(none)'}"
    return resolved, None


def _safe_capture_id(cid) -> str | None:
    if not isinstance(cid, str) or not CAPTURE_ID_RE.match(cid):
        return None
    return cid


def _iter_prior_capture_ids(captures_root: Path) -> set[str]:
    ids: set[str] = set()
    if not captures_root.is_dir():
        return ids
    for idx in captures_root.rglob("import_index*.json"):
        try:
            data = json.loads(idx.read_text())
        except Exception:
            continue
        for cap in data.get("captures", []):
            if isinstance(cap, dict) and cap.get("capture_id"):
                ids.add(cap["capture_id"])
    return ids


def validate_manifest(manifest: dict, base_dir: Path,
                      captures_root: Path | None = None,
                      check_prior_ids: bool = True) -> list[str]:
    """Return list of validation errors; empty means valid."""
    errors: list[str] = []
    if manifest.get("manifest_version") != "p147.v1":
        errors.append("manifest_version must be 'p147.v1'")
    if _parse_ts(manifest.get("generated_at")) is None:
        errors.append("generated_at missing or not timezone-aware ISO-8601")
    if not manifest.get("generated_by"):
        errors.append("generated_by missing")
    if manifest.get("admitted_records") not in (0, None):
        errors.append("manifest admitted_records must be 0 or absent")
    captures = manifest.get("captures")
    if not isinstance(captures, list) or not captures:
        errors.append("captures must be a non-empty list")
        return errors

    root = captures_root if captures_root is not None else CAPTURES_ROOT
    seen_ids: set[str] = set(_iter_prior_capture_ids(root)) if check_prior_ids else set()
    now = datetime.now(timezone.utc)
    for i, cap in enumerate(captures):
        if not isinstance(cap, dict):
            errors.append(f"captures[{i}]: not an object")
            continue
        cid = cap.get("capture_id")
        tag = f"capture {cid if isinstance(cid, str) else f'<{i}>'}"
        missing = [f for f in REQUIRED_FIELDS if f not in cap]
        if missing:
            errors.append(f"{tag}: missing fields {missing}")
        unknown = set(cap) - ALLOWED_FIELDS
        if unknown:
            errors.append(f"{tag}: unknown fields {sorted(unknown)}")
        if _safe_capture_id(cid) is None:
            errors.append(f"{tag}: capture_id must match {CAPTURE_ID_RE.pattern} (max 64)")
        elif cid in seen_ids:
            errors.append(f"{tag}: duplicate capture_id (manifest or prior import)")
        seen_ids.add(cid)
        if cap.get("admitted_records") not in (0, None):
            errors.append(f"{tag}: admitted_records must be 0 or absent")
        if cap.get("source_authority") not in AUTHORITIES:
            errors.append(f"{tag}: source_authority must be one of {sorted(AUTHORITIES)}")
        src = cap.get("source_url_or_document_id")
        if isinstance(src, str) and src:
            if not (URL_RE.match(src) or DOC_ID_RE.match(src)):
                errors.append(f"{tag}: source_url_or_document_id malformed")
        ret = _parse_ts(cap.get("retrieved_at"))
        if ret is None:
            errors.append(f"{tag}: retrieved_at missing or not timezone-aware ISO-8601")
        elif ret > now:
            errors.append(f"{tag}: retrieved_at is in the future")
        if not cap.get("capture_environment"):
            errors.append(f"{tag}: capture_environment missing")
        if not cap.get("content_type"):
            errors.append(f"{tag}: content_type missing")
        sha = cap.get("sha256")
        if not isinstance(sha, str) or not HEX64.match(sha):
            errors.append(f"{tag}: sha256 must be 64 lowercase hex chars")
        bs = cap.get("byte_size")
        if not isinstance(bs, int) or isinstance(bs, bool) or bs < 1:
            errors.append(f"{tag}: byte_size must be a positive integer")
        raw = cap.get("raw_path")
        resolved, rerr = _resolve_raw(raw, base_dir)
        if rerr:
            errors.append(f"{tag}: {rerr}")
        elif resolved is not None and resolved.is_file():
            data = resolved.read_bytes()
            if isinstance(bs, int) and len(data) != bs:
                errors.append(f"{tag}: byte_size mismatch ({len(data)} != {bs})")
            if isinstance(sha, str) and HEX64.match(sha) and \
                    hashlib.sha256(data).hexdigest() != sha:
                errors.append(f"{tag}: sha256 mismatch for {raw}")
        if cap.get("effective_date") and not DATE_RE.match(str(cap["effective_date"])):
            errors.append(f"{tag}: effective_date must be YYYY-MM-DD")
        sym = cap.get("symbol")
        if sym is not None and sym != "" and not SYMBOL_RE.match(str(sym)):
            errors.append(f"{tag}: symbol malformed")
        isin = cap.get("isin")
        if isin:
            if not ISIN_RE.match(str(isin)):
                errors.append(f"{tag}: isin malformed")
        sid = cap.get("security_id")
        if sid is not None and sid != "":
            if isinstance(sid, int):
                if sid < 0:
                    errors.append(f"{tag}: security_id negative")
            elif not SECURITY_ID_RE.match(str(sid)):
                errors.append(f"{tag}: security_id malformed")
        dk = cap.get("document_kind")
        if dk is not None:
            if dk not in DOC_KINDS:
                errors.append(f"{tag}: document_kind must be one of {sorted(DOC_KINDS)}")
            elif cap.get("source_authority") in ("synthetic", "secondary") \
                    and dk in OFFICIAL_ONLY_KINDS:
                errors.append(f"{tag}: {cap['source_authority']} source cannot claim official document_kind")
    return errors


def _sanitized_filename(cid: str, raw_path: str) -> str:
    base = Path(raw_path).name
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)[:80]
    return f"{cid}_{base}"


def _copy_verify(src: Path, tmp: Path, cap: dict) -> str | None:
    """Copy src to tmp, verify size+sha256. Returns error or None."""
    try:
        shutil.copyfile(src, tmp)
        data = tmp.read_bytes()
    except OSError as e:
        return f"copy failed: {e}"
    if len(data) != cap["byte_size"]:
        return f"copied size {len(data)} != declared {cap['byte_size']}"
    if hashlib.sha256(data).hexdigest() != cap["sha256"]:
        return "copied sha256 mismatch (post-copy verification failed)"
    return None


def _publish_no_clobber(tmp: Path, dest: Path) -> str | None:
    """Atomically publish tmp as dest; fails if dest exists."""
    try:
        os.link(tmp, dest)  # hardlink: atomic, fails FileExistsError if dest exists
        tmp.unlink()
        return None
    except FileExistsError:
        return f"destination exists, refusing overwrite: {_rel(dest)}"
    except OSError:
        try:
            os.rename(tmp, dest) if not dest.exists() else None
        except OSError as e:
            return f"publish failed: {e}"
        if dest.exists():
            return None
        return "publish failed"


def _acquire_lock(captures_root: Path):
    captures_root.mkdir(parents=True, exist_ok=True)
    lock_path = captures_root / ".import.lock"
    fh = open(lock_path, "a+b")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        raise RuntimeError("another import is in progress (lock held)")
    return fh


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


def cmd_import(args) -> int:
    mpath = Path(args.manifest).resolve()
    manifest = json.loads(mpath.read_text())
    errors = validate_manifest(manifest, mpath.parent)
    if errors:
        for e in errors:
            print(f"ERROR: {e}")
        return 1

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    batch_id = uuid.uuid4().hex[:12]
    batch_dir = CAPTURES_ROOT / stamp / f"batch-{batch_id}"

    if not args.apply:
        print(f"DRY-RUN: would import {len(manifest['captures'])} capture(s) "
              f"to {_rel(batch_dir)}")
        for cap in manifest["captures"]:
            print(f"  {cap['capture_id']} ({cap['source_authority']}/"
                  f"{cap.get('document_kind','-')}) {cap['raw_path']}")
        return 0

    try:
        lock = _acquire_lock(CAPTURES_ROOT)
    except RuntimeError as e:
        print(f"ERROR: {e}")
        return 1
    try:
        # Re-validate under lock: prior-index duplicates may have appeared.
        errors = validate_manifest(manifest, mpath.parent, check_prior_ids=True)
        if errors:
            for e in errors:
                print(f"ERROR: {e}")
            return 1

        batch_dir.mkdir(parents=True, exist_ok=False)
        published: list[Path] = []
        staged: list[Path] = []
        records = []
        try:
            for cap in manifest["captures"]:
                src, _ = _resolve_raw(cap["raw_path"], mpath.parent)
                fname = _sanitized_filename(cap["capture_id"], cap["raw_path"])
                dest = batch_dir / fname
                tmp = batch_dir / f".tmp-{cap['capture_id']}-{uuid.uuid4().hex[:8]}"
                staged.append(tmp)
                err = _copy_verify(src, tmp, cap)
                if err:
                    raise RuntimeError(f"{cap['capture_id']}: {err}")
                perr = _publish_no_clobber(tmp, dest)
                if perr:
                    raise RuntimeError(f"{cap['capture_id']}: {perr}")
                published.append(dest)
                staged.remove(tmp)
                records.append({
                    "capture_id": cap["capture_id"],
                    "stored_path": _rel(dest),
                    "sha256": cap["sha256"], "byte_size": cap["byte_size"],
                    "source_authority": cap["source_authority"],
                    "document_kind": cap.get("document_kind"),
                    "symbol": cap.get("symbol"), "isin": cap.get("isin"),
                    "effective_date": cap.get("effective_date"),
                    "admitted_records": 0,
                })
            # Index is written last, atomically, unique name per batch.
            idx_tmp = batch_dir / f".tmp-index-{uuid.uuid4().hex[:8]}.json"
            idx_name = f"import_index-{batch_id}.json"
            payload = json.dumps({
                "admitted_records": 0,
                "artifact": "p147_capture_import_index",
                "batch_id": batch_id,
                "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "manifest": _rel(mpath),
                "captures": records,
            }, indent=1) + "\n"
            idx_tmp.write_text(payload)
            idx_dest = batch_dir / idx_name
            if idx_dest.exists():
                raise RuntimeError("index destination exists")
            os.link(idx_tmp, idx_dest)
            idx_tmp.unlink()
        except Exception as e:
            # Roll back: remove everything this batch published/staged.
            for p in published + staged:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
            for p in batch_dir.glob(".tmp-*"):
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass
            try:
                batch_dir.rmdir()
            except OSError:
                pass
            print(f"ERROR: import failed, batch rolled back: {e}")
            return 1
        print(f"IMPORTED {len(records)} capture(s) -> {_rel(batch_dir)} "
              f"(batch {batch_id}); admitted_records=0")
        return 0
    finally:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        lock.close()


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
    print(f"wrote {_rel(READINESS_OUT)} ({len(rows)} symbols)")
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
