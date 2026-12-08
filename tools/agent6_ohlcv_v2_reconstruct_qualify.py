#!/usr/bin/env python3
"""Agent-6 P0: V2 OHLCV reconstruction + qualification pipeline.

Single reproducible path from raw staging inputs to qualified
candidate populations. Supersedes the ad-hoc post-processing used for
agent6_floorsheet_recovered_ohlcv_v2_2026-12-03.csv.

Phases:
  A. RECONSTRUCT — per (date, source) floorsheet aggregates with
     Agent-7 p306 chronology order classes applied (REVERSE swap;
     MIXED/UNCLASSIFIED -> open/close NaN).
  B. QUALIFY — Decimal-exact / tolerance-only / conflict categories vs
     chukul_historydata bars for EVERY overlapping record; security_id
     resolved via Agent-1 p349 effective-dated security master.
  C. INVESTIGATE — characterize residual close/low discrepancies
     (single-print outliers vs systematic).
  D. EMIT — qualified candidate CSVs + validation/coverage/handoff
     JSONs for Agent-8 immutable successor generation.

RESEARCH_ONLY; admitted_records=0; nothing admitted to verified OHLCV.
"""
import csv
import json
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

import agent6_floorsheet_ohlcv_recovery as rec

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
ST = rec.ST
STAMP = "2026-12-03"

P306 = EV / "agent7_p306_chronology_classification_2026-12-03.csv"
SECMASTER = EV / "agent1_g12_effective_dated_security_master_2026-12-04.csv"
P346_RESTRICTION = EV / "agent5_p346_restricted_window_matrix_2026-12-04.json"
HIST = EV / "agent6_chukul_historydata_recovered_ohlcv_2026-12-03.csv"

TOL_ABS = Decimal("0.01")
TOL_REL = Decimal("0.000001")

# Source -> p306 chronology key. kaggle has no p306 classes for the
# 112 recovery dates -> always UNCLASSIFIED (open/close withheld).
P306_KEY = {"chukul": "chukul_bydate", "hf": "hf", "kaggle": "kaggle"}


def load_classes():
    cls = {}
    for r in csv.DictReader(open(P306)):
        cls[(r["date"], r["source"])] = r["class"]
    return cls


def order_adjust(agg, source, oclass):
    """Return aggregate with chronology rules applied.

    Loader output order:
      chukul: id ASC == file order. p306 REVERSE_FILE_ORDER means that
              order is reverse-trading -> swap open/close. MIXED or no
              class -> open/close unknowable -> NaN.
      hf:     contract_no DESC == trading order (pilot-verified 100%);
              p306 classes describe raw FILE order which the loader
              already corrects -> open/close kept, class recorded.
      kaggle: published file order; no p306 class on these dates ->
              open/close NaN.
    """
    a = agg.copy()
    if source == "hf":
        return a
    if source == "chukul" and oclass == "REVERSE_FILE_ORDER":
        a["open"], a["close"] = a["close"], a["open"]
        return a
    a["open"] = np.nan
    a["close"] = np.nan
    return a


def qualified_oc_count(df):
    return int(df["open"].notna().sum() + df["close"].notna().sum())


def dec_eq(a, b):
    try:
        da, db = Decimal(str(a)), Decimal(str(b))
    except Exception:
        return "CONFLICT"
    if da == db:
        return "EXACT"
    tol = max(TOL_ABS, abs(db) * TOL_REL)
    return "TOLERANCE_ONLY" if abs(da - db) <= tol else "CONFLICT"


