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
import importlib.util
import json
import os
import re
import shutil
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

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
    "effective_date", "document_kind", "notes", "authority_basis",
}
AUTHORITIES = {"official", "secondary", "synthetic"}
AUTHORITY_BASES = {
    "declared_label", "owner_attested",
    "authenticated_endpoint", "authenticated_document",
}
# Document-issuer prefixes trusted for official document_id references.
TRUSTED_DOC_ISSUERS = {"NEPSE", "SEBON", "CDSC"}
SECURITY_ID_MAX = 9_999_999_999
TOP_LEVEL_ALLOWED = {
    "manifest_version", "generated_at", "generated_by", "captures",
    "admitted_records", "notes",
}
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


def _valid_date(value) -> bool:
    if not isinstance(value, str) or not DATE_RE.match(value):
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _hash_file(path: Path, chunk_size: int = 1 << 20) -> tuple[str, int]:
    """Streaming SHA-256 + byte count; never loads the whole file."""
    h = hashlib.sha256()
    n = 0
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
            n += len(chunk)
    return h.hexdigest(), n


def _source_ref_kind(src: str) -> str | None:
    """'url' | 'doc_id' | None for a well-formed source reference."""
    if URL_RE.match(src):
        return "url"
    if DOC_ID_RE.match(src):
        return "doc_id"
    return None


_OFFICIAL_HOSTS_CACHE: frozenset | None = None


def _official_hosts() -> frozenset:
    """Trusted official URL hosts, sourced from the P150 public-capture
    adapter's OFFICIAL_HOSTS so intake and fetch share one allowlist.
    Fail-closed: if the adapter module cannot be loaded the allowlist is
    empty and every official URL claim is untrusted."""
    global _OFFICIAL_HOSTS_CACHE
    if _OFFICIAL_HOSTS_CACHE is None:
        try:
            spec = importlib.util.spec_from_file_location(
                "p150_public_source_capture",
                Path(__file__).with_name("p150_public_source_capture.py"))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _OFFICIAL_HOSTS_CACHE = frozenset(mod.OFFICIAL_HOSTS)
        except Exception:
            _OFFICIAL_HOSTS_CACHE = frozenset()
    return _OFFICIAL_HOSTS_CACHE


def _trusted_official_origin(src: str, kind: str) -> bool:
    """True when an official claim's source reference resolves to a
    trusted issuer origin (exact host allowlist for URLs shared with the
    P150 fetch adapter; issuer prefix for document ids)."""
    if kind == "url":
        host = (urlparse(src).hostname or "").lower()
        return host in _official_hosts()
    if kind == "doc_id":
        issuer = src.split("/", 1)[0].upper()
        return issuer in TRUSTED_DOC_ISSUERS
    return False


def _provenance_status(cap: dict, ref_kind: str | None) -> str:
    """Derived provenance label kept strictly separate from the declared
    source_authority. AUTHENTICATED_* requires an authenticated_* basis AND
    a trusted official origin; everything else is a declaration only."""
    auth = cap.get("source_authority")
    basis = cap.get("authority_basis", "declared_label")
    if auth == "synthetic":
        return "SYNTHETIC"
    if auth == "secondary":
        return "SECONDARY_DECLARED"
    if auth == "official":
        if basis in ("authenticated_endpoint", "authenticated_document") \
                and ref_kind and _trusted_official_origin(
                    str(cap.get("source_url_or_document_id", "")), ref_kind):
            return "AUTHENTICATED_" + basis.removeprefix(
                "authenticated_").upper()
        return "DECLARED_OFFICIAL_UNVERIFIED"
    return "UNKNOWN"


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
    if not resolved.is_file():
        return None, f"raw_path is not a regular file: {raw_path}"
    if not resolved.is_file():
        return None, f"raw_path is not a regular file: {raw_path}"
    if resolved.suffix.lower() not in ALLOWED_SUFFIXES:
        return None, f"unexpected file type: {resolved.suffix or '(none)'}"
    return resolved, None


def _safe_capture_id(cid) -> str | None:
    if not isinstance(cid, str) or not CAPTURE_ID_RE.match(cid):
        return None
    return cid


