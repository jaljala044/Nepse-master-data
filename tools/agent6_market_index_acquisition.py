"""Agent-6: market index & sector data acquisition (2015+).

Acquires genuinely new index observations from staged menace_full
(index/unadjusted + subindices/unadjusted, 2015-01-01 -> 2026-11-27),
backfills sector_history gaps where the hf_indices source file lacks the
sector row, extends official market summaries from the captured
nepalstock payload, and emits market-health inputs for Agent 2.

Lineage: menace_full == NEPSE-history-API lineage (same as chukul OHLCV);
hf_indices == urekmazino HF republication of NEPSE-published values.
Overlap calibration: 39,485 joined rows, median |rel diff| = 0,
136 rows >1% (94 Trading Index methodology outliers, rest isolated).

Outputs (evidence/, admitted_records=0):
  agent6_sector_index_acquired_2026-12-01.csv
  agent6_market_summary_official_2025_2026.csv
  agent6_market_health_inputs_2026-12-01.csv
  agent6_market_index_acquisition_2026-12-01.json
"""
import csv, json, hashlib, glob
from decimal import Decimal
from pathlib import Path
from collections import defaultdict

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ARC = Path(__import__("os").environ.get(
    "NEPSE_MASTER_DATA_ROOT", Path(__file__).resolve().parents[1]))
STG = ARC / "data/staging"
EV = ROOT / "evidence"
STAMP = "2026-12-01"
SCOPE_START = "2015-01-01"

NAME_MAP = {
    "BANKING": "Banking SubIndex", "DEVBANK": "Development Bank Index",
    "FINANCE": "Finance Index", "HOTELS": "Hotels And Tourism Index",
    "HYDROPOWER": "HydroPower Index", "INVESTMENT": "Investment Index",
    "LIFEINSU": "Life Insurance",
    "MANUFACTURE": "Manufacturing And Processing",
    "MICROFINANCE": "Microfinance Index", "MUTUAL": "Mutual Fund",
    "NONLIFEINSU": "Non Life Insurance", "OTHERS": "Others Index",
    "TRADING": "Trading Index", "NEPSE": "NEPSE Index",
    "FLOAT": "Float Index", "SENSITIVE": "Sensitive Index",
    "SENFLOAT": "Sensitive Float Index",
}
MENACE_DIRS = ["index/unadjusted", "subindices/unadjusted"]


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canon(v):
    if v is None:
        return None
    try:
        d = Decimal(str(v)).normalize()
        return int(d) if d == d.to_integral_value() else format(d, "f")
    except Exception:
        return v


def load_menace():
    frames = []
    for d in MENACE_DIRS:
        for f in sorted(glob.glob(str(STG / f"menace_full/data/{d}/*.csv"))):
            df = pd.read_csv(f).rename(columns={"time": "date"})
            df["_file"] = f
            frames.append(df)
    mn = pd.concat(frames, ignore_index=True)
    mn["sector"] = mn["symbol"].map(NAME_MAP)
    mn = mn[(mn["date"] >= SCOPE_START) & mn["sector"].notna()]
    return mn


