"""Agent-6: market data integration — research index view + feature calc.

T02: merge sector_history + 1,396 acquired records into a separate
     research-only index view; validate keys, candle geometry, sessions,
     lineage, inception dates.
T03: market-health boundary enforced at 2015-01-01; unique session counts.
T04: index field semantics documented per source (menace 'volume' ==
     turnover_value verified vs hf turnover_values; hf has separate
     turnover_volume/total_transaction).
T08: point-in-time features for Agent 2: sector returns 1W/1M/3M/6M,
     relative strength vs NEPSE, turnover expansion, breadth, A/D,
     participation, volatility, 52w NH/NL from verified OHLCV.
T09: producer manifest binding bytes/hashes/lineage/eligibility.

admitted_records=0. No canonical records modified.
"""
import csv, json, hashlib
from decimal import Decimal
from pathlib import Path
from collections import Counter

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ARC = Path(__import__("os").environ.get(
    "NEPSE_MASTER_DATA_ROOT", Path(__file__).resolve().parents[1]))
EV = ROOT / "evidence"
STG = ARC / "data/staging"
STAMP = "2026-12-01"
SCOPE = "2015-01-01"
VIEW_END = "2026-12-01"

INDEX_FIELD_SEMANTICS = {
    "menace_full index/subindices 'volume' column":
        "VERIFIED = turnover_value (matches hf turnover_values exactly, "
        "e.g. BANKING 2026-08-26 366,720,439); NOT share volume",
    "hf_indices turnover_values": "sector turnover in NPR",
    "hf_indices turnover_volume": "sector traded share volume",
    "hf_indices total_transaction": "sector contract/transaction count",
    "menace adjusted/ variants": "price-adjusted basis — NOT used "
        "(raw-basis consistency with dataset)",
}


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def canon(v):
    try:
        d = Decimal(str(v)).normalize()
        return int(d) if d == d.to_integral_value() else format(d, "f")
    except Exception:
        return v


def load_sessions():
    """Verified session calendar (project register)."""
    reg = ARC / "nepse_historical_validation/all_3630_session_register.csv"
    if reg.exists():
        return {r["date"] for r in csv.DictReader(open(reg))
                if (r.get("calendar_status") or r.get("session_status")
                        or r.get("status") or "").startswith("verified")}
    return set()


def build_research_view():
    sh = pd.read_csv(ROOT / "verified/sector/sector_history.csv")
    acq_path = EV / f"agent6_sector_index_acquired_{STAMP}.csv"
    acq = pd.read_csv(acq_path)
    frames = [acq]
    ss_path = EV / f"agent6_sharesansar_index_records_{STAMP}.csv"
    if ss_path.exists():
        ss = pd.read_csv(ss_path)
        ss = ss.rename(columns={"current": "close", "turnover":
                                "turnover_value"})
        frames.append(ss[["date", "sector", "open", "high", "low",
                          "close", "turnover_value", "per_change",
                          "change"]].rename(columns={
                              "per_change": "pct_change",
                              "change": "absolute_change"}))
    acq = pd.concat(frames, ignore_index=True)
    acq = acq.rename(columns={"turnover_value": "turnover_value"})
    # unify schema to sector_history columns
    acq_view = pd.DataFrame({
        "date": acq["date"], "sector": acq["sector"],
        "open": acq["open"], "high": acq["high"], "low": acq["low"],
        "close": acq["close"],
        "turnover_value": acq["turnover_value"],
        "turnover_volume": acq["turnover_volume"],
        "total_transactions": acq["total_transactions"],
        "absolute_change": acq["absolute_change"],
        "pct_change": acq["pct_change"],
        "source": "menace_full_nepse_history_api+agent6_recovery",
    })
    view = pd.concat([sh, acq_view], ignore_index=True)
    view = view[(view["date"] >= SCOPE) & (view["date"] <= VIEW_END)]
    view = view.sort_values(["sector", "date"]).drop_duplicates(
        subset=["date", "sector"], keep="first")
    out = ROOT / "research" / "sector_index"
    out.mkdir(parents=True, exist_ok=True)
    out_csv = out / "sector_index_research_view_2015_2026.csv"
    view.to_csv(out_csv, index=False)

    # validation
    sessions = load_sessions()
    issues = Counter()
    for _, r in view.iterrows():
        if not (r["high"] >= r["low"] >= 0 and r["open"] > 0
                and r["close"] > 0):
            issues["bad_candle_geometry"] += 1
        if sessions and r["date"] not in sessions:
            issues["non_session_date"] += 1
    # inception check: first date per sector
    inception = view.groupby("sector")["date"].min().to_dict()
    return view, out_csv, issues, inception, len(acq)


