#!/usr/bin/env python3
"""AGENT 10 L5 — correction impact analysis (N34), research-only.

For every STAGED_PENDING_APPROVAL correction in ledger v5, computes
before/after indicator deltas. BEFORE = chukul_ohlcv research series
with each corrected field set to the ledger's ORIGINAL (erroneous)
value; AFTER = same series with the field set to the PROPOSED (verified
replacement) value. Deltas therefore isolate exactly what admitting
the correction would change. These are SIMULATIONS: nothing is
admitted, no canonical data is modified, frozen scoring
weights/methodology are untouched.

Verified basis note: the chukul research feed already carries many of
the corrected values, so BEFORE deliberately re-introduces the
original erroneous values to measure the correction's effect.

Per affected (symbol, trade_date) candle group:
  * OHLC geometry validity before vs after
  * close MA-20 delta at horizons +0/+1/+5/+20/+60 sessions
  * volume MA-20 delta
  * 5d / 20d close-return deltas (relative-strength leg; the market
    leg is unchanged by single-symbol corrections)
  * structural flags for downstream families (Wyckoff/VSA,
    SMC structure, sector/market breadth, broker footprint, scanner
    signals, backtests) — AFFECTED/NOT_COMPUTABLE honestly.

Evidence:
  evidence/agent10_l5_correction_impact_2026-12-03.json
  evidence/agent10_l5_correction_impact_2026-12-03.csv
"""
from __future__ import annotations

import csv
import glob
import json
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
OUT_J = EVID / f"agent10_l5_correction_impact_{STAMP}.json"
OUT_C = EVID / f"agent10_l5_correction_impact_{STAMP}.csv"
LEDGER = EVID / "agent10_correction_request_ledger_v5_2026-12-03.csv"
CHUKUL = ROOT / "data/staging/chukul_ohlcv_2015_2026"
HORIZONS = (0, 1, 5, 20, 60)
FIELDS = ("open", "high", "low", "close", "volume")
MA_N = 20


def dec(v):
    try:
        d = Decimal(str(v).strip())
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError, AttributeError):
        return None


def geometry_valid(o, h, l, c):
    vals = [dec(x) for x in (o, h, l, c)]
    if any(v is None for v in vals):
        return None
    o, h, l, c = vals
    return bool(h >= l and h >= max(o, c) and l <= min(o, c)
                and min(o, h, l, c) > 0)


def load_series(needed):
    series = defaultdict(list)
    for fp in sorted(glob.glob(str(CHUKUL / "*.csv"))):
        with open(fp, newline="") as f:
            for r in csv.DictReader(f):
                if r["symbol"] in needed:
                    series[r["symbol"]].append({
                        "date": r["trade_date"], "open": r["open"],
                        "high": r["high"], "low": r["low"],
                        "close": r["close"], "volume": r["volume"]})
    for sym in series:
        series[sym].sort(key=lambda r: r["date"])
    return series


def series_value(rows, i, field, overrides):
    """value of `field` at index i; overrides maps idx->row-dict."""
    if i in overrides:
        return dec(overrides[i][field])
    return dec(rows[i][field])


def window_mean(rows, j, field, overrides, n=MA_N):
    vals = []
    for k in range(max(0, j - n + 1), j + 1):
        v = series_value(rows, k, field, overrides)
        if v is not None:
            vals.append(v)
    return sum(vals) / len(vals) if vals else None


def point_value(rows, i, field, overrides):
    return series_value(rows, i, field, overrides)


def ret(rows, j, span, field, overrides):
    a = point_value(rows, j, field, overrides)
    b = point_value(rows, j - span, field, overrides)
    if a is None or b is None or b <= 0:
        return None
    return float(a / b - 1)


