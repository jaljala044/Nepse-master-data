#!/usr/bin/env python3
"""Post-process lifecycle_floorsheet_first_trade_sweep output.

Fixes two issues in the raw sweep:
1. Multi-lineage merge duplicated identical contract IDs -> false
   validation FAIL. Re-validates per lineage and dedupes by contract ID.
2. Pre-2021 floorsheet files are partial tape (~4-6k rows/day vs ~50-120k
   post-2021) -> earliest dates before 2021-01-01 are archive-lower-bounds,
   flagged PARTIAL_ERA. Dates == archive start (2014-05-05/06) flagged
   ARCHIVE_BOUNDARY.

Re-reads only the earliest-date files per agreeing lineage (cheap).
Emits evidence/lifecycle_floorsheet_first_trade_sweep_v2_<stamp>.{json,csv}
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

try:
    from .lifecycle_floorsheet_first_trade_sweep import (
        ADAPTERS, LINEAGES, _iter_from_bytes, clean_num, file_trade_date,
        sha256_bytes, validate_contracts,
    )
except ImportError:  # support direct script execution from tools/
    from lifecycle_floorsheet_first_trade_sweep import (
        ADAPTERS, LINEAGES, _iter_from_bytes, clean_num, file_trade_date,
        sha256_bytes, validate_contracts,
    )

FULL_TAPE_START = "2021-01-01"
ARCHIVE_START_DATES = {"2014-05-05", "2014-05-06"}


def find_files(lineage: str, day: str, root: Path):
    """Locate every floorsheet file for a date in a lineage directory."""
    base = root / LINEAGES[lineage]
    if not base.is_dir():
        return []
    adapter = ADAPTERS[lineage]
    kind = adapter["kind"]
    pat = {"csv": "*.csv", "csvgz": "*.csv.gz"}.get(kind, "*.json")
    candidates = []
    for path in base.rglob(pat):
        if path.name == "stocks.json":
            continue
        if file_trade_date(path, adapter) == day:
            candidates.append(path)
        elif kind == "yonepse_json":
            try:
                if json.loads(path.read_text()).get("date") == day:
                    candidates.append(path)
            except Exception:
                continue
    return sorted(set(candidates))


def contracts_for(lineage, sym, day, root, stock_map):
    adapter = ADAPTERS[lineage]
    rows, pins = [], []
    for path in find_files(lineage, day, root):
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        rows.extend(r for r in _iter_from_bytes(raw, path, lineage, adapter, stock_map)
                    if r[0] == sym and r[5] == day)
        pins.append((path.relative_to(root).as_posix(), sha256_bytes(raw)))
    return rows, pins


def deduplicate_contracts(contract_groups):
    """Deduplicate identical mirrored contracts and count conflicting IDs."""
    merged, seen, conflicts = [], {}, 0
    for group_index, contracts in enumerate(contract_groups):
        for contract in contracts:
            cid = str(contract[1]).strip()
            signature = tuple(str(v) for v in (
                contract[0], contract[1], contract[2], contract[3],
                contract[4], contract[5],
            ))
            if cid and cid in seen:
                prior_signature, prior_group = seen[cid]
                # Same-lineage duplicate IDs are invalid even when byte-identical.
                # Cross-lineage repeats are deduped only when every field agrees.
                if prior_group == group_index or prior_signature != signature:
                    conflicts += 1
                continue
            if cid:
                seen[cid] = (signature, group_index)
            merged.append(contract)
    return merged, conflicts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--stamp", default="2026-11-29")
    args = ap.parse_args()
    root = Path(args.root)
    ev = root / "evidence"

    src_csv = ev / f"lifecycle_floorsheet_first_trade_sweep_{args.stamp}.csv"
    rows = list(csv.DictReader(open(src_csv, newline="")))
    src_json = ev / f"lifecycle_floorsheet_first_trade_sweep_{args.stamp}.json"
    source_manifest = json.loads(src_json.read_text()) if src_json.is_file() else {}
    input_manifest_name = source_manifest.get("input_manifest", "")
    input_manifest_path = ev / input_manifest_name if input_manifest_name else None

    stock_map = {}
    for lg in ("yonepse_api_gaps", "yonepse_api_tail"):
        p = root / LINEAGES[lg] / "stocks.json"
        if p.is_file():
            for sid, v in json.loads(p.read_text()).items():
                stock_map[sid] = v

    out = []
    for r in rows:
        sym = r["symbol"]
        earliest = r["earliest_contract_date"]
        lineages = [l for l in r["lineages_at_earliest"].split("|") if l]
        # collect contracts per lineage, dedupe by contract id across
        # lineages republishing the same tape
        pins, contract_groups = [], []
        per_lineage_stats = {}
        for lg in lineages:
            contracts, digests = contracts_for(lg, sym, earliest, root,
                                                stock_map)
            for path, digest in digests:
                pins.append(f"{lg}:{path}:{digest}")
            per_lineage_stats[lg] = validate_contracts(contracts)
            contract_groups.append(contracts)
        merged, duplicate_conflicts = deduplicate_contracts(contract_groups)
        stats = validate_contracts(merged)
        if duplicate_conflicts:
            stats["validation_pass"] = False
        n_agree = len(lineages)
        era = ("FULL_TAPE" if earliest >= FULL_TAPE_START
               else "PARTIAL_ERA_PRE2021")
        boundary = earliest in ARCHIVE_START_DATES
        if duplicate_conflicts:
            tier = "CONTRACT_TAPE_DUPLICATE_CONFLICT"
        elif r.get("official_daily_activity_corroborates") == "yes":
            tier = "OFFICIAL_DAILY_ACTIVITY_CORROBORATED"
        elif n_agree >= 2 and stats.get("validation_pass"):
            tier = "CONTRACT_TAPE_MULTI_LINEAGE_AGREE"
        elif stats.get("validation_pass"):
            tier = "CONTRACT_TAPE_SINGLE_LINEAGE"
        else:
            tier = "CONTRACT_TAPE_UNVALIDATED"
        if era == "PARTIAL_ERA_PRE2021":
            tier += "_" + era
        rel = r["lifecycle_relation"]
        if boundary and rel in ("AGREES_VALID_FROM", "LATER_THAN_LIFECYCLE",
                                "LIFECYCLE_BLANK"):
            rel += "_ARCHIVE_BOUNDARY"
        out.append({
            "symbol": sym, "security_id": r["security_id"],
            "lifecycle_valid_from": r["lifecycle_valid_from"],
            "lifecycle_status": r["lifecycle_status"],
            "earliest_contract_date": earliest,
            "coverage_era": era,
            "archive_boundary": str(boundary).lower(),
            "lineages_at_earliest": "|".join(lineages),
            "n_lineages_at_earliest": n_agree,
            "n_contracts_deduped": stats.get("contracts", ""),
            "price_min": stats.get("price_min", ""),
            "price_max": stats.get("price_max", ""),
            "volume": stats.get("volume", ""),
            "contract_validation": "PASS" if stats.get("validation_pass") else "FAIL",
            "duplicate_contract_conflicts": duplicate_conflicts,
            "official_daily_activity_corroborates": r.get("official_daily_activity_corroborates", "no"),
            "first_date_file_pins": ";".join(pins),
            "lineage_first_dates": r["lineage_first_dates"],
            "tier": tier,
            "lifecycle_relation": rel,
        })

    out_csv = ev / f"lifecycle_floorsheet_first_trade_sweep_v2_{args.stamp}.csv"
    fields = list(out[0])
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out)

    manifest = {
        "kind": "lifecycle_floorsheet_first_trade_sweep_v2",
        "stamp": args.stamp,
        "source_csv": src_csv.name,
        "source_csv_sha256": sha256_bytes(src_csv.read_bytes()),
        "source_sweep_manifest": src_json.name if src_json.is_file() else "",
        "source_sweep_manifest_sha256": sha256_bytes(src_json.read_bytes()) if src_json.is_file() else "",
        "input_manifest": input_manifest_name,
        "input_manifest_sha256": sha256_bytes(input_manifest_path.read_bytes()) if input_manifest_path and input_manifest_path.is_file() else "",
        "symbols": len(out),
        "full_tape_start": FULL_TAPE_START,
        "archive_boundary_dates": sorted(ARCHIVE_START_DATES),
        "tier_counts": dict(Counter(r["tier"] for r in out)),
        "relation_counts": dict(Counter(r["lifecycle_relation"] for r in out)),
        "csv": out_csv.name,
        "csv_sha256": sha256_bytes(out_csv.read_bytes()),
        "admitted_records": 0,
        "note": ("Post-processed: contract IDs deduped across lineages "
                 "republishing the same tape; pre-2021 dates flagged "
                 "PARTIAL_ERA (archive tape is thin ~4-6k rows/day vs "
                 "~50-120k post-2021) so earliest dates there are "
                 "lower bounds, not verified debuts."),
    }
    out_json = ev / f"lifecycle_floorsheet_first_trade_sweep_v2_{args.stamp}.json"
    out_json.write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps({"tiers": manifest["tier_counts"],
                      "relations": manifest["relation_counts"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
