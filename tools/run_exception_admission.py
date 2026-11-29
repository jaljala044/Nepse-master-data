"""Dry-run tier classification of the OHLCV exception keys.

Runs master_admission.evaluate over the derived exception candidates using
the PR #469 baseline-derived evidence feeds and the three-source consensus
matrix. Research classification only: admitted stays 0, every record keeps
status HOLD, and no raw source is mutated.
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
from master_admission import evaluate, read_csv, cross_source_keys, source_bytes
import lifecycle_baseline


def run(root, stamp, out_dir="evidence"):
    root = Path(root)
    out = root / out_dir
    manifest = lifecycle_baseline.load_manifest(root / "evidence/pr469_baseline_manifest.json")
    raw = lifecycle_baseline.load_raw(root, manifest)
    lifecycle = read_csv(raw["lifecycle"])
    ids = {r["security_id"]: {"symbol": r["symbol"]} for r in lifecycle}

    sources = json.loads((out / f"exception_admission_sources_{stamp}.json").read_text())
    evidence = load(root, json.loads((out / f"admission_evidence_manifest_{stamp}.json").read_text()))
    cross_source = cross_source_keys(root / "evidence/exception_evidence_consensus_matrix_2026-11-29.csv")
    candidates = read_csv((out / f"admission_candidates_{stamp}.csv").read_bytes())

    report = evaluate(candidates, ids, sources, root,
                      datetime(2026, 11, 29, 12, tzinfo=timezone.utc), evidence, cross_source)

    rel = lambda p: p.relative_to(root).as_posix()
    full = {
        "as_of": "2026-11-29T12:00:00+00:00",
        "candidates": rel(out / f"admission_candidates_{stamp}.csv"),
        "evidence_manifest": rel(out / f"admission_evidence_manifest_{stamp}.json"),
        "cross_source_keys": len(cross_source),
        "unjoined_repeats_inventory": not evidence["repeats"],
        "report": report,
    }
    tiers_path = out / f"exception_admission_tiers_{stamp}.json"
    tiers_path.write_text(json.dumps(full, indent=2) + "\n")

    assign_path = out / f"admission_tier_assignments_{stamp}.csv"
    with assign_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["candidate_set", "symbol", "trade_date", "security_id", "tier", "reasons"])
        for r, rec in zip(candidates, report["records"]):
            w.writerow([r["candidate_set"], r["symbol"], r["trade_date"], r["security_id"], rec["tier"], "|".join(rec["reasons"])])

    summary = {
        "as_of": "2026-11-29T12:00:00+00:00",
        "candidates": rel(out / f"admission_candidates_{stamp}.csv"),
        "candidates_sha256": hashlib.sha256((out / f"admission_candidates_{stamp}.csv").read_bytes()).hexdigest(),
        "evidence_manifest": rel(out / f"admission_evidence_manifest_{stamp}.json"),
        "cross_source_keys": len(cross_source),
        "unjoined_repeats_inventory": not evidence["repeats"],
        "tiers_report": rel(tiers_path),
        "tiers_report_sha256": hashlib.sha256(tiers_path.read_bytes()).hexdigest(),
        "assignments": rel(assign_path),
        "assignments_sha256": hashlib.sha256(assign_path.read_bytes()).hexdigest(),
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
    print("wrote", out["tiers_report"], out["assignments"], "and", f"{a.out_dir}/admission_tier_summary_{a.stamp}.json")


if __name__ == "__main__":
    main()
