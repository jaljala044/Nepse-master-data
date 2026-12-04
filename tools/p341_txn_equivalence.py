#!/usr/bin/env python3
"""P341 — transaction equivalence adjudication.

Applies T25-style rounding-exception pairing to the 195 five-field
EXACT_EQUIVALENT dates plus attempts the 5 DIFFERS and 8 PARSE_ERROR
dates. Six-field exact first, then five-field residuals classified
ROUNDING_EXCEPTION when |amount diff| < 1.0 and a side's amount equals
round(qty*rate, 2dp). Never assumes every amount difference is
rounding — residual pairs stay UNMATCHED.

Research-only: admitted_records=0.
"""
import argparse
import csv
import gzip
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-03"
OUT = EV / f"p341_rounding_adjudication_{STAMP}.csv"
OUT2 = None
SUM = EV / f"p341_rounding_adjudication_{STAMP}.json"
def _arch():
    import os
    return Path(os.environ.get(
        "NEPSE_ARCHIVE_ROOT",
        "/Users/mac/Desktop/Nepse Elite V3.01/"
        "Nepse-master-data")) / "data/staging"

sys.path.insert(0, str(ROOT / "tools"))
import p322_broker_intelligence_hardening as p322  # noqa: E402


def D(s):
    try:
        return Decimal(str(s).strip())
    except Exception:
        return None