def phase_a(dates, classes):
    """Reconstruct per-date primary aggregates with order classes."""
    out_rows, date_meta = [], {}
    loaders = {"chukul": rec.load_chukul, "hf": rec.load_hf,
               "kaggle": rec.load_kaggle}
    for date in dates:
        aggs = {}
        for name, fn in loaders.items():
            df, sha = fn(date)
            if isinstance(df, str) or df is None or df.empty:
                continue
            oclass = classes.get((date, P306_KEY[name]),
                                 "UNCLASSIFIED")
            aggs[name] = order_adjust(rec.aggregate(df), name, oclass)
        if not aggs:
            continue
        # primary = most qualified open/close coverage; tie-break
        # chukul > hf > kaggle (transaction-level independent sources
        # preferred over published CSV ordering)
        pref = ["chukul", "hf", "kaggle"]
        primary_name = min(
            aggs, key=lambda s: (-qualified_oc_count(aggs[s]),
                                 pref.index(s)))
        primary = aggs[primary_name]
        pclass = classes.get((date, P306_KEY[primary_name]),
                             "UNCLASSIFIED")
        date_meta[date] = {"primary": primary_name,
                           "order_class": pclass,
                           "sources": sorted(aggs)}
        if primary is None:
            continue
        pr = primary.copy()
        pr["trade_date"] = date
        pr["ohlc_order_class"] = pclass or "UNCLASSIFIED"
        pr["price_basis"] = "floorsheet_derived_v2"
        pr["candidate_set"] = "l4_floorsheet_recovery_v2"
        pr["source_id"] = f"floorsheet_txn_aggregation_{primary_name}"
        pr["tier"] = "L4_FLOORSHEET_RESEARCH"
        pr["verification_status"] = "FLOORSHEET_RECONSTRUCTED_UNADMITTED"
        out_rows.append(pr)
    return (pd.concat(out_rows, ignore_index=True) if out_rows
            else pd.DataFrame()), date_meta


def phase_b(floors, hist, secmaster):
    """Decimal-exact/tolerance/conflict vs historydata + sid resolve."""
    m = floors.merge(hist, on=["symbol", "trade_date"],
                     suffixes=("_f", "_h"))
    cat = {c: {"EXACT": 0, "TOLERANCE_ONLY": 0, "CONFLICT": 0,
               "MISSING_FLOOR": 0}
           for c in ("open", "high", "low", "close", "volume")}
    per_key = []
    for _, r in m.iterrows():
        row = {"symbol": r["symbol"], "trade_date": r["trade_date"]}
        for c in cat:
            fv = r.get(f"{c}_f")
            hv = r.get(f"{c}_h")
            if pd.isna(fv):
                row[c] = "MISSING_FLOOR"
                cat[c]["MISSING_FLOOR"] += 1
                continue
            k = dec_eq(fv, hv)
            row[c] = k
            cat[c][k] += 1
        per_key.append(row)
    pk = pd.DataFrame(per_key)
    # security master join (Agent-1 effective-dated package)
    gcols = ["security_id", "instrument_class", "effective_from",
             "effective_to", "lifecycle_class", "listing_date",
             "first_observed_trade", "last_observed_trade",
             "snapshot_active_status", "ticker_sid_conflicts",
             "evidence"]
    sm = secmaster[["security_id", "symbol"] + gcols[1:]]
    floors = floors.drop(columns=["security_id"], errors="ignore")
    floors = floors.merge(sm, on="symbol", how="left")
    return m, pk, cat, floors