def main():
    ledger = list(csv.DictReader(LEDGER.open()))
    staged = [r for r in ledger
              if r["evidence_completeness"] == "REVIEW_READY"]
    groups = defaultdict(dict)   # (sym,date) -> field -> (orig, prop)
    for r in staged:
        k = (r["symbol"], r["trade_date"])
        groups[k][r["affected_field"]] = (r["original_value"],
                                          r["proposed_value"])
    needed = {k[0] for k in groups}
    print(f"loading chukul series for {len(needed)} symbols...",
          file=sys.stderr)
    series = load_series(needed)

    out_rows = []
    summary = defaultdict(int)
    for (sym, date), props in sorted(groups.items()):
        rows = series.get(sym)
        rec = {"symbol": sym, "trade_date": date,
               "fields": sorted(props), "n_fields": len(props)}
        if not rows:
            rec["status"] = "MISSING_BASE_SERIES"
            out_rows.append(rec); summary["missing_base_series"] += 1
            continue
        idx = {r["date"]: i for i, r in enumerate(rows)}
        i = idx.get(date)
        if i is None:
            rec["status"] = "MISSING_BASE_ROW"
            out_rows.append(rec); summary["missing_base_row"] += 1
            continue
        rec["status"] = "COMPUTED"

        # before/after override rows at index i
        before = dict(rows[i]); after = dict(rows[i])
        for f, (ov, pv) in props.items():
            if f in FIELDS:
                dv, dp = dec(ov), dec(pv)
                if dv is not None:
                    before[f] = str(dv)
                if dp is not None:
                    after[f] = str(dp)
        bo, ao = {i: before}, {i: after}

        rec["geometry_before"] = geometry_valid(
            before["open"], before["high"], before["low"],
            before["close"])
        rec["geometry_after"] = geometry_valid(
            after["open"], after["high"], after["low"], after["close"])
        gb, ga = rec["geometry_before"], rec["geometry_after"]
        summary["geometry_fixed" if (gb is False and ga is True)
                else "geometry_broken" if (gb is True and ga is False)
                else "geometry_unchanged" if gb == ga
                else "geometry_unknown"] += 1

        deltas = {}
        for h in HORIZONS:
            j = i + h
            if j >= len(rows):
                continue
            mb = window_mean(rows, j, "close", bo)
            ma = window_mean(rows, j, "close", ao)
            if mb is not None and ma is not None:
                deltas[f"h{h}_close_ma{MA_N}_delta"] = float(ma - mb)
            vb = window_mean(rows, j, "volume", bo)
            va = window_mean(rows, j, "volume", ao)
            if vb is not None and va is not None:
                deltas[f"h{h}_volume_ma{MA_N}_delta"] = float(va - vb)
            for span, tag in ((5, "ret5"), (20, "ret20")):
                rb = ret(rows, j, span, "close", bo)
                ra = ret(rows, j, span, "close", ao)
                if rb is not None and ra is not None:
                    deltas[f"h{h}_{tag}_delta"] = ra - rb
        rec["indicator_deltas"] = deltas
        rec["any_indicator_delta"] = any(
            abs(v) > 1e-12 for v in deltas.values())
        if rec["any_indicator_delta"]:
            summary["indicators_affected"] += 1
        rec["downstream"] = {
            "wyckoff_vsa": ("AFFECTED" if any(
                f in props for f in ("volume", "close"))
                else "NOT_AFFECTED"),
            "smc_structure": ("AFFECTED" if any(
                f in props for f in ("open", "high", "low", "close"))
                else "NOT_AFFECTED"),
            "sector_market_breadth": "AFFECTED",
            "broker_footprint": "NOT_COMPUTABLE_FROM_OHLCV",
            "scanner_signals": "NOT_COMPUTABLE_FROM_OHLCV",
            "historical_backtests": "NOT_COMPUTABLE_FROM_OHLCV",
        }
        out_rows.append(rec)

    report = {
        "artifact": f"agent10_l5_correction_impact_{STAMP}",
        "basis": ("research simulation: BEFORE = chukul series with "
                  "original erroneous values, AFTER = proposed "
                  "verified values; NOT canonical admission; frozen "
                  "methodology untouched"),
        "staged_corrections": len(staged),
        "affected_candles": len(groups),
        "affected_symbols": len(needed),
        "summary": dict(summary),
        "per_candle": out_rows,
        "admitted_records": 0,
        "research_only": True,
    }
    OUT_J.write_text(json.dumps(report, indent=1) + "\n")
    fields = ["symbol", "trade_date", "fields", "n_fields", "status",
              "geometry_before", "geometry_after", "any_indicator_delta"]
    with OUT_C.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in out_rows:
            w.writerow({k: r.get(k) for k in fields})
    print(json.dumps({k: report[k] for k in
                      ("staged_corrections", "affected_candles",
                       "affected_symbols", "summary")}, indent=1))
    print("wrote", OUT_J, "and", OUT_C)


if __name__ == "__main__":
    main()