def norm_rows(src, fp):
    """Yield dicts with Decimal fields."""
    if src == "hf":
        with gzip.open(fp, "rt", newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                yield {"symbol": (r.get("stock_symbol") or "").strip(),
                       "buyer": p322._norm_code(r.get("buyer")),
                       "seller": p322._norm_code(r.get("seller")),
                       "quantity": D(r.get("quantity")),
                       "rate": D(r.get("rate")),
                       "amount": D(r.get("amount"))}
    else:
        rows = json.loads(fp.read_text())
        if not isinstance(rows, list):
            return
        for r in rows:
            if isinstance(r, dict):
                yield {"symbol": str(r.get("symbol") or "").strip(),
                       "buyer": p322._norm_code(r.get("buyer")),
                       "seller": p322._norm_code(r.get("seller")),
                       "quantity": D(r.get("quantity")),
                       "rate": D(r.get("rate")),
                       "amount": D(r.get("amount"))}


def k6(r):
    return (r["symbol"], r["buyer"], r["seller"],
            r["quantity"], r["rate"], r["amount"])


def k5(r):
    return (r["symbol"], r["buyer"], r["seller"],
            r["quantity"], r["rate"])


def is_rounding(hf_r, ch_r):
    """T25 rule: five fields equal, |amount diff| < 1.0, and at least
    one side's amount == round(qty*rate, 2dp) (or diff == 0)."""
    if k5(hf_r) != k5(ch_r):
        return False
    if None in (hf_r["amount"], ch_r["amount"], hf_r["quantity"],
                hf_r["rate"]):
        return False
    try:
        diff = abs(hf_r["amount"] - ch_r["amount"])
    except Exception:
        return False
    if not (diff.is_finite() and hf_r["amount"].is_finite()
            and ch_r["amount"].is_finite()):
        return False
    if diff >= Decimal("1.0"):
        return False
    prod = (hf_r["quantity"] * hf_r["rate"]).quantize(
        Decimal("0.01"))
    return (hf_r["amount"] == prod or ch_r["amount"] == prod
            or diff == Decimal("0.00"))


def multiset_diff(hf_rows, ch_rows):
    ch_map = defaultdict(list)
    for j, r in enumerate(ch_rows):
        ch_map[k6(r)].append(j)
    ch_used = [False] * len(ch_rows)
    hf_used = [False] * len(hf_rows)
    for i, r in enumerate(hf_rows):
        k = k6(r)
        if ch_map.get(k):
            j = ch_map[k].pop(0)
            if j is not None:
                ch_used[j] = True
                hf_used[i] = True
    hf_res = [r for i, r in enumerate(hf_rows) if not hf_used[i]]
    ch_res = [r for j, r in enumerate(ch_rows) if not ch_used[j]]
    ch5 = defaultdict(list)
    for j, r in enumerate(ch_res):
        ch5[k5(r)].append(j)
    ch5used = set()
    rounding = 0
    unmatched_hf = []
    unmatched_ch_idx = set()
    for r in hf_res:
        k = k5(r)
        cand = None
        while ch5.get(k):
            j = ch5[k].pop(0)
            if j not in ch5used:
                cand = j
                break
        if cand is None:
            unmatched_hf.append(r)
            continue
        ch5used.add(cand)
        cr = ch_res[cand]
        if is_rounding(r, cr):
            rounding += 1
        else:
            unmatched_hf.append(r)
            unmatched_ch_idx.add(cand)
    for j in range(len(ch_res)):
        if j not in ch5used:
            unmatched_ch_idx.add(j)
    return {"exact_pairs": sum(hf_used),
            "rounding_pairs": rounding,
            "unmatched_hf": len(unmatched_hf),
            "unmatched_chukul": len(unmatched_ch_idx)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", default=None,
                    help="comma list")
    ap.add_argument("--dates-file", default=None,
                    help="file with one date per line")
    ap.add_argument("--out-suffix", default="")
    args = ap.parse_args()
    if args.dates_file:
        want = {l.strip() for l in
                open(args.dates_file) if l.strip()}
        rows = [{"trade_date": d, "hf_chukul": "DUAL_SOURCE_AUDIT"}
                for d in sorted(want)]
    else:
        eq = EV / f"p334_tuple_equivalence_5field_{STAMP}.csv"
        rows = list(csv.DictReader(eq.open(newline="")))
        if args.dates:
            want = set(args.dates.split(","))
            rows = [r for r in rows if r["trade_date"] in want]
    out_rows = []
    totals = Counter()
    for idx, r in enumerate(rows):
        d = r["trade_date"]
        arch = _arch()
        hf_p = arch / "hf_floorsheet" / f"{d}.csv.gz"
        ch_p = arch / "chukul_floorsheet/bydate" / f"{d}.json"
        rec = {"trade_date": d, "prior_5field": r["hf_chukul"]}
        try:
            hf_rows = list(norm_rows("hf", hf_p)) if hf_p.is_file() \
                else []
        except Exception as e:
            rec.update(status="HF_PARSE_ERROR", detail=str(e)[:100])
            out_rows.append(rec)
            totals["HF_PARSE_ERROR"] += 1
            continue
        try:
            ch_rows = list(norm_rows("chukul", ch_p)) \
                if ch_p.is_file() else []
        except Exception as e:
            rec.update(status="CHUKUL_PARSE_ERROR",
                       detail=str(e)[:100], hf_rows=len(hf_rows))
            out_rows.append(rec)
            totals["CHUKUL_PARSE_ERROR"] += 1
            continue
        if not hf_rows or not ch_rows:
            rec.update(status="MISSING_SOURCE",
                       hf_rows=len(hf_rows), chukul_rows=len(ch_rows))
            out_rows.append(rec)
            totals["MISSING_SOURCE"] += 1
            continue
        res = multiset_diff(hf_rows, ch_rows)
        status = ("EXACT_EQUIVALENT" if res["unmatched_hf"] == 0
                  and res["unmatched_chukul"] == 0
                  and res["rounding_pairs"] == 0 else
                  "ROUNDING_EQUIVALENT" if res["unmatched_hf"] == 0
                  and res["unmatched_chukul"] == 0 else
                  "PARTIAL_DIFF")
        rec.update(res, status=status,
                   hf_rows=len(hf_rows), chukul_rows=len(ch_rows))
        out_rows.append(rec)
        totals[status] += 1
        if (idx + 1) % 20 == 0:
            print(f"p341 {idx + 1}/{len(rows)}", flush=True)
    out_path = (EV / f"p341_dual_source_adjudication_{STAMP}.csv"
                if args.dates_file else OUT)
    sum_path = (EV / f"p341_dual_source_adjudication_{STAMP}.json"
                if args.dates_file else SUM)
    with out_path.open("w", newline="") as f:
        fns = sorted({k for r_ in out_rows for k in r_})
        w = csv.DictWriter(f, fieldnames=fns, extrasaction="ignore")
        w.writeheader()
        w.writerows(out_rows)
    summ = {"artifact": "p341_rounding_adjudication",
            "generated_utc": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc).isoformat(
                    timespec="seconds"),
            "methodology": ("T25-style: six-field exact multiset, "
                            "then five-field residuals paired as "
                            "ROUNDING_EXCEPTION iff |amount diff|<1.0 "
                            "and a side amount==round(qty*rate,2dp)"),
            "dates": len(out_rows), "status_counts": dict(totals),
            "admitted_records": 0, "production_activation": False}
    sum_path.write_text(json.dumps(summ, indent=1))
    print(json.dumps(summ["status_counts"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