INDEX_REQUIRED = ("admitted_records", "artifact", "captures")
INDEX_ENTRY_REQUIRED = ("capture_id", "stored_path", "sha256", "byte_size")


def _resolve_stored_path(stored, captures_root: Path) -> Path | None:
    """Resolve an index stored_path; must land inside captures_root."""
    if not isinstance(stored, str) or not stored:
        return None
    p = Path(stored)
    candidates = [p] if p.is_absolute() else [ROOT / p, captures_root / p]
    for c in candidates:
        try:
            r = c.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        root_r = captures_root.resolve()
        if r == root_r or root_r in r.parents:
            return r
    return None


def scan_capture_archive(captures_root: Path) -> tuple[set[str], list[str]]:
    """Fail-closed scan of every import index under captures_root.

    Returns (capture_ids, errors). ANY unreadable/malformed/invalid index or
    artifact reference is an error — indexes are never silently skipped.
    """
    ids: set[str] = set()
    errors: list[str] = []
    if not captures_root.is_dir():
        return ids, errors
    indexes = sorted(captures_root.rglob("import_index*.json"))
    seen_paths: dict[str, str] = {}
    for idx in indexes:
        rel = _rel(idx)
        try:
            raw = idx.read_bytes()
        except OSError as e:
            errors.append(f"import index unreadable: {rel}: {e}")
            continue
        try:
            data = json.loads(raw)
        except Exception as e:
            errors.append(f"import index malformed JSON: {rel}: {e}")
            continue
        if not isinstance(data, dict):
            errors.append(f"import index not an object: {rel}")
            continue
        for f in INDEX_REQUIRED:
            if f not in data:
                errors.append(f"import index {rel}: missing field '{f}'")
        if data.get("admitted_records") != 0:
            errors.append(f"import index {rel}: admitted_records != 0")
        caps = data.get("captures")
        if not isinstance(caps, list):
            errors.append(f"import index {rel}: captures not a list")
            continue
        for j, cap in enumerate(caps):
            etag = f"import index {rel} captures[{j}]"
            if not isinstance(cap, dict):
                errors.append(f"{etag}: not an object")
                continue
            for f in INDEX_ENTRY_REQUIRED:
                if f not in cap:
                    errors.append(f"{etag}: missing field '{f}'")
            cid = cap.get("capture_id")
            if not isinstance(cid, str) or not CAPTURE_ID_RE.match(cid):
                errors.append(f"{etag}: invalid capture_id")
            elif cid in ids:
                errors.append(f"{etag}: duplicate capture_id '{cid}' across archive")
            else:
                ids.add(cid)
            sp = cap.get("stored_path")
            sha = cap.get("sha256")
            bs = cap.get("byte_size")
            if not isinstance(sha, str) or not HEX64.match(sha):
                errors.append(f"{etag}: invalid sha256")
            if not isinstance(bs, int) or isinstance(bs, bool) or bs < 1:
                errors.append(f"{etag}: invalid byte_size")
            resolved = _resolve_stored_path(sp, captures_root)
            if resolved is None:
                errors.append(f"{etag}: stored_path escapes archive or missing: {sp}")
                continue
            sp_key = str(resolved)
            if sp_key in seen_paths and seen_paths[sp_key] != rel:
                errors.append(f"{etag}: artifact referenced by multiple indexes: {sp}")
            seen_paths[sp_key] = rel
            try:
                blob = resolved.read_bytes()
            except OSError as e:
                errors.append(f"{etag}: artifact unreadable: {sp}: {e}")
                continue
            if len(blob) != bs:
                errors.append(f"{etag}: artifact size {len(blob)} != index {bs}")
            if hashlib.sha256(blob).hexdigest() != sha:
                errors.append(f"{etag}: artifact sha256 mismatch: {sp}")
    return ids, errors


