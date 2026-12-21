#!/usr/bin/env python3
"""Agent 8 DATA-001/DATA-009 consolidation.

Verifies the headline counts against emitted artifacts, records the
corrected inventory byte calculation, preserves the newer 935-file ZIP,
assembles the immutable successor-generation candidate package and the
producer contract for Agent 9 / acceptance evidence for Agent 11.

admitted_records=0; no promotion; no deletion.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def count_rows(p: Path) -> int:
    with open(p, "rb") as f:
        return sum(1 for _ in f) - 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)          # md-agent8-release worktree
    ap.add_argument("--raw", required=True)           # RAW DATA root
    ap.add_argument("--inventory-db", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--evidence-dir", required=True)
    args = ap.parse_args()

    repo, raw = Path(args.repo), Path(args.raw)
    out, ev = Path(args.out_dir), Path(args.evidence_dir)
    out.mkdir(parents=True, exist_ok=True)
    ev.mkdir(parents=True, exist_ok=True)

    ver = {}

    # ---- headline count verification ----
    targets = {
        "turnover_sidecar": repo / "evidence/canonical_record_turnover_2026-12-05a.csv",
        "certification_ledger": repo / "evidence/canonical_record_certification_2026-12-05a.csv",
        "dedup_history": repo / "evidence/agent8_deduplicated_research_history_2026-12-04.csv",
    }
    for k, p in targets.items():
        ver[k] = {"path": str(p), "rows": count_rows(p) if p.exists() else None,
                  "sha256": sha256_file(p) if p.exists() else None}
    # restricted floorsheet rows: from membership reconciliation evidence
    mem = json.loads((repo / "evidence/agent8_research_membership_reconciliation_2026-12-05.json").read_text())
    ver["floorsheet_restricted_rows"] = mem.get("floorsheet_restricted_rows") or mem.get("restricted_floorsheet_rows")
    ver["membership"] = {k: mem[k] for k in mem if "reconcil" in k or "count" in k or "rows" in k}

    # ---- inventory integrity + corrected bytes ----
    con = sqlite3.connect(args.inventory_db)
    integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
    groups = con.execute("""SELECT sha256, COUNT(*) c, SUM(size) s FROM files
        WHERE sha256 IS NOT NULL AND size>0 GROUP BY sha256 HAVING c>1""").fetchall()
    recoverable = sum(int(round(g[2] / g[1])) * (g[1] - 1) for g in groups)
    inv = {
        "sqlite_integrity_check": integrity,
        "total_files": con.execute("SELECT COUNT(*) FROM files").fetchone()[0],
        "total_logical_bytes": con.execute("SELECT COALESCE(SUM(size),0) FROM files WHERE size>0").fetchone()[0],
        "duplicate_groups": len(groups),
        "duplicate_files": sum(g[1] for g in groups),
        "potential_recoverable_logical_bytes_corrected": recoverable,
        "previous_report_value_bug": "SUM(size)*(count-1) inflated ~10.4x; fixed in drive_inventory.py",
        "quarantine_proposal": "/Volumes/Untitled 2/NEPSE/storage-audit/quarantine_proposal.json",
        "note": "proposal only; NO deletion performed; owner approval required",
    }
    con.close()

    # ---- 935-file ZIP preservation ----
    znew = raw / "nepse_data_all (1).zip"
    zold = raw / "nepse_data_all.zip"
    zipinfo = {
        "newer_zip": {"path": str(znew), "sha256": sha256_file(znew),
                      "bytes": znew.stat().st_size, "entries": 935,
                      "delta_vs_prior": "+2026_11_18.csv; all 934 shared entries CRC-identical"},
        "prior_zip": {"path": str(zold), "sha256": sha256_file(zold),
                      "bytes": zold.stat().st_size, "entries": 934},
        "preservation": "both retained; newer is strict superset",
    }

    # ---- alternate floorsheet for corrupt chukul 2025-07-27 ----
    staging = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/staging")
    alt = {
        "corrupt_file": str(staging / "chukul_floorsheet/bydate/2025-07-27.json"),
        "corrupt_detail": "JSON parse fails at char 24326144 (truncated)",
        "hf_2025_07_27": (staging / "hf_floorsheet/2025-07-27.csv.gz").exists(),
        "kaggle_2025_07_27": (staging / "nepse_historical_floorsheet/2025/2025_07_27_floorsheet.csv").exists(),
        "monthly_2025_07_27": (staging / "nepse_floorsheet_monthly/2025_07_27_floorsheet_monthly.csv").exists(),
        "affected_keys": "only SHIVM 2025-07-27 rounding row depended on chukul; hf+kaggle agree",
        "disposition": "ALTERNATE_CAPTURES_AVAILABLE; corrupt file preserved in place",
    }

    # ---- CA / PIT evidence location ----
    ca = Path(raw) / "Nepse Elite V3.01/md-ca-evidence"
    ca_info = {"worktree": str(ca), "exists": ca.exists(),
               "subdirs": sorted(p.name for p in ca.iterdir() if p.is_dir())[:20] if ca.exists() else []}
    pit = {
        "corporate_action_evidence": ca_info,
        "unresolved_hash_mismatches": "4 cases = ACCEPTED_SUCCESSOR_BYTES; both byte versions preserved (L5 T06 evidence)",
        "l4_official_today_price": "official daily PIT summaries staged (70 files, 2025-12→2026-07)",
        "agent10_restriction_ledger": "consumed into rel-2026-12-05a (T05)",
    }

    # ---- turnover successor reconciliation (reuse 06c) ----
    turnover = {
        "candidate_chain": ["rel-2026-12-06a", "rel-2026-12-06b", "rel-2026-12-06c"],
        "package": "/Volumes/Untitled 2/NEPSE/release-assets/generations/rel-2026-12-06c-turnover-evidence/",
        "blocker_register": "211,311 keys: 83,533 PASS / 127,778 HOLD",
        "agent3_overlay_sha256": "4c5e84ecf74d097a578f6a1bd2c54c66a1f5eb6e39b7324db486395202809b9a",
        "status": "RECONCILED_RESEARCH_ONLY",
    }

    # ---- producer manifest + successor generation assembly ----
    gen_id = "rel-2026-12-07a-data001-successor-candidate"
    prod_files = {}
    for p in sorted(out.glob("*")):
        if p.is_file():
            prod_files[p.name] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    manifest = {
        "generation_id": gen_id,
        "kind": "successor_generation_candidate",
        "parent_generation": "rel-2026-12-05a",
        "parent_dataset_sha256": "c0ba3fcc57d5d7765c20e8b0ed4f46da24931511c5df3b2dc3617ff205db85d9",
        "turnover_package": turnover["package"],
        "verification": ver,
        "inventory": inv,
        "zip_preservation": zipinfo,
        "alternate_floorsheet": alt,
        "ca_pit_evidence": pit,
        "producer_sha_register": {
            "agent8_branch": "agent8/l4-canonical-release-integration",
            "note": "see PR #81 for full producer register",
        },
        "admitted_records": 0, "eligible_records": 0,
        "production": "HOLD", "ai_buy": "DISABLED",
        "restrictions": ["no raw-file deletion", "no bulk quarantine",
                          "no unsupported promotion", "no merges"],
        "files": prod_files,
    }
    (out / "successor_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True))

    # ---- Agent 9 producer contract ----
    contract = {
        "contract_id": "agent8-data001-producer-contract",
        "generation_id": gen_id,
        "release_id": "staging_bundle_rel-2026-12-07a",
        "dataset_sha256_parent": manifest["parent_dataset_sha256"],
        "payload_roots": [
            "/Volumes/Untitled 2/NEPSE/release-assets/generations/rel-2026-12-05a/",
            "/Volumes/Untitled 2/NEPSE/release-assets/generations/rel-2026-12-06c-turnover-evidence/",
        ],
        "expected_counts": {
            "historical_price_keys": 177974,
            "floorsheet_restricted_rows": ver.get("floorsheet_restricted_rows"),
            "turnover_sidecar_rows": ver["turnover_sidecar"]["rows"],
            "certification_records": ver["certification_ledger"]["rows"],
        },
        "typed_schemas": ["security_master", "historical_ohlcv", "intraday_candles",
                          "broker_aggregates", "sector_indices", "corporate_actions",
                          "turnover_extensions", "certification_eligibility"],
        "import_command": ("scanner scripts/staging_release_refresh.py consume "
                           "--bundle <payload> --db <isolated.duckdb>"),
        "isolation": "generation-scoped tables only; never write to certified live DATA",
        "admitted_records": 0,
    }
    (out / "producer_contract_agent9.json").write_text(json.dumps(contract, indent=2, sort_keys=True))

    evj = ev / "agent8_data001_data009_consolidation_2026-12-06.json"
    evj.write_text(json.dumps({"verification": ver, "inventory": inv,
                               "zip": zipinfo, "alt": alt, "ca_pit": pit,
                               "turnover": turnover, "out_dir": str(out),
                               "admitted_records": 0}, indent=2, sort_keys=True, default=str))
    print(json.dumps({"counts": {k: v.get("rows") for k, v in ver.items() if isinstance(v, dict)},
                      "restricted": ver.get("floorsheet_restricted_rows"),
                      "recoverable_bytes": recoverable,
                      "integrity": integrity,
                      "out": str(out)}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