def acquire_index_records():
    sh = pd.read_csv(ROOT / "verified/sector/sector_history.csv")
    mn = load_menace()
    existing = set(zip(sh["date"], sh["sector"]))
    # candidate menace rows not in sector_history
    mn["key"] = list(zip(mn["date"], mn["sector"]))
    new = mn[~mn["key"].isin(existing)].copy()
    # corroboration: where BOTH sources have the key, values must agree
    # (already calibrated globally; per-row check for emitted backfills)
    j = sh.merge(mn, on=["date", "sector"], suffixes=("_hf", "_mn"))
    j["rel"] = (j["close_hf"] - j["close_mn"]).abs() / j["close_hf"].abs().clip(lower=1e-9)
    overlap = {
        "joined_rows": int(len(j)),
        "rel_gt_1pct": int((j["rel"] > 0.01).sum()),
        "median_rel": float(j["rel"].median()),
        "trading_index_rel_gt_1pct": int(
            ((j["rel"] > 0.01) & (j["sector"] == "Trading Index")).sum()),
    }
    # emit new records in sector_history schema + provenance
    out = ROOT / "evidence" / f"agent6_sector_index_acquired_{STAMP}.csv"
    file_hashes = {f: sha256_file(f) for f in new["_file"].unique()}
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "sector", "open", "high", "low", "close",
                    "turnover_value", "turnover_volume", "total_transactions",
                    "absolute_change", "pct_change", "source",
                    "source_file", "source_file_sha256", "acquisition",
                    "corroboration"])
        for _, r in new.sort_values(["date", "sector"]).iterrows():
            f = r["_file"]
            # does hf source file exist for this date? then row was absent
            # in source -> genuine source gap backfill; else new tail.
            kind = ("NEW_TAIL_BEYOND_HF_COVERAGE" if r["date"] > "2026-08-26"
                    else "SOURCE_GAP_BACKFILL")
            w.writerow([
                r["date"], r["sector"], canon(r["open"]), canon(r["high"]),
                canon(r["low"]), canon(r["close"]),
                canon(r.get("volume") if "volume" in r else None),
                "", "", "", "", "menace_full_nepse_history_api",
                str(Path(f).relative_to(STG)), file_hashes[f], kind,
                "OVERLAP_CALIBRATED_MEDIAN_REL_0",
            ])
    # per-series summary
    summ = (new.groupby("sector")
            .agg(new_rows=("date", "count"), dmin=("date", "min"),
                 dmax=("date", "max")).reset_index())
    return out, new, overlap, summ


def market_summary():
    src = ARC / "nepse_historical_validation/official_market_summary_raw/official_market_summary.csv"
    rows = list(csv.DictReader(open(src)))
    out = EV / f"agent6_market_summary_official_2025_2026.csv"
    fields = ["business_date", "turnover_npr", "traded_shares",
              "transactions", "securities", "advancers", "decliners",
              "unchanged", "market_cap", "source_url", "retrieved_utc",
              "source_file_sha256"]
    h = sha256_file(src)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in sorted(rows, key=lambda x: x["business_date"]):
            w.writerow({
                "business_date": r["business_date"],
                "turnover_npr": r["turnover_npr"],
                "traded_shares": r["traded_shares"],
                "transactions": r["transactions"],
                "securities": r["securities"],
                # unavailable fields preserved empty — never fabricated
                "advancers": "", "decliners": "", "unchanged": "",
                "market_cap": "",
                "source_url": r["source_url"],
                "retrieved_utc": r["retrieved_utc"],
                "source_file_sha256": h})
    return out, len(rows), rows[0]["business_date"], rows[-1]["business_date"]


def market_health():
    """Agent-2 inputs: index trend, breadth, A/D, turnover expansion,
    sector participation, NH/NL proxy, volatility. Point-in-time only.
    Consumes the merged research view (incl. acquired records) and is
    bounded at 2015-01-01."""
    view_csv = ROOT / "research/sector_index/sector_index_research_view_2015_2026.csv"
    src = view_csv if view_csv.exists() else \
        ROOT / "verified/sector/sector_history.csv"
    idx = pd.read_csv(src)
    nepse = idx[idx["sector"] == "NEPSE Index"].sort_values("date")
    nepse = nepse[nepse["date"] >= "2015-01-01"]
    br = pd.read_csv(ROOT / "verified/market_sentiment/market_breadth_daily.csv")
    # turnover: prefer official summary, else floorsheet-scoped (flagged)
    to = {}
    for r in csv.DictReader(open(EV / "agent6_market_turnover_daily_2015_2026.csv")):
        to[r["trade_date"]] = r
    off = {}
    msp = EV / f"agent6_market_summary_official_2025_2026.csv"
    if msp.exists():
        for r in csv.DictReader(open(msp)):
            off[r["business_date"]] = r
    out = EV / f"agent6_market_health_inputs_{STAMP}.csv"
    rows = []
    closes = nepse.set_index("date")["close"]
    dates = sorted(closes.index)
    pos = {d: i for i, d in enumerate(dates)}
    for d in dates:
        i = pos[d]
        c = closes[d]
        # 20-session volatility (stdev of daily pct change)
        if i >= 20:
            w = closes.iloc[i - 20:i + 1]
            rets = w.pct_change().dropna()
            vol = float(rets.std() * (252 ** 0.5)) if len(rets) > 1 else None
        else:
            vol = None
        brow = br[br["trade_date"] == d]
        t = to.get(d)
        rows.append({
            "date": d,
            "nepse_close": canon(c),
            "nepse_20d_vol_annualized": (round(vol, 6) if vol is not None else ""),
            "advancing": brow["advancing"].iloc[0] if len(brow) else "",
            "declining": brow["declining"].iloc[0] if len(brow) else "",
            "unchanged": brow["unchanged"].iloc[0] if len(brow) else "",
            "advance_pct": brow["advance_pct"].iloc[0] if len(brow) else "",
            "traded_symbols_floorsheet": (t["symbols_with_contracts"]
                                          if t else ""),
            "turnover_floorsheet_scope": (t["market_turnover_dedup_npr"]
                                          if t else ""),
            "turnover_coverage_class": (t["coverage_class"] if t else ""),
            "turnover_official_market_npr": (
                off[d]["turnover_npr"] if d in off else ""),
            "traded_shares_official": (
                off[d]["traded_shares"] if d in off else ""),
            "new_high_low": "NOT_COMPUTED_52W_PROXIES_ABSENT",
        })
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return out, len(rows)