def validate_manifest(manifest: dict, base_dir: Path,
                      captures_root: Path | None = None,
                      check_prior_ids: bool = True) -> list[str]:
    """Return list of validation errors; empty means valid."""
    errors: list[str] = []
    if not isinstance(manifest, dict):
        return ["manifest is not a JSON object"]
    unknown_top = set(manifest) - TOP_LEVEL_ALLOWED
    if unknown_top:
        errors.append(f"manifest: unknown top-level fields {sorted(unknown_top)}")
    now = datetime.now(timezone.utc)
    if manifest.get("manifest_version") != "p147.v1":
        errors.append("manifest_version must be 'p147.v1'")
    gen = _parse_ts(manifest.get("generated_at"))
    if gen is None:
        errors.append("generated_at missing or not timezone-aware ISO-8601")
    elif gen > datetime.now(timezone.utc):
        errors.append("generated_at is in the future")
    elif gen > now:
        errors.append("generated_at is in the future")
    if not isinstance(manifest.get("generated_by"), str) or \
            not manifest.get("generated_by").strip():
        errors.append("generated_by missing")
    if manifest.get("admitted_records") not in (0, None):
        errors.append("manifest admitted_records must be 0 or absent")
    captures = manifest.get("captures")
    if not isinstance(captures, list) or not captures:
        errors.append("captures must be a non-empty list")
        return errors

    root = captures_root if captures_root is not None else CAPTURES_ROOT
    prior_ids: set[str] = set()
    if check_prior_ids:
        prior_ids, archive_errors = scan_capture_archive(root)
        errors.extend(archive_errors)
        if archive_errors:
            return errors  # fail closed: never import against a damaged archive
    seen_ids: set[str] = set(prior_ids)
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
        basis = cap.get("authority_basis", "declared_label")
        if basis not in AUTHORITY_BASES:
            errors.append(f"{tag}: authority_basis must be one of {sorted(AUTHORITY_BASES)}")
        elif basis.startswith("authenticated") \
                and cap.get("source_authority") != "official":
            errors.append(f"{tag}: authenticated provenance requires source_authority 'official'")
        for req in ("source_url_or_document_id", "capture_environment",
                    "content_type", "parser_version"):
            v = cap.get(req)
            if not isinstance(v, str) or not v.strip():
                errors.append(f"{tag}: {req} missing or empty")
        src = cap.get("source_url_or_document_id")
        ref_kind = None
        if isinstance(src, str) and src.strip():
            ref_kind = _source_ref_kind(src.strip())
            if ref_kind is None:
                errors.append(f"{tag}: source_url_or_document_id malformed")
            elif cap.get("source_authority") == "official" \
                    and not _trusted_official_origin(src.strip(), ref_kind):
                errors.append(
                    f"{tag}: official claim uses untrusted source origin "
                    f"(host/issuer not in allowlist)")
        ret = _parse_ts(cap.get("retrieved_at"))
        if ret is None:
            errors.append(f"{tag}: retrieved_at missing or not timezone-aware ISO-8601")
        elif ret > now:
            errors.append(f"{tag}: retrieved_at is in the future")
        ed0 = cap.get("effective_date")
        if ed0 is not None and ed0 != "" and ret is not None \
                and _valid_date(ed0) \
                and date.fromisoformat(ed0) > ret.date():
            errors.append(
                f"{tag}: effective_date {ed0} is after retrieved_at date "
                f"{ret.date()} (point-in-time inconsistency)")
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
        elif resolved is not None:
            try:
                fsha, fsize = _hash_file(resolved)
            except OSError as e:
                errors.append(f"{tag}: unreadable raw_path: {e}")
            else:
                if isinstance(bs, int) and fsize != bs:
                    errors.append(f"{tag}: byte_size mismatch ({fsize} != {bs})")
                if isinstance(sha, str) and HEX64.match(sha) and fsha != sha:
                    errors.append(f"{tag}: sha256 mismatch for {raw}")
        ed = cap.get("effective_date")
        if ed is not None and not _valid_date(ed):
            errors.append(f"{tag}: effective_date must be a real YYYY-MM-DD date")
        pp = cap.get("parsed_path")
        if pp is not None:
            _, perr = _resolve_raw(pp, base_dir)
            if perr:
                errors.append(f"{tag}: parsed_path {perr}")
        sym = cap.get("symbol")
        if sym is not None and not SYMBOL_RE.match(str(sym)):
            errors.append(f"{tag}: symbol malformed")
        isin = cap.get("isin")
        if isin:
            if not ISIN_RE.match(str(isin)):
                errors.append(f"{tag}: isin malformed")
        sid = cap.get("security_id")
        if sid is not None:
            if isinstance(sid, bool):
                errors.append(f"{tag}: security_id malformed")
            elif isinstance(sid, int):
                if sid < 1 or sid > 9999999999:
                    errors.append(f"{tag}: security_id must be a positive integer <= 9999999999")
            elif isinstance(sid, str):
                if not sid.isdigit() or len(sid) > 10 or int(sid) < 1 or \
                        sid != str(int(sid)):
                    errors.append(f"{tag}: security_id must be a canonical positive integer")
            else:
                errors.append(f"{tag}: security_id malformed")
        pp = cap.get("parsed_path")
        if pp is not None and pp != "":
            if isinstance(pp, str) and (pp.startswith("/") or ".." in Path(pp).parts):
                errors.append(f"{tag}: parsed_path traversal/absolute rejected")
            else:
                try:
                    rp = (base_dir / pp).resolve()
                    if base_dir.resolve() not in rp.parents and rp != base_dir.resolve():
                        errors.append(f"{tag}: parsed_path escapes manifest directory")
                except (OSError, RuntimeError):
                    errors.append(f"{tag}: parsed_path unresolvable")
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
    """Copy src to tmp, then stream-verify byte count + SHA-256 of the
    staged copy. Never buffers the artifact in memory."""
    try:
        shutil.copyfile(src, tmp)
    except OSError as e:
        return f"copy failed: {e}"
    try:
        fsha, fsize = _hash_file(tmp)
    except OSError as e:
        return f"post-copy read failed: {e}"
    if fsize != cap["byte_size"]:
        return f"copied size {fsize} != declared {cap['byte_size']}"
    if fsha != cap["sha256"]:
        return "copied sha256 mismatch (post-copy verification failed)"
    return None