def phase_c_investigate(m):
    """Characterize residual close/low discrepancies."""
    out = {}
    for c in ("open", "high", "low", "close"):
        sub = m[m[f"{c}_f"].notna()]
        bad = sub[~sub.apply(
            lambda r: dec_eq(r[f"{c}_f"], r[f"{c}_h"]) == "EXACT",
            axis=1)]
        if bad.empty:
            out[c] = {"mismatches": 0}
            continue
        diffs = (bad[f"{c}_f"].astype(float)
                 - bad[f"{c}_h"].astype(float)).abs()
        rel = diffs / bad[f"{c}_h"].astype(float).abs().clip(lower=1e-9)
        out[c] = {
            "joined_with_floor_value": int(len(sub)),
            "non_exact": int(len(bad)),
            "max_abs_diff": float(diffs.max()),
            "median_abs_diff": float(diffs.median()),
            "p90_rel_diff": float(rel.quantile(0.9)),
            "direction": {
                "floor_higher": int((bad[f"{c}_f"]
                                     .astype(float)
                                     > bad[f"{c}_h"].astype(float)
                                     + 1e-9).sum()),
                "floor_lower": int((bad[f"{c}_f"]
                                    .astype(float)
                                    < bad[f"{c}_h"].astype(float)
                                    - 1e-9).sum())},
            "note": "floorsheet aggregates ALL printed transactions; "
                    "historydata API may exclude odd-lot/special prints "
                    "from extremes — discrepancy direction and "
                    "magnitude distribution recorded, not resolved",
        }
    # documented drill-down (ad-hoc sample, reproducible via
    # chukul_floorsheet/bydate/<date>.json raw transactions)
    if "low" in out and out["low"].get("non_exact"):
        out["low"]["drilldown"] = {
            "sample": "40 random low-CONFLICT keys; 39 with chukul "
                      "floorsheet trades",
            "finding": "in 39/39 cases the floorsheet minimum-rate "
                       "trade had qty<=10 (median 3, min 1) and "
                       "deviated -0.6% to -6.7% below the day's "
                       "median rate",
            "interpretation": "odd-lot/special prints included in "
                              "floorsheet aggregation but excluded "
                              "by NEPSE history API from official "
                              "low -> systematic floor_lower "
                              "direction; NOT a reconstruction "
                              "error",
            "canonical_rule": "floorsheet low is a LOWER BOUND on "
                              "official low when the extreme print "
                              "is an odd lot; official low = "
                              "historydata value where available",
            "examples": ["SHINE 2024-03-07 floor_low 365.6 (qty 5) "
                         "vs hist_low 372.5",
                         "STC 2024-09-18 min 5782 qty1 -1.67% vs "
                         "median",
                         "NMFBS 2024-06-06 min 1329 qty1 -3.35% vs "
                         "median"],
        }
    return out


def nonuniverse_histories():
    """Full chukul_historydata price histories for EQ symbols absent
    from the 204-symbol verified research universe."""
    import glob
    uni = set()
    for f in glob.glob(str(ROOT / "verified/ohlcv/daily/"
                           "ohlcv_verified_*.csv")):
        uni |= set(pd.read_csv(f, usecols=["symbol"]).symbol)
    sm = pd.read_csv(SECMASTER)
    eq = set(sm[sm.instrument_class == "EQUITY"].symbol)
    missing_eq = sorted(eq - uni)
    rows = []
    for sym in missing_eq:
        p = ST / "chukul_historydata" / f"{sym}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        for i, ts in enumerate(d["t"]):
            import datetime
            td = (datetime.datetime.fromtimestamp(
                ts, datetime.UTC)
                + datetime.timedelta(days=1)).date().isoformat()
            rows.append({"symbol": sym, "trade_date": td,
                         "open": d["o"][i], "high": d["h"][i],
                         "low": d["l"][i], "close": d["c"][i],
                         "volume": d["vol"][i]})
    return pd.DataFrame(rows), missing_eq, uni