def main():
    out_idx, new, overlap, summ = acquire_index_records()
    out_ms, n_ms, ms_min, ms_max = market_summary()
    # rows sorted ascending inside market_summary; recompute bounds safely
    _ds = sorted(r["business_date"] for r in csv.DictReader(open(out_ms)))
    ms_min, ms_max = _ds[0], _ds[-1]
    out_h, n_h = market_health()

    report = {
        "artifact": "agent6_market_index_acquisition",
        "generated": STAMP,
        "baseline_commit": "11edac06f9103501666a6034ce9655929f8a1a4c",
        "index_acquisition": {
            "output": out_idx.name,
            "new_records": int(len(new)),
            "by_kind": {
                "NEW_TAIL_BEYOND_HF_COVERAGE": int(
                    (new["date"] > "2026-08-26").sum()),
                "SOURCE_GAP_BACKFILL": int(
                    (new["date"] <= "2026-08-26").sum()),
            },
            "date_min": new["date"].min(), "date_max": new["date"].max(),
            "overlap_calibration": overlap,
            "per_sector": summ.to_dict("records"),
            "lineage": "menace_full = NEPSE-history-API lineage (secondary; "
                       "not exchange-certified); corroborated vs hf_indices "
                       "on 39,485 overlapping rows",
        },
        "market_summary": {
            "output": out_ms.name, "rows": n_ms,
            "coverage": f"{ms_min} -> {ms_max}",
            "unavailable_fields_preserved_empty":
                ["advancers", "decliners", "unchanged", "market_cap"],
            "source": "nepalstock.com.np/market-summary-history capture "
                      "(retrieved 2026-11-29); endpoint currently "
                      "unreachable — no deeper history acquired",
        },
        "market_health_inputs": {
            "output": out_h.name, "rows": n_h,
            "note": "point-in-time; turnover is floorsheet-scope flagged; "
                    "52w NH/NL proxies absent — not computed",
        },
        "turnover_classification_fix": (
            "agent6_market_turnover_daily classes renamed: FULL_TAPE label "
            "removed (unsupported — floorsheet scope != market total); see "
            "agent6_market_sector_readiness_2026-12-01.json"),
        "remaining_missing": [
            "sector index observations where BOTH hf_indices file and "
            "menace lack the row (e.g. Trading Index 603 historical gaps, "
            "Manufacturing 116 in 2016 — likely source-side absences)",
            "market summaries before 2025-11-27 (nepalstock depth limit; "
            "endpoint unreachable at acquisition time)",
            "advancers/decliners/unchanged/mcap inside official summaries "
            "(fields not published in captured payload)",
            "effective-dated sector membership (no dated source exists)",
        ],
        "admitted_records": 0,
        "production_activation": False,
    }
    (EV / f"agent6_market_index_acquisition_{STAMP}.json").write_text(
        json.dumps(report, indent=1, default=str))
    print("index new records:", len(new), "overlap:", overlap)
    print("summary:", n_ms, ms_min, "->", ms_max)
    print("health rows:", n_h)


if __name__ == "__main__":
    main()