def _publish_no_clobber(tmp: Path, dest: Path) -> str | None:
    """Atomically publish tmp as dest via hardlink; never overwrites.

    os.link fails FileExistsError on collision and OSError on filesystems
    without hardlink support — both reject the import. No rename fallback:
    rename can overwrite an existing destination.
    """
    try:
        os.link(tmp, dest)
        tmp.unlink()
        return None
    except FileExistsError:
        return f"destination exists, refusing overwrite: {_rel(dest)}"
    except OSError as e:
        return f"publication primitive unsupported or failed: {e}"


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
    manifest_bytes = mpath.read_bytes()
    manifest = json.loads(manifest_bytes)
    manifest_sha256 = hashlib.sha256(manifest_bytes).hexdigest()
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
            # Preserve the exact manifest bytes inside the batch for provenance.
            manifest_stored = batch_dir / f"manifest-{batch_id}.json"
            manifest_stored.write_bytes(manifest_bytes)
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
                _src = str(cap.get("source_url_or_document_id", "")).strip()
                records.append({
                    **cap,
                    "authority_basis": cap.get("authority_basis",
                                               "declared_label"),
                    "provenance_status": _provenance_status(
                        cap, _source_ref_kind(_src) if _src else None),
                    "stored_path": _rel(dest),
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
                "manifest_source_path": _rel(mpath),
                "manifest_sha256": manifest_sha256,
                "manifest_byte_size": len(manifest_bytes),
                "manifest_stored_path": _rel(manifest_stored),
                "captures": records,
            }, indent=1) + "\n"
            idx_tmp.write_text(payload)
            idx_dest = batch_dir / idx_name
            if idx_dest.exists():
                raise RuntimeError("index destination exists")
            os.link(idx_tmp, idx_dest)
            idx_tmp.unlink()
        except Exception as e:
            # P149: never destroy imported bytes. Preserve the incomplete
            # batch as failed-<id> with a diagnostic; the archive audit flags
            # it until an operator resolves it explicitly.
            diag = {
                "admitted_records": 0,
                "artifact": "p149_failed_batch_diagnostic",
                "batch_id": batch_id,
                "failed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "error": str(e),
                "manifest": _rel(mpath),
                "published_count": len(published),
                "note": "incomplete batch preserved for operator review; "
                        "no index was written; do not delete without audit",
            }
            failed_dir = batch_dir.parent / f"failed-{batch_id}"
            try:
                batch_dir.rename(failed_dir)
                (failed_dir / "failure_diagnostic.json").write_text(
                    json.dumps(diag, indent=1) + "\n")
                print(f"ERROR: import failed; batch preserved at {_rel(failed_dir)}: {e}")
            except OSError:
                try:
                    (batch_dir / "failure_diagnostic.json").write_text(
                        json.dumps(diag, indent=1) + "\n")
                except OSError:
                    pass
                print(f"ERROR: import failed; batch left at {_rel(batch_dir)} "
                      f"with diagnostic: {e}")
            return 1
        print(f"IMPORTED {len(records)} capture(s) -> {_rel(batch_dir)} "
              f"(batch {batch_id}); admitted_records=0")
        return 0
    finally:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        lock.close()


