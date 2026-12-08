#!/usr/bin/env python3
"""Agent-6 P0: floorsheet-derived OHLCV recovery for missing sessions.

The 112 verified_open sessions (2024-03-07..2025-11-27) have NO rows in
verified OHLCV archives, yet transaction-level floorsheets exist in
staging (chukul 112/112, hf 110/112, kaggle 110/112) and Agent-7
chronology classifications cover all 112 dates.

This tool reconstructs per-symbol daily OHLCV + turnover from floorsheet
transactions and cross-validates across independent sources. Output is
RESEARCH-ONLY staged evidence — admitted_records=0; nothing is merged
into verified OHLCV (calendar/admission owners decide).

Ordering rule: chukul file order == id ascending == ingestion order;
open = first trade, close = last trade in that order. Cross-source
agreement on order-invariant stats (high/low/volume/turnover) and on
open/close validates the ordering hypothesis per date.
"""
import csv
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ST = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
          "Nepse-master-data/data/staging")
EV = ROOT / "evidence"
STAMP = "2026-12-03"


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_chukul(date):
    p = ST / "chukul_floorsheet/bydate" / f"{date}.json"
    if not p.exists():
        return None, None
    try:
        rows = json.loads(p.read_text())
    except json.JSONDecodeError:
        # truncated/corrupt staging payload — record sha, treat as absent
        return "CORRUPT", sha256_file(p)
    df = pd.DataFrame(rows)
    if df.empty:
        return df, sha256_file(p)
    df = df.rename(columns={"rate": "price", "quantity": "qty",
                            "amount": "turnover"})
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    # file order == id ascending == ingestion/trading order
    df = df.sort_values("id", kind="stable")
    return df[["symbol", "price", "qty", "turnover"]], sha256_file(p)


def load_hf(date):
    p = ST / f"hf_floorsheet/{date}.csv.gz"
    if not p.exists():
        return None, None
    df = pd.read_csv(p)
    if df.empty:
        return df, sha256_file(p)
    df = df.rename(columns={"stock_symbol": "symbol", "rate": "price",
                            "quantity": "qty", "amount": "turnover"})
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    # contract_no DESCENDING == trading order (verified: 100% open/close
    # agreement vs chukul id-ascending on pilot dates; ascending is
    # reverse file order per Agent-7 chronology classes)
    df = df.sort_values("contract_no", ascending=False, kind="stable")
    return df[["symbol", "price", "qty", "turnover"]], sha256_file(p)


def load_kaggle(date):
    y, m, d = date.split("-")
    p = ST / (f"kaggle_floorsheet/NEPSE_data/{y}/"
              f"{y}_{m}_{d}_floorsheet.csv")
    if not p.exists():
        return None, None
    df = pd.read_csv(p)
    if df.empty:
        return df, sha256_file(p)
    df = df.rename(columns={"Symbol": "symbol", "Rate": "price",
                            "Quantity": "qty", "Amount": "turnover"})
    df["symbol"] = df["symbol"].astype(str).str.strip().str.upper()
    # file order is published order
    return df[["symbol", "price", "qty", "turnover"]], sha256_file(p)


def aggregate(df):
    """Per-symbol OHLCV+turnover preserving file order for open/close."""
    g = df.groupby("symbol", sort=False)
    out = pd.DataFrame({
        "open": g["price"].first(),
        "high": g["price"].max(),
        "low": g["price"].min(),
        "close": g["price"].last(),
        "volume": g["qty"].sum(),
        "turnover": g["turnover"].sum(),
        "n_txn": g.size(),
    })
    return out.reset_index()


def compare(a, b, date):
    """Cross-source comparison on shared symbols; returns stats."""
    if a is None or b is None:
        return None
    m = a.merge(b, on="symbol", suffixes=("_a", "_b"))
    if m.empty:
        return {"shared_symbols": 0}
    def eq(col):
        return float(np.isclose(
            m[f"{col}_a"].astype(float), m[f"{col}_b"].astype(float),
            rtol=1e-6, atol=1e-6).mean())
    return {
        "shared_symbols": int(len(m)),
        "open_exact": eq("open"), "high_exact": eq("high"),
        "low_exact": eq("low"), "close_exact": eq("close"),
        "volume_exact": eq("volume"), "turnover_exact": eq("turnover"),
        "close_max_abs_diff": float(
            (m["close_a"] - m["close_b"]).abs().max()),
        "turnover_max_abs_diff": float(
            (m["turnover_a"] - m["turnover_b"]).abs().max()),
    }


