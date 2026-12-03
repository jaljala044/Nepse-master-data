#!/usr/bin/env python3
"""P330 — environment-independent verification of the shared
continuous_ingest staging store.

Verifies, using ONLY the committed manifest (no producer code):
  - every manifest record: file exists under <staging>/, sha256 and
    byte length match, relative paths resolve without escaping
  - every raw file on disk has a manifest record (unmanifested = fail)
  - conflicting manifest records for the same resolved path = fail

Usage:
  python3 tools/p330_shared_staging_verify.py \
      --staging "/path/to/data/staging/continuous_ingest"

Exit 0 = fully verified. Prints JSON report to stdout.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def verify(staging: Path):
    staging = staging.resolve()
    problems = []
    mf = staging / "manifest.jsonl"
    manifest = {}
    if not mf.exists():
        return {"verified": False,
                "problems": [{"error": "manifest_missing"}]}
    for ln, line in enumerate(mf.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
            if not isinstance(rec, dict) or not rec.get("file") \
                    or not rec.get("sha256"):
                raise ValueError("missing file/sha256")
            if rec.get("bytes") is None or \
                    not isinstance(rec.get("bytes"), int):
                raise ValueError("missing/invalid byte length")
            p = Path(rec["file"])
            rp = p.resolve() if p.is_absolute() else \
                (staging / p).resolve()
            if staging not in rp.parents:
                raise ValueError("path escape")
        except Exception:
            problems.append({"manifest_line": ln,
                             "error": "malformed_record"})
            continue
        key = str(rp)
        prev = manifest.get(key)
        if prev is not None and (prev.get("sha256") != rec["sha256"]
                                 or prev.get("bytes") != rec["bytes"]):
            problems.append({"file": rec["file"],
                             "error": "conflicting_manifest_records"})
            continue
        manifest[key] = rec
    seen = set()
    raw = staging / "raw"
    files = sorted(raw.glob("*/*.json*")) if raw.exists() else []
    for p in files:
        sp = str(p.resolve())
        seen.add(sp)
        rec = manifest.get(sp)
        if rec is None:
            problems.append({"file": sp,
                             "error": "unmanifested_raw_file"})
            continue
        body = p.read_bytes()
        if sha256(body) != rec["sha256"]:
            problems.append({"file": sp, "error": "sha256_mismatch"})
        if len(body) != rec["bytes"]:
            problems.append({"file": sp, "error": "byte_length_mismatch"})
    for path_s, rec in manifest.items():
        if path_s not in seen and not Path(path_s).exists():
            problems.append({"file": rec.get("file", path_s),
                             "error": "manifest_file_missing"})
    return {"verified": not problems,
            "staging": str(staging),
            "manifest_records": len(manifest),
            "raw_files": len(files),
            "problems": problems[:50],
            "problem_count": len(problems)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--staging", required=True)
    a = ap.parse_args()
    rep = verify(Path(a.staging))
    print(json.dumps(rep, indent=1))
    return 0 if rep["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