def _iter_import_records(captures_root: Path):
    records: list[dict] = []
    errors: list[str] = []
    if not captures_root.is_dir():
        return records, errors
    for idx in sorted(captures_root.rglob("import_index*.json")):
        try:
            data = json.loads(idx.read_text())
        except Exception as e:
            errors.append(f"index malformed JSON: {_rel(idx)}: {e}")
            continue
        if not isinstance(data, dict):
            errors.append(f"index not an object: {_rel(idx)}")
            continue
        caps = data.get("captures")
        if not isinstance(caps, list):
            errors.append(f"index captures not a list: {_rel(idx)}")
            continue
        for cap in caps:
            if isinstance(cap, dict):
                records.append(cap)
    return records, errors


def _norm_sid(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return str(value) if 1 <= value <= 9999999999 else None
    if isinstance(value, str) and value.isdigit() and len(value) <= 10:
        n = int(value)
        return str(n) if n >= 1 else None
    return None


def cmd_readiness(args) -> int:
    matrix = json.loads(MATRIX_JSON.read_text())
    import_records, import_errors = _iter_import_records(CAPTURES_ROOT)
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
        sid = _norm_sid(sym.get("security_id"))
        isin = sym.get("isin")
        matched = []
        for rec in import_records:
            if rec.get("symbol") == sym["symbol"] or \
                    (isin and rec.get("isin") == isin) or \
                    (sid and _norm_sid(rec.get("security_id")) == sid):
                matched.append({
                    "capture_id": rec.get("capture_id"),
                    "source_authority": rec.get("source_authority"),
                    "document_kind": rec.get("document_kind"),
                    "effective_date": rec.get("effective_date"),
                    "symbol": rec.get("symbol"), "isin": rec.get("isin"),
                    "security_id": rec.get("security_id"),
                    "retrieved_at": rec.get("retrieved_at"),
                    "source_ref": rec.get("source_url_or_document_id"),
                    "stored_path": rec.get("stored_path"),
                    "sha256": rec.get("sha256"),
                })
        if any(r.get("source_authority") == "official" for r in matched):
            capture_readiness = "OFFICIAL_CAPTURE_PRESENT_REVIEW"
        elif matched:
            capture_readiness = "SECONDARY_OR_SYNTHETIC_CAPTURE_ONLY_REVIEW"
        else:
            capture_readiness = "NO_MATCHING_IMPORT"
        rows.append({
            "symbol": sym["symbol"], "cohort": sym["cohort"],
            "p146_status": sym["status"], "tier": sym["tier"],
            "identity_boundary_case": sym["identity_boundary_case"],
            "missing_primary_artifacts": missing,
            "matched_imported_captures": matched,
            "capture_readiness": capture_readiness,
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
        "import_scan": {
            "captures_root": _rel(CAPTURES_ROOT),
            "imported_capture_records": len(import_records),
            "archive_errors": import_errors,
            "symbols_with_official_capture": sum(
                1 for r in rows
                if r["capture_readiness"] == "OFFICIAL_CAPTURE_PRESENT_REVIEW"),
            "symbols_with_any_capture": sum(
                1 for r in rows if r["matched_imported_captures"]),
        },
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
