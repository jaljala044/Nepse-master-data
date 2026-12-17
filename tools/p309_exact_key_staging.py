#!/usr/bin/env python3
"""P309: apply numerically-verified exact-key corrections to isolated staging.

Reads the P309 disposition register and, for each row whose disposition is
CANDIDATE_CHANGE_TO_CONTROL and whose status is NUMERICALLY_VERIFIED, writes a
corrected copy of the affected p213_reconstructed_ohlcv_v2 daily CSV into an
isolated staging directory. Source evidence files are never modified.

Scope: only the dispositioned field is changed. Dependent raw-tape aggregates
(turnover, txn_count) are left untouched and flagged in the manifest for
reviewer awareness. admitted_records=0; research-only staging.

Modes:
  apply     (default) write corrected staging copies + manifest
  --verify  readback: recompute staging outputs and compare to manifest
  --rollback remove the staging output directory (sources are never touched)
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DISPOSITION = ROOT / "evidence/p309_exact_key_candidate_disposition_2026-12-17.csv"
RECON_DIR = ROOT / "evidence/p213_reconstructed_ohlcv_v2"
DEFAULT_OUT = ROOT / "data/staging/p309_exact_key_corrections_2026-12-17"
MANIFEST_NAME = "p309_staging_manifest.json"

APPLICABLE = {("CANDIDATE_CHANGE_TO_CONTROL", "NUMERICALLY_VERIFIED")}
DEPENDENT_FIELDS = {
    "volume": ["turnover", "txn_count"],
}


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(p.resolve())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_dispositions(path: Path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def applicable_rows(rows):
    return [r for r in rows
            if (r["disposition"], r["status"]) in APPLICABLE
            and r["candidate_value"].strip() != ""]


def apply_corrections(out_dir: Path, rows):
    """Write corrected daily CSVs. Returns manifest dict."""
    by_date = {}
    for r in applicable_rows(rows):
        by_date.setdefault(r["trade_date"], []).append(r)

    manifest = {"stamp": "2026-12-17", "admitted_records": 0,
                "scope": "isolated staging only; sources unmodified",
                "files": [], "skipped": []}
    for date, corrections in sorted(by_date.items()):
        src = RECON_DIR / f"{date}.csv"
        if not src.exists():
            manifest["skipped"].append({"date": date, "reason": "source_missing"})
            continue
        dst = out_dir / f"{date}.csv"
        out_dir.mkdir(parents=True, exist_ok=True)
        with open(src, "rb") as probe:
            eol = "\r\n" if b"\r\n" in probe.read(4096) else "\n"
        changed = []
        with open(src, newline="", encoding="utf-8") as fin, \
                open(dst, "w", newline="", encoding="utf-8") as fout:
            reader = csv.DictReader(fin)
            fieldnames = reader.fieldnames
            writer = csv.DictWriter(fout, fieldnames=fieldnames, lineterminator=eol)
            writer.writeheader()
            wanted = {(c["symbol"], c["field"]): c for c in corrections}
            for row in reader:
                applied = []
                dependents = set()
                for (sym, field), corr in wanted.items():
                    if row["symbol"] != sym:
                        continue
                    new = corr["candidate_value"].strip()
                    if row[field] == new:
                        applied.append({"field": field, "value": new,
                                        "state": "already_applied"})
                    else:
                        applied.append({"field": field,
                                        "old": row[field], "new": new,
                                        "state": "applied"})
                        row[field] = new
                    dependents.update(DEPENDENT_FIELDS.get(field, []))
                if applied:
                    changed.append({"symbol": row["symbol"],
                                    "fields": applied,
                                    "dependent_fields_unchanged":
                                        sorted(dependents)})
                writer.writerow(row)
        manifest["files"].append({
            "date": date,
            "source": _rel(src),
            "source_sha256": sha256_file(src),
            "output": _rel(dst),
            "output_sha256": sha256_file(dst),
            "changed_rows": changed,
        })
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / MANIFEST_NAME).write_text(json.dumps(manifest, indent=1) + "\n")
    return manifest


def verify(out_dir: Path):
    """Readback: staging outputs must exist and match manifest hashes."""
    mpath = out_dir / MANIFEST_NAME
    if not mpath.exists():
        return {"ok": False, "reason": "manifest_missing"}
    manifest = json.loads(mpath.read_text())
    problems = []
    for f in manifest["files"]:
        dst = ROOT / f["output"]
        if not dst.exists():
            problems.append({"file": f["output"], "problem": "missing"})
            continue
        if sha256_file(dst) != f["output_sha256"]:
            problems.append({"file": f["output"], "problem": "sha_mismatch"})
        src = ROOT / f["source"]
        if sha256_file(src) != f["source_sha256"]:
            problems.append({"file": f["source"], "problem": "source_modified"})
    return {"ok": not problems, "problems": problems,
            "files_checked": len(manifest["files"]),
            "changed_rows": sum(len(f["changed_rows"]) for f in manifest["files"])}


def rollback(out_dir: Path):
    """Remove staging outputs only; verify sources are untouched."""
    mpath = out_dir / MANIFEST_NAME
    if not mpath.exists():
        return {"ok": False, "reason": "manifest_missing"}
    manifest = json.loads(mpath.read_text())
    bad = [f["source"] for f in manifest["files"]
           if sha256_file(ROOT / f["source"]) != f["source_sha256"]]
    if bad:
        return {"ok": False, "reason": "source_modified_refusing_rollback",
                "sources": bad}
    shutil.rmtree(out_dir)
    return {"ok": True, "removed": str(out_dir),
            "sources_verified_unmodified": len(manifest["files"])}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--disposition", type=Path, default=DISPOSITION)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    args = ap.parse_args()

    if args.rollback:
        print(json.dumps(rollback(args.out), indent=1))
        return 0
    if args.verify:
        res = verify(args.out)
        print(json.dumps(res, indent=1))
        return 0 if res["ok"] else 1

    rows = load_dispositions(args.disposition)
    n = len(applicable_rows(rows))
    manifest = apply_corrections(args.out, rows)
    summary = {
        "applicable_rows": n,
        "files_written": len(manifest["files"]),
        "skipped": manifest["skipped"],
        "changed_rows": sum(len(f["changed_rows"]) for f in manifest["files"]),
        "out": str(args.out),
        "admitted_records": 0,
    }
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
