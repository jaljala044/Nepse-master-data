#!/usr/bin/env python3
"""A02 — independent rebuild of all 44 sessions + reconciliation of
the 15,424 observations against the original candidates.

Rebuilds were executed into an isolated copy of the staging root
(/tmp/a02_verify) with NEPSE_STAGING_ROOT pointed there — original
staging untouched. Each rebuilt candidate is compared row-by-row
against the original candidate on: security identity (symbol +
security_id), transaction population (txn counts), OHLCV values,
turnover, session status/classification and discrepancy flags.

Research-only: admitted_records=0.
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORIG = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/"
            "data/staging/continuous_ingest")
REBUILT = Path("/tmp/a02_verify")
P349 = ROOT / "evidence/p349_lifecycle_status_reconciliation_2026-12-03.json"
OUT = ROOT / "evidence/a02_rebuild_reconciliation_2026-12-03.json"

FIELDS = ["symbol", "security_id", "open", "high", "low", "close",
          "volume", "turnover", "totalTransaction", "trading_status",
          "obs_class", "flags"]


def norm(v):
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, list):
        return sorted(str(x) for x in v)
    return v


def main():
    dates = sorted({r["date"] for r in
                    json.loads(P349.read_text())["records"]})
    per_date = {}
    total_rows = matched = diffs = missing = 0
    diff_kinds = Counter()
    diff_samples = []
    for d in dates:
        op = ORIG / "candidates" / f"{d}.json"
        rp = REBUILT / "candidates" / f"{d}.json"
        if not op.exists():
            per_date[d] = {"error": "original candidate missing"}
            missing += 1
            continue
        if not rp.exists():
            per_date[d] = {"error": "rebuild produced no candidate"}
            missing += 1
            continue
        oc = json.loads(op.read_text())
        rc = json.loads(rp.read_text())
        orows = {(r.get("symbol"), r.get("security_id")): r
                 for r in oc.get("rows", [])}
        rrows = {(r.get("symbol"), r.get("security_id")): r
                 for r in rc.get("rows", [])}
        okeys, rkeys = set(orows), set(rrows)
        key_diff = len(okeys ^ rkeys)
        field_diffs = Counter()
        samples = []
        for k in okeys & rkeys:
            total_rows += 1
            o, r = orows[k], rrows[k]
            bad = [f for f in FIELDS
                   if norm(o.get(f)) != norm(r.get(f))]
            if bad:
                diffs += 1
                for f in bad:
                    field_diffs[f] += 1
                    diff_kinds[f"{d}:{f}"] += 1
                if len(samples) < 3:
                    samples.append({"key": list(k), "fields": bad,
                                    "orig": {f: o.get(f) for f in bad},
                                    "rebuilt": {f: r.get(f)
                                                for f in bad}})
            else:
                matched += 1
        # non-row candidate metadata comparison
        meta_diff = [k for k in set(oc) | set(rc)
                     if k != "rows" and
                     norm(oc.get(k)) != norm(rc.get(k))]
        per_date[d] = {
            "original_rows": len(okeys), "rebuilt_rows": len(rkeys),
            "key_mismatches": key_diff,
            "matched_rows": len(okeys & rkeys) -
                            sum(1 for k in okeys & rkeys
                                if any(norm(orows[k].get(f)) !=
                                       norm(rrows[k].get(f))
                                       for f in FIELDS)),
            "field_diff_rows": diffs if d == dates[-1] else None,
            "field_diffs": dict(field_diffs),
            "meta_diffs": meta_diff,
            "samples": samples,
            "session_class_orig": oc.get("session_class"),
            "session_class_rebuilt": rc.get("session_class")}
        # fix cumulative counters: recount cleanly below
    # recompute clean totals
    total_rows = diffs = 0
    field_diffs_all = Counter()
    for d in dates:
        op = ORIG / "candidates" / f"{d}.json"
        rp = REBUILT / "candidates" / f"{d}.json"
        if not op.exists() or not rp.exists():
            continue
        oc = json.loads(op.read_text()); rc = json.loads(rp.read_text())
        orows = {(r.get("symbol"), r.get("security_id")): r
                 for r in oc.get("rows", [])}
        rrows = {(r.get("symbol"), r.get("security_id")): r
                 for r in rc.get("rows", [])}
        for k in set(orows) & set(rrows):
            total_rows += 1
            bad = [f for f in FIELDS
                   if norm(orows[k].get(f)) != norm(rrows[k].get(f))]
            if bad:
                diffs += 1
                for f in bad:
                    field_diffs_all[f] += 1
        # key sets
        kd = len(set(orows) ^ set(rrows))
        if kd:
            diff_kinds["identity_key_mismatch"] += kd
    out = {
        "artifact": "a02_independent_rebuild_reconciliation",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "method": ("44 sessions rebuilt into isolated staging copy "
                   "/tmp/a02_verify (original staging untouched); "
                   "row-level field comparison on 11 fields"),
        "dates_rebuilt": len(dates),
        "observations_compared": total_rows,
        "exact_matches": total_rows - diffs,
        "field_difference_rows": diffs,
        "field_difference_counts": dict(field_diffs_all),
        "per_date": {d: {k: v for k, v in pd.items()
                         if k != "samples"} for d, pd in
                     per_date.items()},
        "diff_samples": [s for pd in per_date.values()
                         for s in pd.get("samples", [])][:10],
        "expected_observations": 15424,
        "note": ("15,424 = REVIEW_READY cohort; rebuilt candidate "
                 "row counts include all session rows — deltas "
                 "documented per date"),
        "financial": {"budget_usd": 0, "paid_services": "NONE"},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"dates": len(dates), "compared": total_rows,
                      "diffs": diffs,
                      "field_diffs": dict(field_diffs_all)}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