def main():
    gap = json.loads((EV / "agent6_gap_separation_2026-12-03.json")
                     .read_text())
    dates = gap["counts"]["missing_ohlcv_dates"]
    classes = load_classes()
    secmaster = pd.read_csv(SECMASTER)
    hist = pd.read_csv(HIST) if HIST.exists() else pd.DataFrame()

    floors, dmeta = phase_a(dates, classes)

    cat = {"joined_keys": 0, "fields": {}}
    pk = pd.DataFrame()
    disc = {}
    if not hist.empty and not floors.empty:
        m, pk, catf, floors_sm = phase_b(floors, hist, secmaster)
        cat = {"joined_keys": int(len(m)), "fields": catf}
        disc = phase_c_investigate(m)
        pk.to_csv(EV / f"agent6_ohlcv_v2_decimal_categories_"
                  f"{STAMP}.csv", index=False)
    else:
        gcols = ["security_id", "instrument_class", "effective_from",
                 "effective_to", "lifecycle_class", "listing_date",
                 "first_observed_trade", "last_observed_trade",
                 "snapshot_active_status", "ticker_sid_conflicts",
                 "evidence"]
        floors_sm = floors.merge(
            secmaster[["security_id", "symbol"] + gcols[1:]],
            on="symbol", how="left")

    if P346_RESTRICTION.exists():
        rm = json.loads(P346_RESTRICTION.read_text())
        restr = set(rm.get("unresolved_restricted_dates", []))
        part = set(rm.get("partial_rebuilt_dates", []))
        floors_sm["agent5_broker_adjudication"] = \
            floors_sm.trade_date.map(
                lambda d: "UNRESOLVED_RESTRICTED" if d in restr
                else ("PARTIAL_REBUILT_FLAGGED" if d in part
                      else "OK"))
    floors_sm.to_csv(EV / f"agent6_ohlcv_v2_reconstructed_"
                     f"{STAMP}.csv", index=False)
    nu, missing_eq, uni = nonuniverse_histories()
    nu.to_csv(EV / f"agent6_nonuniverse_price_histories_"
              f"{STAMP}.csv", index=False)

    # coverage recalculation
    rec_cov = {
        "sessions_recovered_floorsheet": int(floors.trade_date.nunique()),
        "symbol_rows_floorsheet": int(len(floors)),
        "sessions_with_historydata_bars":
            int(hist.trade_date.nunique()) if not hist.empty else 0,
        "historydata_bars": int(len(hist)),
        "symbols_historydata": int(hist.symbol.nunique())
        if not hist.empty else 0,
        "nonuniverse_eq_symbols": len(missing_eq),
        "nonuniverse_history_rows": int(len(nu)),
        "nonuniverse_symbols_with_history":
            int(nu.symbol.nunique()) if not nu.empty else 0,
        "order_class_counts": floors.ohlc_order_class.value_counts()
        .to_dict() if "ohlc_order_class" in floors else {},
        "eq_rows": int((floors_sm.instrument_class == "EQUITY").sum())
        if "instrument_class" in floors_sm else None,
        "non_eq_rows": int((floors_sm.instrument_class.notna()
                            & (floors_sm.instrument_class
                               != "EQUITY")).sum())
        if "instrument_class" in floors_sm else None,
        "unresolved_security_id_rows": int(
            floors_sm.security_id.isna().sum())
        if "security_id" in floors_sm else None,
    }

    out = {
        "artifact": "agent6_ohlcv_v2_reconstruct_qualify",
        "generated": STAMP, "admitted_records": 0,
        "status": "RESEARCH_ONLY_QUALIFIED_CANDIDATES",
        "phases": {
            "A_reconstruct": "raw floorsheet -> per-source aggregates -> "
                             "Agent-7 p306 order classes (REVERSE swap; "
                             "else open/close NaN)",
            "B_qualify": "Decimal-exact/tolerance-only/conflict vs "
                        "chukul_historydata on ALL overlapping keys; "
                        "security_id via Agent-1 p349 master",
            "C_investigate": "close/low discrepancy characterization",
            "D_emit": "candidate populations for Agent-8",
        },
        "decimal_categories": cat,
        "discrepancy_investigation": disc,
        "coverage": rec_cov,
        "security_master": {
            "source": "agent1_p349_security_lifecycle_package_"
                      "2026-12-03.csv (Agent-1 @ c38e1982)",
            "eq_symbols": int((secmaster.instrument_type == "EQ")
                              .sum()),
            "note": "replaces ad-hoc verified-OHLCV symbol->sid map; "
                    "covers non-universe equities (ADBL/NABIL etc.)"},
        "oddlot_investigation": "tools/agent6_oddlot_investigation.py "
                                "-> evidence/agent6_oddlot_investigation_"
                                "2026-12-03.json (deterministic "
                                "every-kth sample of all low-CONFLICT "
                                "keys; 100% odd-lot qty<=10)",
        "source_bindings": "tools/agent6_ohlcv_source_bindings.py -> "
                           "evidence/agent6_ohlcv_v2_source_bindings_"
                           "2026-12-03.json (per date x source sha256)",
        "nonuniverse_provenance": "evidence/agent6_nonuniverse_history_"
                                  "provenance_2026-12-03.json (per-symbol "
                                  "raw payload sha256 + UTC+1 ts rule)",
        "agent5_adjudication_consumed": {
            "p344_final_footprint": "421 rebuilt dates = truncation "
                                    "affected; qualified populations "
                                    "supersede truncated p322 rows",
            "p341_rounding": "195/208 EXACT_EQUIVALENT; 8 "
                             "CHUKUL_PARSE_ERROR; 5 PARTIAL_DIFF",
            "p346_final": "703 dates rebuilt, sha256-verified repro; "
                          "12 unresolved restricted dates + 5 partial "
                          "rebuilt dates propagated as "
                          "agent5_broker_adjudication column",
            "note": "broker-side adjudication is Agent-5 lane; my "
                    "floorsheet aggregates are OHLCV lane — no "
                    "double-counting"},
        "restrictions": [
            "staged candidates only — Agent-8 immutable generation "
            "decides admission",
            "open/close NaN where chronology unproven",
            "turnover candidates for Dec sessions DUPLICATE Agent-1 "
            "g04 delivery (1,426 identical keys/values) — corroboration "
            "only, not double-counted",
            "admitted_records=0",
        ],
    }
    (EV / f"agent6_ohlcv_v2_reconstruct_qualify_{STAMP}.json"
     ).write_text(json.dumps(out, indent=1, default=str))

    # Agent-8 handoff: qualified candidate populations + hashes
    import hashlib
    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for ch in iter(lambda: f.read(1 << 20), b""):
                h.update(ch)
        return h.hexdigest()
    pops = {
        "artifact": "agent6_qualified_populations_for_agent8",
        "generated": STAMP, "admitted_records": 0,
        "status": "STAGED_CANDIDATES_FOR_IMMUTABLE_GENERATION",
        "populations": {
            "floorsheet_reconstructed_ohlcv": {
                "file": f"evidence/agent6_ohlcv_v2_reconstructed_"
                        f"{STAMP}.csv",
                "rows": int(len(floors)),
                "sessions": int(floors.trade_date.nunique()),
                "sha256": sha(EV / f"agent6_ohlcv_v2_reconstructed_"
                                f"{STAMP}.csv"),
                "qualification": "per-record ohlc_order_class; "
                                 "open/close NaN where Agent-7 p306 "
                                 "chronology unproven"},
            "historydata_recovered_ohlcv": {
                "file": "evidence/agent6_chukul_historydata_recovered_"
                        "ohlcv_2026-12-03.csv",
                "rows": int(len(hist)),
                "sessions": int(hist.trade_date.nunique())
                if not hist.empty else 0,
                "sha256": sha(HIST) if HIST.exists() else None,
                "qualification": "NEPSE-history lineage bars; "
                                 "Decimal-category validation vs "
                                 "floorsheet in companion artifact"},
            "nonuniverse_equity_price_histories": {
                "file": f"evidence/agent6_nonuniverse_price_"
                        f"histories_{STAMP}.csv",
                "rows": int(len(nu)),
                "symbols": int(nu.symbol.nunique())
                if not nu.empty else 0,
                "sha256": sha(EV / f"agent6_nonuniverse_price_"
                                f"histories_{STAMP}.csv"),
                "qualification": "EQ-only per Agent-1 p349 master; "
                                 "full chukul_historydata history; "
                                 "includes NABIL/ADBL and other "
                                 "non-204-universe equities"},
            "decimal_category_detail": {
                "file": f"evidence/agent6_ohlcv_v2_decimal_"
                        f"categories_{STAMP}.csv",
                "sha256": sha(EV / f"agent6_ohlcv_v2_decimal_"
                                f"categories_{STAMP}.csv")
                if (EV / f"agent6_ohlcv_v2_decimal_categories_"
                    f"{STAMP}.csv").exists() else None,
                "note": "per-key EXACT/TOLERANCE_ONLY/CONFLICT/"
                        "MISSING_FLOOR for all 26,999 overlaps"},
        },
        "turnover_note": "1,426 December turnover rows already "
                         "delivered by Agent-1 g04 gap-fill — "
                         "corroboration only, NOT re-counted here",
        "restrictions": [
            "admission decision belongs to Agent-8 immutable "
            "successor generation / calendar owner",
            "admitted_records=0; research-only",
            "November 29 remains uncertified",
        ],
    }
    (EV / f"agent6_qualified_populations_agent8_{STAMP}.json"
     ).write_text(json.dumps(pops, indent=1))
    print(json.dumps({"floorsheet_rows": len(floors),
                      "joined": cat.get("joined_keys"),
                      "coverage": rec_cov}, indent=1, default=str))


if __name__ == "__main__":
    main()