def main():
    gap = json.loads((EV / "agent6_gap_separation_2026-12-03.json")
                     .read_text())
    dates = gap["counts"]["missing_ohlcv_dates"]
    # restrict to file if present (rerun subset)
    only = None
    import sys
    if len(sys.argv) > 1:
        only = set(sys.argv[1:])
        dates = [d for d in dates if d in only]
    secmap = {}
    v = pd.read_csv(ROOT / "verified/ohlcv/daily/ohlcv_verified_2026.csv",
                    usecols=["symbol", "security_id"]).drop_duplicates()
    secmap = dict(zip(v.symbol, v.security_id))
    for f in sorted((ROOT / "verified/ohlcv/daily").glob(
            "ohlcv_verified_2*.csv")):
        if "2026" in f.name or "l4ext" in f.name:
            continue
        vv = pd.read_csv(f, usecols=["symbol", "security_id"]
                         ).drop_duplicates()
        for s, i in zip(vv.symbol, vv.security_id):
            secmap.setdefault(s, i)

    results, recovered_rows, date_summaries = [], [], []
    loaders = {"chukul": load_chukul, "hf": load_hf,
               "kaggle": load_kaggle}
    for date in dates:
        srcs, aggs, shas = {}, {}, {}
        for name, fn in loaders.items():
            df, sha = fn(date)
            shas[name] = sha
            if isinstance(df, str) and df == "CORRUPT":
                srcs[name] = "CORRUPT"
                continue
            if df is not None and not df.empty:
                srcs[name] = df
                aggs[name] = aggregate(df)
        # pairwise comparisons
        comps = {}
        for i, a in enumerate(aggs):
            for b in list(aggs)[i + 1:]:
                comps[f"{a}_vs_{b}"] = compare(aggs[a], aggs[b], date)
        # consensus: symbols present in >=2 sources; flag conflicts
        sym_sets = {s: set(a.symbol) for s, a in aggs.items()}
        all_syms = set().union(*sym_sets.values()) if sym_sets else set()
        multi = {s for s in all_syms
                 if sum(s in v for v in sym_sets.values()) >= 2}
        single = all_syms - multi
        # pick chukul as primary (112/112 coverage), hf second
        primary = aggs["chukul"] if "chukul" in aggs else \
            aggs.get("hf") if "hf" in aggs else aggs.get("kaggle")
        n_conflict = 0
        if primary is not None and len(aggs) > 1:
            # count symbols whose close differs across sources
            piv = None
            closes = {s: a.set_index("symbol")["close"]
                      for s, a in aggs.items()}
            common = set.intersection(*[set(c.index) for c in closes.values()])
            if common:
                cm = pd.DataFrame({s: c.loc[list(common)]
                                   for s, c in closes.items()})
                spread = (cm.max(axis=1) - cm.min(axis=1)).abs()
                n_conflict = int((spread > 0.01).sum())
        summ = {
            "date": date,
            "sources_present": sorted(srcs),
            "source_sha256": {k: v for k, v in shas.items() if v},
            "txn_rows": {s: int(len(d)) for s, d in srcs.items()
                         if not isinstance(d, str)},
            "corrupt_sources": [s for s, d in srcs.items()
                                if isinstance(d, str)],
            "symbols": {s: int(a.symbol.nunique()) for s, a in aggs.items()},
            "comparisons": comps,
            "symbols_multi_source": len(multi),
            "symbols_single_source": len(single),
            "cross_source_close_conflicts": n_conflict,
            "primary_source": ("chukul" if "chukul" in aggs else
                               "hf" if "hf" in aggs else "kaggle"),
        }
        date_summaries.append(summ)
        if primary is not None:
            pr = primary.copy()
            pr["trade_date"] = date
            pr["security_id"] = pr.symbol.map(secmap)
            pr["price_basis"] = "floorsheet_derived"
            pr["candidate_set"] = "l4_floorsheet_recovery"
            pr["source_id"] = "floorsheet_txn_aggregation"
            pr["tier"] = "L4_FLOORSHEET_RESEARCH"
            pr["verification_status"] = "FLOORSHEET_RECONSTRUCTED_UNADMITTED"
            pr["reasons"] = ";".join(
                f"src_{s}:{summ['symbols'].get(s, 'CORRUPT')}syms"
                for s in summ["sources_present"])
            keep = ["security_id", "symbol", "trade_date", "open",
                    "high", "low", "close", "volume", "n_txn",
                    "turnover", "price_basis", "candidate_set",
                    "source_id", "tier", "verification_status",
                    "reasons"]
            recovered_rows.append(pr[keep])
        results.append(summ)
        print(date, "sources", summ["sources_present"],
              "syms", summ["symbols"], "conflicts",
              n_conflict, flush=True)

    if recovered_rows:
        allrows = pd.concat(recovered_rows, ignore_index=True)
        allrows.to_csv(EV / f"agent6_floorsheet_recovered_ohlcv"
                       f"_{STAMP}.csv", index=False)
    out = {
        "artifact": "agent6_floorsheet_ohlcv_recovery",
        "generated": STAMP, "admitted_records": 0,
        "status": "RESEARCH_ONLY_STAGED_CANDIDATES",
        "scope": "112 verified_open sessions missing from verified OHLCV",
        "ordering_rule": "chukul file order == id ascending == ingestion "
                         "order; hf contract_no DESCENDING == trading "
                         "order (verified vs chukul); kaggle published "
                         "order; open=first, close=last",
        "validation": "cross-source pairwise comparisons per date; "
                      "order-invariant stats (high/low/volume/turnover) "
                      "plus open/close agreement",
        "dates": date_summaries,
        "restrictions": [
            "NOT merged into verified OHLCV — admission is calendar/data "
            "owner decision",
            "floorsheet truncation possible (Agent-5 p326/p333): max "
            "source completeness unproven; multi-source agreement is the "
            "qualification signal",
            "turnover = sum(transaction amount) — security-level, "
            "distinct from index turnover_value",
            "no zero-fill: symbols absent from a source are absent, "
            "not zero",
        ],
    }
    (EV / f"agent6_floorsheet_ohlcv_recovery_{STAMP}.json"
     ).write_text(json.dumps(out, indent=1, default=str))
    print("DONE", len(dates), "dates,",
          sum(len(r) for r in recovered_rows), "symbol rows")


if __name__ == "__main__":
    main()
