"""Dry-run tier classification of the OHLCV exception keys.

Runs master_admission.evaluate over the derived admission candidates using
the PR #469 baseline-derived evidence feeds and the three-source consensus
matrix. Research classification only: admitted stays 0, every record keeps
status HOLD, and no raw source is mutated.

Inputs are the per-set candidate files emitted by build_security_master
(admission_candidates_<set>_<stamp>.csv). Outputs mirror that layout:
per-set assignment CSVs carry the per-record tier + reasons (the tiers
JSON keeps only aggregate counts, since record detail is fully described
by the assignment rows plus price_basis="raw").
"""
import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from historical_evidence import load
from master_admission import evaluate, read_csv, cross_source_keys
import lifecycle_baseline

CANDIDATE_GLOB = "admission_candidates_*_{stamp}.csv"
ASSIGN_FIELDS = ["candidate_set", "symbol", "trade_date", "security_id",
                 "price_basis", "tier", "reasons", "ato_classification"]


def _ato_classifications(root, stamp):
    """(symbol, date) -> ATO field-level classification from
    tools/ato_field_resolution.py output. Field-level annotation only:
    every classification carries release_allowed=False, so this never
    promotes a record — it documents why the open field is unresolved."""
    path = root / "evidence" / f"ato_field_resolution_{stamp}.csv"
    if not path.is_file():
        return {}
    return {(r["symbol"], r["date"]): r.get("classification", "")
            for r in read_csv(path.read_bytes())}


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(root, stamp, out_dir="evidence"):
    root = Path(root)
    out = root / out_dir
    manifest = lifecycle_baseline.load_manifest(root / "evidence/pr469_baseline_manifest.json")
    raw = lifecycle_baseline.load_raw(root, manifest)
    lifecycle = read_csv(raw["lifecycle"])
    ids = {r["security_id"]: {"symbol": r["symbol"]} for r in lifecycle}

    sources = json.loads((out / f"exception_admission_sources_{stamp}.json").read_text())
    # Optional per-source manifest fragments (e.g. the NEPSE official
    # today-price extract) merged in without rebuilding the master
    # sources manifest.
    for frag in sorted(out.glob(f"admission_sources_extra_*_{stamp}.json")):
        sources.update(json.loads(frag.read_text()))
    evidence = load(root, json.loads((out / f"admission_evidence_manifest_{stamp}.json").read_text()))
    cross_source = cross_source_keys(root / "evidence/exception_evidence_consensus_matrix_2026-11-29.csv")
    hist_keys_path = out / f"cross_source_history_keys_{stamp}.csv"
    if hist_keys_path.is_file():
        cross_source.update(cross_source_keys(hist_keys_path))
    oa_keys_path = out / f"official_archive_history_keys_{stamp}.csv"
    if oa_keys_path.is_file():
        cross_source.update(cross_source_keys(oa_keys_path))

    cand_paths = sorted(out.glob(CANDIDATE_GLOB.format(stamp=stamp)))
    if not cand_paths:
        raise SystemExit(f"no candidate files matching {CANDIDATE_GLOB.format(stamp=stamp)} in {out}")
    candidates = []
    for p in cand_paths:
        candidates.extend(read_csv(p.read_bytes()))

    # The NEPSE official today-price extract overlaps archive coverage on
    # ~61k business keys. evaluate() treats same (security_id, date,
    # basis) across sources as conflicting duplicates, which would
    # quarantine BOTH sides of every shared key. The official feed is the
    # exchange's own data and supersedes archive rows on shared keys;
    # exception-ledger rows are dispute records and are always kept.
    # Superseded archive rows remain in the candidate CSVs and their
    # agreement/diff evidence stays in official_archive_agreement_*.csv.
    official_keys = {(r["security_id"], r["trade_date"], r["price_basis"])
                     for r in candidates if r["candidate_set"] == "nepse_official"}
    kept, superseded = [], 0
    for r in candidates:
        if (r["candidate_set"] not in ("nepse_official", "exception_ledger")
                and (r["security_id"], r["trade_date"], r["price_basis"])
                in official_keys):
            superseded += 1
            continue
        kept.append(r)
    candidates = kept

    report = evaluate(candidates, ids, sources, root,
                      datetime(2026, 11, 29, 12, tzinfo=timezone.utc), evidence, cross_source)

    rel = lambda p: p.relative_to(root).as_posix()
    # Per-set assignment files carry the per-record detail; the tiers JSON
    # stays aggregate-only so it remains small enough to commit.
    by_set = {}
    for r, rec in zip(candidates, report["records"]):
        by_set.setdefault(r["candidate_set"], []).append((r, rec))
    assign_paths = []
    ato_classes = _ato_classifications(root, stamp)
    ato_counts = {}
    for cand_set in sorted(by_set):
        assign_path = out / f"admission_tier_assignments_{cand_set}_{stamp}.csv"
        with assign_path.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(ASSIGN_FIELDS)
            for r, rec in by_set[cand_set]:
                # ATO classifications describe the exception ledger's
                # disputed open values; annotating other sources' rows on
                # the same key would misattribute the anomaly.
                ato = (ato_classes.get((r["symbol"], r["trade_date"]), "")
                       if r["candidate_set"] == "exception_ledger" else "")
                if ato:
                    ato_counts[ato] = ato_counts.get(ato, 0) + 1
                w.writerow([r["candidate_set"], r["symbol"], r["trade_date"],
                            r["security_id"], r["price_basis"], rec["tier"],
                            "|".join(rec["reasons"]), ato])
        assign_paths.append(assign_path)

    report_public = {k: report[k] for k in ("reviewed", "admitted", "tiers")}
    report_public["record_detail"] = (
        "per-record tier+reasons live in admission_tier_assignments_<set>_<stamp>.csv; "
        "every record keeps status HOLD and price_basis is carried per row")
    full = {
        "as_of": "2026-11-29T12:00:00+00:00",
        "candidates": [rel(p) for p in cand_paths],
        "evidence_manifest": rel(out / f"admission_evidence_manifest_{stamp}.json"),
        "cross_source_keys": len(cross_source),
        "official_superseded_archive_rows": superseded,
        "unjoined_repeats_inventory": not evidence["repeats"],
        "ato_field_classifications": ato_counts,
        "report": report_public,
    }
    tiers_path = out / f"exception_admission_tiers_{stamp}.json"
    tiers_path.write_text(json.dumps(full, indent=2) + "\n")

    summary = {
        "as_of": "2026-11-29T12:00:00+00:00",
        "candidates": [{"path": rel(p), "sha256": _sha(p)} for p in cand_paths],
        "evidence_manifest": rel(out / f"admission_evidence_manifest_{stamp}.json"),
        "cross_source_keys": len(cross_source),
        "official_superseded_archive_rows": superseded,
        "unjoined_repeats_inventory": not evidence["repeats"],
        "tiers_report": rel(tiers_path),
        "tiers_report_sha256": _sha(tiers_path),
        "assignments": [{"path": rel(p), "sha256": _sha(p)} for p in assign_paths],
        "reviewed": report["reviewed"], "admitted": report["admitted"], "tiers": report["tiers"],
    }
    path = out / f"admission_tier_summary_{stamp}.json"
    path.write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    p.add_argument("--out-dir", default="evidence")
    a = p.parse_args()
    out = run(a.root, a.stamp, a.out_dir)
    print(json.dumps({"reviewed": out["reviewed"], "admitted": out["admitted"], "tiers": out["tiers"]}, indent=2))
    print("wrote", out["tiers_report"], "and", f"{a.out_dir}/admission_tier_summary_{a.stamp}.json")


if __name__ == "__main__":
    main()
