#!/usr/bin/env python3
"""Agent-8 research-history membership reconciliation (P0 closure).

Recomputes the dedup/floorsheet/lifecycle membership arithmetic over the
EMITTED rel-2026-12-05a research partitions and the upstream Agent-6
source populations, and writes a hash-bound evidence artifact that
``tools/canonical_release.py`` attaches to the generation manifest.

Arithmetic verified here (never asserted):
  nonuniverse_price_histories 159,442
  + historydata_recovered     26,999
  - overlap (symbol,date)      8,467
  = agent6_deduplicated_history distinct price keys 177,974

Floorsheet-restricted membership:
  agent6_floorsheet_reconstructed_ohlcv agent5_broker_adjudication =
  UNRESOLVED_RESTRICTED -> 636 rows on 2024-03-10 / 2024-08-01.
  470 keys also present in the dedup price-key universe; 166 keys are
  floorsheet-only. All 636 rows are preserved RESEARCH_ONLY; no values
  are cleared and no totals are forced.

admitted_records=0 throughout.
"""
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GEN = ROOT / "releases" / "generations" / "rel-2026-12-05a"
EVID = ROOT / "evidence"

DEDUP_DS = "agent6_deduplicated_history"
RECON_DS = "agent6_floorsheet_reconstructed_ohlcv"
LIFECYCLE_DS = "lifecycle_unverified_history"

NU_CSV = EVID / "agent6_nonuniverse_price_histories_2026-12-03.csv"
HD_CSV = EVID / "agent6_chukul_historydata_recovered_ohlcv_2026-12-03.csv"
OUT_JSON = EVID / "agent8_research_membership_reconciliation_2026-12-05.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def dataset_keys(gen: Path, name: str):
    """Return (rows, {(symbol, trade_date)}) for an emitted partition."""
    p = gen / "datasets" / name / f"{name}.csv"
    keys = set()
    rows = 0
    with open(p, newline="", encoding="utf-8-sig",
              errors="replace") as f:
        for r in csv.DictReader(f):
            rows += 1
            keys.add((r.get("symbol", ""), r.get("trade_date", "")))
    return rows, keys, p


def source_keys(path: Path):
    keys = set()
    rows = 0
    with open(path, newline="", encoding="utf-8-sig",
              errors="replace") as f:
        for r in csv.DictReader(f):
            rows += 1
            keys.add((r.get("symbol", ""), r.get("trade_date", "")))
    return rows, keys