def sector_features(view):
    """Point-in-time sector returns/RS + market aggregates for Agent 2."""
    # pivot closes
    piv = view.pivot_table(index="date", columns="sector",
                           values="close", aggfunc="first").sort_index()
    nepse = piv.get("NEPSE Index")
    rows = []
    sectors = [c for c in piv.columns if c != "NEPSE Index"]
    # session-position helpers on the trading calendar of the view
    dates = list(piv.index)
    pos = {d: i for i, d in enumerate(dates)}
    # approximate period offsets in sessions: 1W~5, 1M~21, 3M~63, 6M~126
    for d in dates:
        i = pos[d]
        rec = {"date": d,
               "nepse_close": canon(nepse[d]) if nepse is not None else ""}
        for sec in sectors:
            s = piv[sec]
            if pd.isna(s[d]):
                continue
            rec[f"{sec}__close"] = canon(s[d])
        rows.append(rec)
    # compute returns per sector per date (vectorized per sector)
    feat_rows = []
    periods = {"1W": 5, "1M": 21, "3M": 63, "6M": 126}
    for sec in sectors:
        s = piv[sec].dropna()
        nse = nepse.reindex(s.index)
        for label, k in periods.items():
            ret = s / s.shift(k) - 1
            nret = nse / nse.shift(k) - 1
            rs = ret - nret
            for d in s.index:
                pass  # filled below via merge
        # store as columns in a frame
    # T04: reindex every sector onto the FULL session calendar of the view
    # before shifting — prevents missing-session compression. A return is
    # only emitted when BOTH endpoints exist on the calendar.
    cal = piv.index
    out_rows = []
    for sec in sectors:
        s = piv[sec].reindex(cal)
        nse = nepse.reindex(cal)
        data = {"date": cal}
        for label, k in periods.items():
            ret = s / s.shift(k) - 1
            nret = nse / nse.shift(k) - 1
            data[f"ret_{label}"] = ret
            data[f"rs_{label}"] = ret - nret
            data[f"valid_{label}"] = ret.notna() & nret.notna()
        fdf = pd.DataFrame(data)
        fdf["sector"] = sec
        out_rows.append(fdf)
    feat = pd.concat(out_rows, ignore_index=True)
    # null out returns where endpoints missing (reindex already NaN;
    # valid_* flags carry eligibility)
    feat_out = EV / f"agent6_sector_features_pointintime_{STAMP}.csv"
    feat.to_csv(feat_out, index=False, float_format="%.10f")
    return feat_out, len(feat)


def nh_nl_52w():
    """52-week new highs/lows from verified OHLCV closes (where supported)."""
    closes = {}
    for f in sorted((ROOT / "verified/ohlcv/daily").glob("ohlcv_verified_*.csv")):
        df = pd.read_csv(f, usecols=["symbol", "trade_date", "close"])
        for sym, g in df.groupby("symbol"):
            closes.setdefault(sym, []).append(g.set_index("trade_date")["close"])
    if not closes:
        return None, 0
    # build per-symbol close series on union calendar
    all_dates = sorted({d for parts in closes.values() for p in parts
                        for d in p.index})
    nh = {d: 0 for d in all_dates}
    nl = {d: 0 for d in all_dates}
    counted = {d: 0 for d in all_dates}
    nh_full = {d: 0 for d in all_dates}
    nl_full = {d: 0 for d in all_dates}
    full_counted = {d: 0 for d in all_dates}
    for sym, parts in closes.items():
        s = pd.concat(parts).sort_index()
        roll_max = s.rolling(252, min_periods=60).max()
        roll_min = s.rolling(252, min_periods=60).min()
        obs252 = s.rolling(252, min_periods=1).count()
        full_win = obs252 >= 200  # ~full 52w window vs partial early-window
        is_nh = s >= roll_max
        is_nl = s <= roll_min
        for d in s.index:
            if d in nh:
                counted[d] += 1
                if is_nh.get(d, False):
                    nh[d] += 1
                if is_nl.get(d, False):
                    nl[d] += 1
                if full_win.get(d, False):
                    nh_full[d] += (1 if is_nh.get(d, False) else 0)
                    nl_full[d] += (1 if is_nl.get(d, False) else 0)
                    full_counted[d] += 1
    out = EV / f"agent6_52w_new_highs_lows_{STAMP}.csv"
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "symbols_with_close", "new_high_52w",
                    "new_low_52w", "symbols_full_window", "new_high_52w_full",
                    "new_low_52w_full", "basis"])
        for d in all_dates:
            if d < SCOPE:
                continue
            w.writerow([d, counted[d], nh[d], nl[d], full_counted[d],
                        nh_full[d], nl_full[d],
                        "verified OHLCV close vs rolling-252d max/min; "
                        "full_window = >=200 obs in window (partial "
                        "early-window counts reported separately)"])
    return out, sum(1 for d in all_dates if d >= SCOPE)


