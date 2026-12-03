#!/usr/bin/env python3
"""AGENT 10 — C01 impact-inventory reconciliation.

Reconciles the three populations and publishes impact results for the
1,397 STAGED_PENDING_APPROVAL records ONLY (the 21
REJECT_INVALID_GEOMETRY records are excluded — they are invalid-
geometry experiments, not authorized candidates).

Reconciliation:
  REVIEW_READY (evidence-complete)      = 1,418
    = STAGED_PENDING_APPROVAL           = 1,397
    + REJECT_INVALID_GEOMETRY           =   21
  INCOMPLETE_EVIDENCE                   =    65
  REFERENCE_ONLY_PRE2015                =     6
  total ledger                          = 1,489

The 21 excluded keys are listed explicitly with their rejection
reason (ORIGINAL_CANDLE_INVALID — violation exists in the original
exception-ledger candle, not introduced by the replacement).

Impact deltas are recomputed per candle using ONLY staged fields
(before = original erroneous values, after = proposed verified
values) — identical methodology to agent10_l5_impact_analysis.

Evidence:
  evidence/agent10_l5_impact_staged_2026-12-03.json
  evidence/agent10_l5_impact_staged_2026-12-03.csv
  evidence/agent10_l5_impact_reconciliation_2026-12-03.json
"""
from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent10_downstream_consumer_v3 as C  # noqa: E402
import agent10_l5_impact_analysis as I  # noqa: E402

EVID = ROOT / "evidence"
STAMP = "2026-12-03"
LEDGER = EVID / "agent10_correction_request_ledger_v5_2026-12-03.csv"
GEOM = EVID / "agent10_invalid_geometry_dispositions_2026-12-03.csv"
OUT_J = EVID / f"agent10_l5_impact_staged_{STAMP}.json"
OUT_C = EVID / f"agent10_l5_impact_staged_{STAMP}.csv"
OUT_R = EVID / f"agent10_l5_impact_reconciliation_{STAMP}.json"
HORIZONS = I.HORIZONS
FIELDS = I.FIELDS


def main():
    ledger = list(csv.DictReader(LEDGER.open()))
    candles = C.original_candles()
    disp, stats, _ = C.evaluate(ledger, candles)

    staged = [r for r in ledger
              if disp.get((r["symbol"], r["trade_date"],
                           r["affected_field"]))
              == "STAGED_PENDING_APPROVAL"]
    geom_rows = list(csv.DictReader(GEOM.open()))
    geom_keys = {(r["symbol"], r["trade_date"], r["affected_field"])
                 for r in geom_rows}

    # exact reconciliation proof
    review_ready = [r for r in ledger
                    if r["evidence_completeness"] == "REVIEW_READY"]
    rr_keys = {(r["symbol"], r["trade_date"], r["affected_field"])
               for r in review_ready}
    st_keys = {(r["symbol"], r["trade_date"], r["affected_field"])
               for r in staged}
    recon = {
        "review_ready": len(review_ready),
        "staged_pending_approval": len(staged),
        "reject_invalid_geometry": len(geom_rows),
        "incomplete_evidence": sum(
            1 for r in ledger
            if r["evidence_completeness"] == "INCOMPLETE_EVIDENCE"),
        "reference_only_pre2015": sum(
            1 for r in ledger
            if r["evidence_completeness"] == "REFERENCE_ONLY_PRE2015"),
        "identity": ("REVIEW_READY keys == staged keys + geometry "
                     "rejected keys (exact set equality)"),
        "staged_eq_rr_minus_geom":
            st_keys == rr_keys - geom_keys,
        "geom_subset_of_review_ready": geom_keys <= rr_keys,
        "disjoint_staged_geom": not (st_keys & geom_keys),
        "excluded_keys": [
            {"symbol": r["symbol"], "trade_date": r["trade_date"],
             "affected_field": r["affected_field"],
             "violation_cause": r["violation_cause"],
             "disposition": r["disposition"]}
            for r in geom_rows],
    }
    OUT_R.write_text(json.dumps(
        {"artifact": f"agent10_l5_impact_reconciliation_{STAMP}",
         **recon, "admitted_records": 0, "research_only": True},
        indent=1) + "\n")

    # staged-only impact (same methodology as N34 tool)
    groups = defaultdict(dict)
    for r in staged:
        groups[(r["symbol"], r["trade_date"])][r["affected_field"]] = \
            (r["original_value"], r["proposed_value"])
    needed = {k[0] for k in groups}
    print(f"loading chukul series for {len(needed)} symbols...",
          file=sys.stderr)
    series = I.load_series(needed)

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
        before = dict(rows[i]); after = dict(rows[i])
        for f, (ov, pv) in props.items():
            if f in FIELDS:
                dv, dp = I.dec(ov), I.dec(pv)
                if dv is not None:
                    before[f] = str(dv)
                if dp is not None:
                    after[f] = str(dp)
        bo, ao = {i: before}, {i: after}
        rec["geometry_before"] = I.geometry_valid(
            before["open"], before["high"], before["low"],
            before["close"])
        rec["geometry_after"] = I.geometry_valid(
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
            mb = I.window_mean(rows, j, "close", bo)
            ma = I.window_mean(rows, j, "close", ao)
            if mb is not None and ma is not None:
                deltas[f"h{h}_close_ma20_delta"] = float(ma - mb)
            vb = I.window_mean(rows, j, "volume", bo)
            va = I.window_mean(rows, j, "volume", ao)
            if vb is not None and va is not None:
                deltas[f"h{h}_volume_ma20_delta"] = float(va - vb)
            for span, tag in ((5, "ret5"), (20, "ret20")):
                rb = I.ret(rows, j, span, "close", bo)
                ra = I.ret(rows, j, span, "close", ao)
                if rb is not None and ra is not None:
                    deltas[f"h{h}_{tag}_delta"] = ra - rb
        rec["indicator_deltas"] = deltas
        rec["any_indicator_delta"] = any(
            abs(v) > 1e-12 for v in deltas.values())
        if rec["any_indicator_delta"]:
            summary["indicators_affected"] += 1
        rec["downstream"] = {
            "wyckoff_vsa": "AFFECTED" if any(
                f in props for f in ("volume", "close"))
                else "NOT_AFFECTED",
            "smc_structure": "AFFECTED" if any(
                f in props for f in ("open", "high", "low", "close"))
                else "NOT_AFFECTED",
            "sector_market_breadth": "AFFECTED",
            "broker_footprint": "NOT_COMPUTABLE_FROM_OHLCV",
            "scanner_signals": "NOT_COMPUTABLE_FROM_OHLCV",
            "historical_backtests": "NOT_COMPUTABLE_FROM_OHLCV",
        }
        out_rows.append(rec)

    report = {
        "artifact": f"agent10_l5_impact_staged_{STAMP}",
        "scope": "STAGED_PENDING_APPROVAL records only (1,397); "
                 "21 REJECT_INVALID_GEOMETRY excluded",
        "basis": ("BEFORE = chukul series with original erroneous "
                  "values, AFTER = proposed verified values; research "
                  "simulation, NOT canonical admission"),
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
    print("recon:", json.dumps({k: v for k, v in recon.items()
                                if not isinstance(v, list)}, indent=1))


if __name__ == "__main__":
    main()
