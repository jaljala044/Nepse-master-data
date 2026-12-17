#!/usr/bin/env python3
"""Fail-closed verification of Agent-3 turnover overlay completion manifests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_verified_overlay(path: Path) -> tuple[list[dict], dict]:
    """Verify the adjacent completion manifest and exact overlay bytes first."""
    overlay = Path(path)
    if not overlay.is_file():
        raise ValueError(f"overlay_missing:{overlay}")
    manifest_path = Path(str(overlay) + ".manifest.json")
    if not manifest_path.is_file():
        raise ValueError(f"overlay_completion_manifest_missing:{manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"overlay_completion_manifest_invalid:{exc}") from exc
    if not isinstance(manifest, dict):
        raise ValueError("overlay_completion_manifest_invalid_shape")
    if manifest.get("kind") != "a3_turnover_evidence_propagation_completion":
        raise ValueError("overlay_completion_manifest_kind_invalid")
    if manifest.get("complete") is not True:
        raise ValueError("overlay_completion_manifest_not_complete")
    if manifest.get("admitted_records") != 0:
        raise ValueError("overlay_manifest_admission_must_remain_zero")
    if manifest.get("production_eligible") is not False:
        raise ValueError("overlay_manifest_must_remain_nonproduction")
    declared_path = manifest.get("overlay_path")
    if not isinstance(declared_path, str) or not declared_path:
        raise ValueError("overlay_manifest_path_missing")
    if Path(declared_path).resolve() != overlay.resolve():
        raise ValueError("overlay_manifest_path_mismatch")
    expected = manifest.get("overlay_sha256")
    if (not isinstance(expected, str) or len(expected) != 64
            or any(ch not in "0123456789abcdef" for ch in expected)):
        raise ValueError("overlay_manifest_sha256_invalid")
    actual = sha256_file(overlay)
    if actual != expected:
        raise ValueError("overlay_manifest_sha256_mismatch")

    summary_path = manifest.get("summary_path")
    summary_sha = manifest.get("summary_sha256")
    if (summary_path is None) != (summary_sha is None):
        raise ValueError("overlay_manifest_summary_binding_incomplete")
    if summary_path is not None:
        if not isinstance(summary_path, str) or not summary_path:
            raise ValueError("overlay_manifest_summary_path_invalid")
        summary = Path(summary_path)
        if not summary.is_file():
            raise ValueError(f"overlay_manifest_summary_missing:{summary}")
        if (not isinstance(summary_sha, str) or len(summary_sha) != 64
                or any(ch not in "0123456789abcdef" for ch in summary_sha)):
            raise ValueError("overlay_manifest_summary_sha256_invalid")
        if sha256_file(summary) != summary_sha:
            raise ValueError("overlay_manifest_summary_sha256_mismatch")

    import csv
    with open(overlay, newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    binding = {
        "manifest_path": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "overlay_path": str(overlay),
        "overlay_sha256": actual,
        "complete": True,
        "admitted_records": 0,
        "production_eligible": False,
    }
    return rows, binding
