#!/usr/bin/env python3
"""A01 — original staging evidence recovery package.

Indexes the ORIGINAL continuous-ingest staging captures (not
reconstructed exports): every raw payload referenced by
manifest.jsonl is re-hashed and bound to its durable path,
source endpoint template, capture timestamp and status.

Outputs:
  evidence/a01_original_staging_index_2026-12-03.csv   per-file index
  evidence/a01_original_staging_evidence_2026-12-03.json  summary+manifest

Staging root (durable, gitignored by design — ~98MB):
  /Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/
    data/staging/continuous_ingest/

Research-only: admitted_records=0.
"""
import csv
import hashlib
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import continuous_ingest as ci  # noqa: E402

STG = Path(os.environ.get(
    "NEPSE_STAGING_ROOT",
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/"
    "data/staging/continuous_ingest"))
OUT_JSON = ROOT / "evidence/a01_original_staging_evidence_2026-12-03.json"
OUT_CSV = ROOT / "evidence/a01_original_staging_index_2026-12-03.csv"

SOURCE_URLS = {
    "nepse_official_today_price":
        "NEPSE official today-price API via nepse_client "
        "(NepseClient.getPriceVolumeHistory-equivalent history "
        "endpoint; exact path inside nepse_client 0.1.4)",
    "sharesansar_history":
        "https://omitnomis.github.io/ShareSansarScraper/api/"
        "history/{symbol}.json",
    "yonepse_floorsheet":
        "https://raw.githubusercontent.com/Shubhamnpk/yonepse/"
        "main/data/floor_sheet/daily/{date}.json",
    "nepse_live_snapshot":
        "NEPSE live snapshot via nepse_client (intraday)"}


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    man_path = STG / "manifest.jsonl"
    entries = [json.loads(l) for l in
               man_path.read_text().splitlines() if l.strip()]

    rows = []
    problems = []
    status_counts = Counter()
    src_counts = Counter()
    date_min = date_max = None
    for e in entries:
        rel = e["file"]
        p = STG / rel
        src = e["source"]
        src_counts[src] += 1
        status_counts[(src, e.get("status"))] += 1
        d = e.get("date") or (e.get("symbol") and "") or ""
        if e.get("date"):
            date_min = min(date_min or e["date"], e["date"])
            date_max = max(date_max or e["date"], e["date"])
        row = {
            "source": src,
            "date": e.get("date"), "symbol": e.get("symbol"),
            "manifest_status": e.get("status"),
            "retrieved_at": e.get("retrieved_at"),
            "manifest_sha256": e.get("sha256"),
            "manifest_bytes": e.get("bytes"),
            "relative_path": rel,
            "durable_path": str(p),
            "source_url_template": SOURCE_URLS.get(src, ""),
        }
        if not p.exists():
            row["recomputed_sha256"] = None
            row["verify"] = "MISSING_FILE"
            problems.append(rel)
        else:
            actual = sha256_file(p)
            row["recomputed_sha256"] = actual
            row["verify"] = ("MATCH" if actual == e.get("sha256")
                             else "MISMATCH")
            if actual != e.get("sha256"):
                problems.append(rel)
        rows.append(row)

    # methodology version binding
    tool_sha = sha256_file(ROOT / "tools/continuous_ingest.py")
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    tool_git = subprocess.check_output(
        ["git", "log", "-1", "--format=%H %cI", "--",
         "tools/continuous_ingest.py"], cwd=ROOT, text=True).strip()

    # candidates + reports index (derived artifacts, hashed for
    # completeness — originals remain the raw payloads above)
    cand_hashes = {}
    cdir = STG / "candidates"
    if cdir.exists():
        for p in sorted(cdir.glob("*.json")):
            cand_hashes[p.name] = sha256_file(p)

    summary = {
        "artifact": "a01_original_staging_evidence",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "staging_root": str(STG),
        "staging_root_note": ("durable local storage, intentionally "
                              "gitignored (~98MB); absolute paths in "
                              "index CSV are the accessible references"),
        "original_manifest": {
            "path": str(man_path),
            "sha256": sha256_file(man_path),
            "entries": len(entries)},
        "coverage": {
            "entries": len(entries),
            "unique_sources": sorted(src_counts),
            "per_source_status": {f"{s}|{st}": n for (s, st), n in
                                  status_counts.items()},
            "date_range": [date_min, date_max]},
        "verification": {
            "files_rehashed": len(rows),
            "match": sum(1 for r in rows if r["verify"] == "MATCH"),
            "mismatch": sum(1 for r in rows if r["verify"] == "MISMATCH"),
            "missing": sum(1 for r in rows if r["verify"] == "MISSING_FILE"),
            "problems": problems[:50]},
        "methodology_versions": {
            "continuous_ingest_py_sha256": tool_sha,
            "last_commit_touching_tool": tool_git,
            "repo_head_at_package": head,
            "note": ("raw captures span multiple tool revisions; "
                     "manifest retrieved_at timestamps + per-file "
                     "sha256 are the authoritative binding")},
        "candidate_index_sha256": cand_hashes,
        "index_csv": OUT_CSV.name,
        "financial": {"budget_usd": 0, "paid_services": "NONE"},
        "status": ("READY_FOR_INDEPENDENT_REVIEW" if not problems
                   else "FAILED")}

    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    OUT_JSON.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({"entries": len(entries),
                      "verify": summary["verification"],
                      "sources": summary["coverage"]["unique_sources"]},
                     indent=1))


if __name__ == "__main__":
    sys.exit(main())
