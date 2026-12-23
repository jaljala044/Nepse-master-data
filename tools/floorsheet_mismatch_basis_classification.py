"""Classify residual kaggle-floorsheet vs archive OHLCV mismatches.

Reads evidence/kaggle_floorsheet_ohlcv_reconciliation_*.csv (one row per
symbol/date/src where HLC did not match exactly) and classifies each
mismatch as price-basis (archive carries adjusted prices -> consistent
close ratio within a symbol) vs genuine anomaly, using the row's
volume-match flag as session-identity corroboration.

Review-only; no admission effect.
"""
import csv
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MISMATCH_CSV = sorted(
    (ROOT / "evidence").glob(
        "kaggle_floorsheet_ohlcv_reconciliation_*.csv"))[-1]
OUT_JSON = ROOT / "evidence" / "floorsheet_mismatch_basis_2026-11-29.json"
OUT_CSV = ROOT / "evidence" / "floorsheet_mismatch_basis_2026-11-29.csv"

CV_THRESHOLD = 0.02
MIN_GROUP = 5
CLUSTER_COVER = 0.80


def _ratio(bar_c, fs_c):
    if not bar_c or not fs_c or fs_c <= 0 or bar_c <= 0:
        return None
    return bar_c / fs_c


def classify_group(rows):
    """rows: list of dicts for one (symbol, src). Return per-row verdicts."""
    ratios = []
    for r in rows:
        rt = _ratio(float(r["bar_c"]), float(r["fs_c"]))
        ratios.append(rt)
    valid = [x for x in ratios if x is not None]
    stepped = None
    if len(valid) >= MIN_GROUP:
        mean = sum(valid) / len(valid)
        var = sum((x - mean) ** 2 for x in valid) / len(valid)
        cv = math.sqrt(var) / mean if mean else 1.0
        if cv < CV_THRESHOLD:
            stepped = "CONSTANT"
        else:
            # cluster ratios rounded to 3 decimals
            buckets = defaultdict(int)
            for x in valid:
                buckets[round(x, 3)] += 1
            top = sorted(buckets.values(), reverse=True)
            cover = sum(top[:3]) / len(valid)
            if cover >= CLUSTER_COVER and len(buckets) <= max(3, len(valid) // 4):
                stepped = "STEPPED"
    out = []
    for r, rt in zip(rows, ratios):
        vol_ok = r["vol_match"] == "1"
        if not vol_ok:
            verdict = "SESSION_UNCONFIRMED"
        elif stepped == "CONSTANT":
            verdict = "PRICE_BASIS_CONSTANT_RATIO"
        elif stepped == "STEPPED":
            verdict = "PRICE_BASIS_STEPPED_RATIO"
        elif rt is None:
            verdict = "NONPOSITIVE_PRICE"
        else:
            verdict = "GENUINE_ANOMALY"
        out.append((r, rt, verdict))
    return out


def main():
    groups = defaultdict(list)
    with open(MISMATCH_CSV, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            groups[(r["symbol"], r["src"])].append(r)

    verdicts = defaultdict(int)
    per_symbol = defaultdict(lambda: defaultdict(int))
    out_rows = []
    for (sym, src), rows in groups.items():
        rows.sort(key=lambda r: r["date"])
        for r, rt, verdict in classify_group(rows):
            verdicts[verdict] += 1
            per_symbol[sym][verdict] += 1
            out_rows.append({
                "symbol": sym, "date": r["date"], "src": src,
                "fs_c": r["fs_c"], "bar_c": r["bar_c"],
                "close_ratio": round(rt, 6) if rt else "",
                "vol_match": r["vol_match"], "verdict": verdict,
            })

    out_rows.sort(key=lambda r: (r["symbol"], r["src"], r["date"]))
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0]))
        w.writeheader()
        w.writerows(out_rows)

    summary = {
        "kind": "floorsheet_mismatch_basis",
        "stamp": "2026-11-29",
        "input": str(MISMATCH_CSV.relative_to(ROOT)),
        "mismatch_rows": len(out_rows),
        "verdicts": dict(verdicts),
        "symbols": len(per_symbol),
        "top_symbols": dict(sorted(
            ((s, dict(v)) for s, v in per_symbol.items()),
            key=lambda kv: -sum(kv[1].values()))[:20]),
        "note": ("PRICE_BASIS_* = volume corroborated and archive/fs "
                 "close ratio stable or stepped within the symbol "
                 "(adjusted-price hypothesis). GENUINE_ANOMALY needs "
                 "primary OHLC evidence."),
        "admitted_records": 0,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({"verdicts": verdicts, "symbols": len(per_symbol),
                      "rows": len(out_rows)}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
