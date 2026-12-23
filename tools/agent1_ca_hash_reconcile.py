"""Verify BOTH immutable original and successor CA evidence snapshots.

Usage:
  python3 tools/agent1_ca_hash_reconcile.py \\
    --original-root /tmp/original-checkout --successor-root /tmp/successor-checkout

Never substitutes current files for originals or silently accepts mismatches.
Strictly read-only. Expected SHA values were independently recalculated from
GitHub committed UTF-8 bytes at the pinned commits below.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ORIGINAL_COMMIT = "b4f47a1b5"
SUCCESSOR_COMMIT = "282051e9b80cbfd921d9811ed455e81edd3f95d2"

EXPECTED = {
    "evidence/agent10_ca_clearance_2026-12-03.json": {
        "original": (1244302, "a872fc0d8dc587a1974de16b61ff51be26f34fda18007165c9ab617103d5f660"),
        "successor": (1775219, "83e7db07df8c6a03566e1fae6f4b6d5a93deae9f9e7afb2805cb656c5dc89250"),
    },
    "evidence/agent10_ca_clearance_2026-12-03.csv": {
        "original": (80929, "1d886e188df56ab1437fd9375e79e39b7ae8a41952c5632b64f0935a431dfb6e"),
        "successor": (85643, "5d87088a71259d8133dad2d40bdcf48c77ed1a255c8856ad4aa6cb1c74a52f24"),
    },
    "evidence/agent10_ca_workspace/p_agent4_case_verification_notes_2026-12-03.json": {
        "original": (4170, "dbc30ddb114993559b7ad2dac32a530fcd3522929c541c06d8237565cb59f9fc"),
        "successor": (4822, "34348bbfd2ee5caf8408f40fb653de254cf57ff3037aa81b600c119c1b5d3cd1"),
    },
    "evidence/agent10_ca_workspace/p_agent4_ocr_app_ca_index_2026-12-03.json": {
        "original": (301678, "0f86a65ba93d4ff43c53ffe063b932005ccf8fbcdcb86b1a30ed6dadc484e56c"),
        "successor": (464954, "f3fade403255661bdaf57b4b728af060902baa1d69e9a6a18deac901cd093a4f"),
    },
}


def verify_snapshot(root, version, expectations=EXPECTED):
    """Return per-file result; missing, symlink and tampered bytes fail closed."""
    base = Path(root).resolve()
    result = {}
    for relative, versions in expectations.items():
        expected_size, expected_hash = versions[version]
        path = base / relative
        if path.is_symlink() or not path.resolve().is_relative_to(base) or not path.is_file():
            result[relative] = {"status": "BLOCKED_MISSING_OR_UNSAFE"}
            continue
        digest = hashlib.sha256()
        size = 0
        try:
            with path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    size += len(block)
                    digest.update(block)
        except OSError:
            result[relative] = {"status": "BLOCKED_UNREADABLE"}
            continue
        actual = digest.hexdigest()
        result[relative] = {
            "status": "MATCH" if size == expected_size and actual == expected_hash else "MISMATCH",
            "actual_bytes": size, "actual_sha256": actual,
            "expected_bytes": expected_size, "expected_sha256": expected_hash,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-root", type=Path, required=True)
    parser.add_argument("--successor-root", type=Path, required=True)
    args = parser.parse_args()
    output = {
        "schema": "nepse-ca-dual-snapshot-reconciliation/1",
        "original_commit": ORIGINAL_COMMIT, "successor_commit": SUCCESSOR_COMMIT,
        "original": verify_snapshot(args.original_root, "original"),
        "successor": verify_snapshot(args.successor_root, "successor"),
        "admitted_records": 0, "release": "HOLD",
    }
    ok = all(row["status"] == "MATCH"
             for snapshot in (output["original"], output["successor"])
             for row in snapshot.values())
    output["verification_status"] = "VERIFIED_BOTH_VERSIONS" if ok else "BLOCKED"
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
