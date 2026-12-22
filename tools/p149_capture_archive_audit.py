#!/usr/bin/env python3
"""P149 read-only capture-archive audit.

Scans evidence/captures/ and emits a deterministic JSON report comparing
batch directories, artifacts and import indexes. Detects: malformed/unreadable
indexes, missing index fields, duplicate capture_ids, duplicate artifact
references, missing artifacts, hash/size mismatches, orphaned batch dirs,
unindexed artifact files, and .tmp-* residue. NEVER writes, deletes or
repairs anything — recovery requires explicit operator action.

Usage:
  python3 tools/p149_capture_archive_audit.py [--root PATH] [--out FILE]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CAPTURES = ROOT / "evidence" / "captures"

HEX64_LEN = 64


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def audit(captures_root: Path) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    infos: list[str] = []

    if not captures_root.is_dir():
        return {
            "admitted_records": 0,
            "artifact": "p149_archive_audit",
            "root": str(captures_root),
            "status": "EMPTY_ROOT",
            "errors": [f"captures root missing: {captures_root}"],
            "warnings": [], "infos": [],
            "indexes": [], "batches": [], "failed_batches": [],
            "orphaned_artifacts": [], "generated_at": None,
        }

    root_r = captures_root.resolve()

    # ---- indexes ----
    index_files = sorted(captures_root.rglob("import_index*.json"))
    indexes = []
    seen_ids: dict[str, str] = {}
    seen_stored: dict[str, str] = {}
    referenced: set[Path] = set()
    for idx in index_files:
        try:
            rel = str(idx.resolve().relative_to(root_r))
        except (OSError, ValueError):
            rel = str(idx)
        entry = {"path": rel, "valid": False, "captures": 0}
        try:
            raw = idx.read_bytes()
        except OSError as e:
            errors.append(f"index unreadable: {rel}: {e}")
            indexes.append(entry)
            continue
        try:
            data = json.loads(raw)
        except Exception as e:
            errors.append(f"index malformed JSON: {rel}: {e}")
            indexes.append(entry)
            continue
        if not isinstance(data, dict):
            errors.append(f"index not an object: {rel}")
            indexes.append(entry)
            continue
        missing = [f for f in ("admitted_records", "artifact", "captures")
                   if f not in data]
        for f in missing:
            errors.append(f"index {rel}: missing field '{f}'")
        if data.get("admitted_records") != 0:
            errors.append(f"index {rel}: admitted_records != 0")
        caps = data.get("captures")
        if not isinstance(caps, list):
            errors.append(f"index {rel}: captures not a list")
            indexes.append(entry)
            continue
        entry["captures"] = len(caps)
        entry["batch_id"] = data.get("batch_id")
        ok = not missing and data.get("admitted_records") == 0
        for j, cap in enumerate(caps):
            etag = f"index {rel} captures[{j}]"
            if not isinstance(cap, dict):
                errors.append(f"{etag}: not an object")
                ok = False
                continue
            for f in ("capture_id", "stored_path", "sha256", "byte_size"):
                if f not in cap:
                    errors.append(f"{etag}: missing field '{f}'")
                    ok = False
            cid = cap.get("capture_id")
            if isinstance(cid, str):
                if cid in seen_ids:
                    errors.append(f"{etag}: duplicate capture_id '{cid}' "
                                  f"(also in {seen_ids[cid]})")
                    ok = False
                else:
                    seen_ids[cid] = rel
            sp = cap.get("stored_path")
            resolved = _resolve_inside(sp, captures_root)
            if resolved is None:
                errors.append(f"{etag}: stored_path escapes archive or missing: {sp}")
                ok = False
                continue
            referenced.add(resolved)
            key = str(resolved)
            if key in seen_stored and seen_stored[key] != rel:
                errors.append(f"{etag}: artifact referenced by multiple indexes: {sp}")
                ok = False
            seen_stored[key] = rel
            try:
                blob = resolved.read_bytes()
            except OSError as e:
                errors.append(f"{etag}: artifact unreadable: {sp}: {e}")
                ok = False
                continue
            bs = cap.get("byte_size")
            sha = cap.get("sha256")
            if not isinstance(bs, int) or len(blob) != bs:
                errors.append(f"{etag}: artifact size mismatch: {sp}")
                ok = False
            if not isinstance(sha, str) or len(sha) != HEX64_LEN or \
                    _sha256(resolved) != sha:
                errors.append(f"{etag}: artifact sha256 mismatch: {sp}")
                ok = False
        entry["valid"] = ok
        indexes.append(entry)

    # ---- batch directories ----
    batches = []
    failed_batches = []
    for d in sorted(captures_root.rglob("*")):
        if not d.is_dir():
            continue
        name = d.name
        if name.startswith("failed-"):
            failed_batches.append({"path": _rel_to(d, root_r),
                                   "has_diagnostic": (d / "failure_diagnostic.json").is_file()})
            if not (d / "failure_diagnostic.json").is_file():
                warnings.append(f"failed batch missing diagnostic: {_rel_to(d, root_r)}")
        elif name.startswith("batch-"):
            idxs = list(d.glob("import_index*.json"))
            files = [f for f in d.iterdir() if f.is_file() and not f.name.startswith(".")
                     and not f.name.startswith("import_index")
                     and not f.name.startswith("manifest-")]
            entry = {"path": _rel_to(d, root_r), "index_count": len(idxs),
                     "artifact_count": len(files)}
            if not idxs:
                errors.append(f"orphaned batch (no import index): {_rel_to(d, root_r)}")
            for f in files:
                if f.resolve() not in referenced:
                    errors.append(f"unindexed artifact in batch: {_rel_to(f, root_r)}")
            for f in d.glob(".tmp-*"):
                errors.append(f"temp residue in batch: {_rel_to(f, root_r)}")
            batches.append(entry)

    # ---- stray tmp residue / unindexed flat artifacts ----
    for f in sorted(captures_root.rglob(".tmp-*")):
        if f.is_file():
            errors.append(f"temp residue: {_rel_to(f, root_r)}")

    orphaned = []
    for f in sorted(captures_root.rglob("*")):
        if not f.is_file() or f.name.startswith(".") or \
                f.name.startswith("import_index") or \
                f.name.startswith("manifest-"):
            continue
        try:
            rel_parts = f.resolve().relative_to(root_r).parts
        except (OSError, ValueError):
            continue
        if "failed-" in rel_parts:
            continue  # preserved failure evidence, audited via failed_batches
        if f.resolve() in referenced:
            continue
        # batch-dir artifacts were already reported as errors above;
        # anything else unreferenced is an orphan warning
        if not any(p.startswith("batch-") for p in rel_parts[:-1]):
            orphaned.append(_rel_to(f, root_r))
    if orphaned:
        warnings.append(f"{len(orphaned)} artifact file(s) not referenced by any index")

    status = "CLEAN" if not errors else "ERRORS"
    return {
        "admitted_records": 0,
        "artifact": "p149_archive_audit",
        "root": str(captures_root),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": status,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": sorted(errors),
        "warnings": sorted(warnings),
        "infos": sorted(infos),
        "indexes": indexes,
        "batches": batches,
        "failed_batches": failed_batches,
        "orphaned_artifacts": sorted(orphaned),
    }


def _inside(p: Path, root: Path) -> bool:
    try:
        r = p.resolve()
        rr = root.resolve()
        return r == rr or rr in r.parents
    except OSError:
        return False


def _resolve_inside(stored, captures_root: Path) -> Path | None:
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


def _rel_to(p: Path, root: Path) -> str:
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(DEFAULT_CAPTURES))
    ap.add_argument("--out", default=None, help="write JSON report to file instead of stdout")
    args = ap.parse_args()
    report = audit(Path(args.root))
    text = json.dumps(report, indent=1, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    else:
        sys.stdout.write(text)
    return 0 if report["status"] == "CLEAN" else 1


if __name__ == "__main__":
    sys.exit(main())