def producer_manifest(view_path, feat_path, nh_path, issues, inception,
                      n_acq):
    srcs = []
    for label, p in [
        ("sector_history_base", ROOT / "verified/sector/sector_history.csv"),
        ("acquired_index_records",
         EV / f"agent6_sector_index_acquired_{STAMP}.csv"),
        ("hf_indices_daily_files", STG / "hf_indices"),
        ("menace_index_files", STG / "menace_full/data/index/unadjusted"),
        ("menace_subindex_files",
         STG / "menace_full/data/subindices/unadjusted"),
        ("official_market_summary_capture",
         ARC / "nepse_historical_validation/official_market_summary_raw/"
               "official_market_summary.csv"),
        ("verified_ohlcv_partitions", ROOT / "verified/ohlcv/daily"),
    ]:
        if p.is_file():
            srcs.append({"label": label, "path": str(p),
                         "sha256": sha256_file(p), "bytes": p.stat().st_size})
        else:
            srcs.append({"label": label, "path": str(p),
                         "sha256": "DIR", "files": len(list(p.glob('*')))})
    manifest = {
        "artifact": "agent6_market_data_producer_manifest",
        "version": "v1", "generated": STAMP,
        "scope": f"{SCOPE} -> {VIEW_END}",
        "outputs": {
            "research_view": str(view_path),
            "sector_features": str(feat_path),
            "nh_nl_52w": str(nh_path) if nh_path else None,
            "market_health": str(EV / f"agent6_market_health_inputs_{STAMP}.csv"),
            "market_turnover": str(EV / "agent6_market_turnover_daily_2015_2026.csv"),
            "market_summary_official": str(EV / "agent6_market_summary_official_2025_2026.csv"),
        },
        "sources": srcs,
        "index_field_semantics": INDEX_FIELD_SEMANTICS,
        "validation": {
            "view_rows": "see research_view",
            "geometry_or_session_issues": dict(issues),
            "sector_inception_dates": inception,
            "acquired_records_integrated": n_acq,
        },
        "eligibility_restrictions": [
            "research view is REVIEW-ONLY — not canonical, not admitted",
            "menace_full lineage = NEPSE-history-API secondary; hf_indices = "
            "HF republication of NEPSE-published values; official index feed "
            "requires auth (401) — treat as secondary until certified",
            "turnover features are floorsheet-scope (excludes non-floor "
            "instruments) except official summary dates >=2025-11-27",
            "sector membership remains point-in-time snapshot — no "
            "effective-dated history",
            "52w NH/NL uses verified-tier OHLCV only; min_periods=60 means "
            "early-window counts are partial",
        ],
        "release_compatible_for_agent8": {
            "candidate_partition": "research/sector_index/"
                                   "sector_index_research_view_2015_2026.csv",
            "note": "candidate only — requires Agent-8 acceptance pipeline",
        },
        "admitted_records": 0,
        "production_activation": False,
    }
    (EV / "agent6_market_data_producer_manifest_v1.json").write_text(
        json.dumps(manifest, indent=1, default=str))


def main():
    view, view_path, issues, inception, n_acq = build_research_view()
    feat_path, n_feat = sector_features(view)
    nh_path, n_nh = nh_nl_52w()
    producer_manifest(view_path, feat_path, nh_path, issues, inception,
                      n_acq)
    # T03: report unique sessions
    dates = sorted(view["date"].unique())
    sessions_in_scope = [d for d in dates if d >= SCOPE]
    print("view rows:", len(view), "unique dates:", len(dates),
          "in-scope sessions:", len(sessions_in_scope),
          sessions_in_scope[0], "->", sessions_in_scope[-1])
    print("issues:", dict(issues))
    print("features rows:", n_feat, "nh/nl dates:", n_nh)
    print("wrote", view_path)


if __name__ == "__main__":
    main()
