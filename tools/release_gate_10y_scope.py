"""Scope the release-gate view to the required ~10-year window.

Scope decision (2026-11-29): only the last 5-10 years of history is
required; daily single-session increments continue going forward. This
tool recomputes tier counts over admission_tier_assignments_* rows with
trade_date >= WINDOW_START and emits a companion scope artifact. It does
not modify the gate request or admit anything.
"""
import argparse
import csv
import glob
import hashlib
import json
from collections import Counter
from pathlib import Path

WINDOW_START = "2016-11-29"


def run(root, stamp):
    root = Path(root)
    ev = root / "evidence"
    tiers = Counter()
    per_set = Counter()
    total = 0
    for path in sorted(ev.glob(f"admission_tier_assignments_*_{stamp}.csv")):
        cand_set = path.name[len("admission_tier_assignments_"):
                             -len(f"_{stamp}.csv")]
        with path.open(newline="") as f:
            for r in csv.DictReader(f):
                if r["trade_date"] < WINDOW_START:
                    continue
                total += 1
                tiers[r["tier"]] += 1
                per_set[(cand_set, r["tier"])] += 1

    out = {
        "kind": "release_gate_10y_scope", "stamp": stamp,
        "window_start": WINDOW_START,
        "rationale": "Scope decision: 5-10 years of history required; "
                     "daily increments going forward. Pre-window rows "
                     "remain tiered evidence but are out of gate scope.",
        "records_in_scope": total,
        "tier_counts": dict(tiers.most_common()),
        "per_candidate_set": {
            f"{s}|{t}": n for (s, t), n in sorted(per_set.items())},
        "admitted_records": 0,
        "note": "Scope view only; the release gate request and its "
                "approval semantics are unchanged.",
    }
    out_path = ev / f"release_gate_scope_10y_{stamp}.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n")
    return {"path": out_path.name,
            "sha256": hashlib.sha256(out_path.read_bytes()).hexdigest(),
            "records_in_scope": total, "tier_counts": out["tier_counts"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
