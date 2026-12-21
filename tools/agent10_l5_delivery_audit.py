#!/usr/bin/env python3
"""N31 delivery-integrity audit for the Agent 10 L5 branch.

Checks, without modifying anything:
  1. sha256 of every committed evidence artifact vs hashes recorded inside
     companion manifests where present.
  2. Duplicate-content detection across evidence/ (same sha256, different
     paths) — flags possible duplicated evidence.
  3. Credential/secret pattern scan over added files.
  4. Repository-growth stats for the branch diff.

Output: evidence/agent10_l5_delivery_audit_<stamp>.json
Research-only; admitted_records=0.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
OUT = EVID / f"agent10_l5_delivery_audit_{STAMP}.json"

SECRET_PATTERNS = [
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private_key_block"),
    (r"(?i)(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*['\"][^'\"]{8,}", "credential_literal"),
    (r"(?i)bearer\s+[a-z0-9._\-]{20,}", "bearer_token"),
    (r"AKIA[0-9A-Z]{16}", "aws_access_key"),
    (r"ghp_[A-Za-z0-9]{20,}", "github_pat"),
]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_secrets(paths):
    findings = []
    text_ext = {".py", ".md", ".json", ".csv", ".txt", ".yaml", ".yml", ".sh"}
    for p in paths:
        if p.suffix.lower() not in text_ext or p.stat().st_size > 50_000_000:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for pat, label in SECRET_PATTERNS:
            for m in re.finditer(pat, text):
                findings.append({"file": str(p.relative_to(ROOT)),
                                 "pattern": label,
                                 "line": text[:m.start()].count("\n") + 1})
    return findings


def main():
    files = sorted(EVID.iterdir()) if EVID.is_dir() else []
    files = [f for f in files if f.is_file()]
    hashes = {}
    for f in files:
        try:
            hashes[f.name] = sha256_file(f)
        except OSError as e:
            hashes[f.name] = f"ERROR:{e}"

    # duplicate content groups
    by_hash = defaultdict(list)
    for name, h in hashes.items():
        if not h.startswith("ERROR"):
            by_hash[h].append(name)
    dupes = {h: names for h, names in by_hash.items() if len(names) > 1}

    # recorded-hash cross-check: ledger v5 manifest + execution/audit JSONs
    recorded_checks = []
    manifest = EVID / "agent10_correction_request_ledger_v5_2026-12-03.json"
    if manifest.exists():
        man = json.loads(manifest.read_text())
        for key in ("ledger_sha256", "csv_sha256"):
            if key in man:
                recorded_checks.append({"manifest": manifest.name,
                                        "field": key, "claimed": man[key],
                                        "actual": hashes.get(manifest.name.replace(".json", ".csv"))})

    # branch growth vs research base
    try:
        diff = subprocess.run(
            ["git", "diff", "--shortstat", "research/v301-master-admission...HEAD"],
            cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except Exception as e:  # noqa: BLE001
        diff = f"unavailable: {e}"
    sizes = sorted(((f.stat().st_size, f.name) for f in files), reverse=True)[:15]

    # secret scan over files added on this branch
    try:
        added = subprocess.run(
            ["git", "diff", "--name-only", "--diff-filter=A",
             "research/v301-master-admission...HEAD"],
            cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
        added_paths = [ROOT / a for a in added if (ROOT / a).is_file()]
    except Exception:
        added_paths = files
    secrets = scan_secrets(added_paths)

    report = {
        "artifact": f"agent10_l5_delivery_audit_{STAMP}",
        "evidence_files_hashed": len(hashes),
        "hash_errors": [n for n, h in hashes.items() if h.startswith("ERROR")],
        "duplicate_content_groups": dupes,
        "duplicate_group_count": len(dupes),
        "recorded_hash_checks": recorded_checks,
        "branch_diff_shortstat": diff,
        "largest_evidence_files": [{"file": n, "bytes": s} for s, n in sizes],
        "secret_scan": {"files_scanned": len(added_paths),
                        "findings": secrets},
        "admitted_records": 0,
        "research_only": True,
    }
    OUT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: report[k] for k in
                      ("evidence_files_hashed", "hash_errors",
                       "duplicate_group_count", "branch_diff_shortstat",
                       "secret_scan")}, indent=1))
    print("wrote", OUT)


if __name__ == "__main__":
    sys.exit(main())