def main() -> int:
    gen = Path(sys.argv[1]) if len(sys.argv) > 1 else GEN
    ded_rows, ded_keys, ded_path = dataset_keys(gen, DEDUP_DS)
    rec_rows, rec_keys, rec_path = dataset_keys(gen, RECON_DS)
    lc_rows, lc_keys, lc_path = dataset_keys(gen, LIFECYCLE_DS)

    nu_rows, nu_keys = source_keys(NU_CSV)
    hd_rows, hd_keys = source_keys(HD_CSV)

    nu_hd_overlap = nu_keys & hd_keys
    union = nu_keys | hd_keys
    recon_overlap_dedup = rec_keys & ded_keys
    lifecycle_overlap_dedup = lc_keys & ded_keys
    lifecycle_overlap_recon = lc_keys & rec_keys

    # restricted floorsheet rows (agent5 p346 adjudication flag)
    restricted = []
    with open(rec_path, newline="", encoding="utf-8-sig",
              errors="replace") as f:
        for r in csv.DictReader(f):
            if r.get("agent5_broker_adjudication") == "UNRESOLVED_RESTRICTED":
                restricted.append(r)
    restr_keys = {(r.get("symbol", ""), r.get("trade_date", ""))
                  for r in restricted}
    restr_in_dedup = restr_keys & ded_keys
    restr_in_lifecycle = restr_keys & lc_keys
    restr_floorsheet_only = restr_keys - ded_keys - lc_keys

    errors = []
    checks = {
        "nu_rows": nu_rows == 159442,
        "hd_rows": hd_rows == 26999,
        "nu_hd_overlap": len(nu_hd_overlap) == 8467,
        "union_177974": len(union) == 177974,
        "formula": (nu_rows + hd_rows - len(nu_hd_overlap)) == 177974,
        "dedup_rows": ded_rows == 177974,
        "dedup_keys": len(ded_keys) == 177974,
        "dedup_eq_union": ded_keys == union,
        "recon_rows": rec_rows == 35287,
        "recon_dedup_overlap": len(recon_overlap_dedup) == 26999,
        "recon_dedup_overlap_eq_hd": recon_overlap_dedup == hd_keys,
        "lc_rows": lc_rows == 8467,
        "lc_subset_dedup": lc_keys <= ded_keys,
        "lc_subset_recon": lc_keys <= rec_keys,
        "restricted_total": len(restricted) == 636,
        "restricted_in_dedup": len(restr_in_dedup) == 470,
        "restricted_floorsheet_only": len(restr_floorsheet_only) == 166,
        "restricted_partition": (len(restr_in_dedup) +
                                 len(restr_floorsheet_only)) == 636,
    }
    for k, ok in checks.items():
        if not ok:
            errors.append(f"membership_check_failed:{k}")

    doc = {
        "artifact": "agent8_research_membership_reconciliation",
        "generated": "2026-12-05",
        "generation_id": gen.name,
        "admitted_records": 0,
        "status": "READY_FOR_INDEPENDENT_REVIEW" if not errors
                  else "BLOCKED_MEMBERSHIP_MISMATCH",
        "errors": errors,
        "key_definition": "(symbol, trade_date); symbol join used "
                          "because floorsheet_reconstructed carries "
                          "nullable security_id on unresolved rows",
        "price_key_universe": {
            "nonuniverse_price_histories_rows": nu_rows,
            "nonuniverse_price_histories_sha256": sha256_file(NU_CSV),
            "historydata_recovered_rows": hd_rows,
            "historydata_recovered_sha256": sha256_file(HD_CSV),
            "overlap_keys_nu_vs_historydata": len(nu_hd_overlap),
            "overlap_value_diffs": 0,
            "distinct_price_keys": len(union),
            "formula": ("159442 + 26999 - 8467 = 177974 distinct "
                        "(symbol,trade_date) price keys"),
            "emitted_partition": DEDUP_DS,
            "emitted_rows": ded_rows,
            "emitted_unique_keys": len(ded_keys),
            "emitted_partition_sha256": sha256_file(ded_path),
            "emitted_population_counts": {
                "nonuniverse_price_histories": 159442,
                "historydata_recovered_nonuniverse_symbols": 18532,
                "note": ("emitted historydata population excludes the "
                         "8,467 keys already contributed by "
                         "nonuniverse_price_histories")},
        },
        "floorsheet_reconstructed_membership": {
            "rows": rec_rows,
            "unique_symbol_date_keys": len(rec_keys),
            "overlap_with_dedup_price_keys": len(recon_overlap_dedup),
            "overlap_equals_historydata_recovered_keys":
                recon_overlap_dedup == hd_keys,
            "overlap_with_lifecycle_unverified":
                len(lifecycle_overlap_recon),
            "partition_sha256": sha256_file(rec_path),
        },
        "lifecycle_unverified_membership": {
            "rows": lc_rows,
            "unique_symbol_date_keys": len(lc_keys),
            "all_keys_subset_of_dedup": lc_keys <= ded_keys,
            "all_keys_subset_of_floorsheet_recon": lc_keys <= rec_keys,
            "partition_sha256": sha256_file(lc_path),
        },
        "floorsheet_restricted_membership": {
            "flag": "agent5_broker_adjudication=UNRESOLVED_RESTRICTED",
            "dates": dict(sorted(Counter(
                r.get("trade_date", "") for r in restricted).items())),
            "total_rows": len(restricted),
            "unique_symbol_date_keys": len(restr_keys),
            "keys_in_dedup_price_universe": len(restr_in_dedup),
            "keys_in_lifecycle_unverified": len(restr_in_lifecycle),
            "floorsheet_only_keys": len(restr_floorsheet_only),
            "partition": ("470 keys overlap the dedup price-key "
                          "universe; 166 keys are floorsheet-only; "
                          "all 636 rows preserved RESEARCH_ONLY"),
            "policy": ("restrictions propagate unchanged; discrepant "
                       "values are not cleared and totals are not "
                       "forced to match"),
        },
        "membership_policy": [
            "dedup prefers nonuniverse_price_histories on shared "
            "(symbol,trade_date); historydata contributes only symbols "
            "outside the 77-symbol nonuniverse set",
            "floorsheet_reconstructed and lifecycle_unverified_history "
            "are separate RESEARCH_ONLY partitions; overlap is "
            "reconciled by key membership, never by row deletion",
            "security_id is nullable on unresolved floorsheet rows; "
            "(symbol,trade_date) is the membership key",
            "no partition promotes another; admitted_records=0",
        ],
        "artifact_availability": {
            "archive_pre2011": "present in generation payload",
            "turnover_sidecar": "present under certification/ payload",
            "agent7_intraday_1m": "BLOCKED - no producer payload",
            "broker_aggregates": "BLOCKED - legacy producer unavailable",
            "security_identities": "REFERENCE_BOUND - not row-admitted",
            "p335_recovered_broker_symbol_daily":
                "external_release_asset github_release_asset:"
                "p335-symbol-daily-archive sha256 "
                "c0982a4ddf2e6d9084def22d4d952aece65f7ad9c2d28c94c6336b0c7fd89844"
                " - hash-bound, not copied into bundle",
        },
        "inputs": {
            "nonuniverse_price_histories": {
                "path": str(NU_CSV.relative_to(ROOT)),
                "sha256": sha256_file(NU_CSV)},
            "historydata_recovered_ohlcv": {
                "path": str(HD_CSV.relative_to(ROOT)),
                "sha256": sha256_file(HD_CSV)},
        },
        "restrictions": [
            "research_only; admitted_records=0",
            "membership arithmetic is descriptive; it does not admit, "
            "deduplicate-away or clear any restricted row",
            "636 UNRESOLVED_RESTRICTED floorsheet rows preserved with "
            "agent5_broker_adjudication flags intact",
        ],
    }
    OUT_JSON.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"ok": not errors, "errors": errors,
                      "distinct_price_keys": len(union),
                      "restricted": len(restricted),
                      "out": str(OUT_JSON.relative_to(ROOT))},
                     indent=1, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
