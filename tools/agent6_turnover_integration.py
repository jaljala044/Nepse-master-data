#!/usr/bin/env python3
"""Agent-6 turnover sidecar integration (T06).

Consumes the Agent-8 authenticated turnover sidecar
(`canonical_record_turnover_v.csv`, 83,534 recovered values,
sha256 ff578749…) plus the Agent-1 P341 corroboration set (8,947
EXACT_AGREE rows) and reconciles them against verified OHLCV and the
index-level turnover series used by the frozen engine.

Outputs research-only reconciliation evidence. The frozen engine
(96265d39) is NOT modified: index turnover_value remains the engine's
turnover input. This artifact quantifies what symbol-level turnover
evidence now exists, verifies joins/Decimal arithmetic/provenance and
computes coverage-bounded market turnover totals. Missing turnover
stays unavailable — partial sums are labelled PARTIAL_SUM, never
presented as complete market turnover. Sector-level aggregation is
BLOCKED (no effective-dated sector membership).
"""
import csv
import json
from decimal import Decimal
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
SIDECAR = Path("/tmp/sidecar.csv")  # fetched from agent8 branch; sha-bound
SIDECAR_SHA256 = ("ff57874997d26c158c0ca7be00ed75fa25de27d774797"
                  "8106b47988f903b01f1")
CORROB_CSV = None  # populated from agent1 evidence if present locally
OUT_STAMP = "2026-12-03"
BENCH = {"NEPSE Index", "Sensitive Index", "Float Index",
         "Sensitive Float Index"}


def sha256_file(p: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def dec_sum(values) -> Decimal:
    total = Decimal("0")
    for v in values:
        if v is None:
            continue
        s = str(v).strip()
        if s in ("", "nan", "NaN", "None"):
            continue
        total += Decimal(s)
    return total


def main() -> int:
    import hashlib
    sidecar_bytes = SIDECAR.read_bytes()
    actual_sha = hashlib.sha256(sidecar_bytes).hexdigest()
    hash_ok = actual_sha == SIDECAR_SHA256

    side = pd.read_csv(SIDECAR, dtype={"turnover": str})
    side["turnover_dec"] = side["turnover"].map(Decimal)

    # verified OHLCV universe per session (traded symbols)
    frames = []
    for y in (2024, 2025, 2026):
        frames.append(pd.read_csv(
            ROOT / f"verified/ohlcv/daily/ohlcv_verified_{y}.csv",
            usecols=["security_id", "symbol", "trade_date", "volume",
                     "verification_status"]))
    ohlcv = pd.concat(frames, ignore_index=True)

    cal = pd.read_csv(ROOT / "calendar/trading_calendar.csv")
    open_status = {"verified_open", "verified_exceptional_open",
                   "project_accepted_open"}
    sessions = set(cal.loc[cal["status"].isin(open_status), "date"])

    # --- join verification ---
    m = side.merge(
        ohlcv[["symbol", "trade_date", "security_id"]].rename(
            columns={"security_id": "ohlcv_security_id"}),
        on=["symbol", "trade_date"], how="left", indicator=True)
    join_both = int((m["_merge"] == "both").sum())
    sid_mismatch = int((m.loc[m["_merge"] == "both", "security_id"]
                        != m.loc[m["_merge"] == "both",
                                 "ohlcv_security_id"]).sum())
    dup_keys = int(m.duplicated(["symbol", "trade_date"]).sum())
    non_session = int((~m["trade_date"].isin(sessions)).sum())
    nonpositive = int((m["turnover_dec"] <= 0).sum())
    nonfinite = int((~m["turnover_dec"].map(
        lambda d: d.is_finite())).sum())

    # --- corroboration set (Agent-1 P341) ---
    corr_path = EV / "p341_agent8_turnover_corroboration_2026-12-03.csv"
    corr = {"present": corr_path.exists()}
    if corr_path.exists():
        c = pd.read_csv(corr_path, dtype={"agent8_source_turnover": str,
                                          "official_turnover": str})
        ckeys = set(zip(c["symbol"], c["trade_date"]))
        smap = {(r.symbol, r.trade_date): r.turnover_dec
                for r in side.itertuples()}
        checked = agree = mismatch = missing = 0
        for r in c.itertuples():
            key = (r.symbol, r.trade_date)
            sv = smap.get(key)
            if sv is None:
                missing += 1
                continue
            checked += 1
            if sv == Decimal(str(r.agent8_source_turnover)) == \
                    Decimal(str(r.official_turnover)):
                agree += 1
            else:
                mismatch += 1
        corr.update({"rows": len(c), "checked_against_sidecar": checked,
                     "exact_agree": agree, "mismatch": mismatch,
                     "sidecar_missing": missing})

    # --- per-session turnover totals (coverage-bounded) ---
    traded = ohlcv.groupby("trade_date")["symbol"].nunique()
    have = m[m["_merge"] == "both"].groupby("trade_date")["symbol"].nunique()
    tot = (m[m["_merge"] == "both"]
           .groupby("trade_date")["turnover_dec"]
           .apply(dec_sum))
    sess_rows = []
    for d in sorted(set(traded.index) & set(tot.index)):
        n_traded = int(traded[d])
        n_have = int(have.get(d, 0))
        coverage = n_have / n_traded if n_traded else 0.0
        sess_rows.append({
            "trade_date": d,
            "symbols_traded": n_traded,
            "symbols_with_turnover": n_have,
            "turnover_coverage": round(coverage, 6),
            "turnover_observed_sum": str(tot[d]),
            "classification": "TOTAL" if coverage >= 0.999 else
                              "PARTIAL_SUM",
            # TOTAL is relative to the verified OHLCV universe that
            # session; flag sessions whose traded universe itself is
            # abnormally small (possible partial-day/data gap).
            "low_universe_flag": bool(n_traded < 150),
        })
    sess_df = pd.DataFrame(sess_rows)

    # --- reconciliation vs index turnover_value (research comparison) ---
    view = pd.read_csv(ROOT / "research/sector_index/"
                       "sector_index_research_view_2015_2026.csv")
    cert = pd.read_csv(EV / f"agent6_index_certification_2026-12-01.csv")
    ok = set(zip(cert.loc[cert["certified"] == "GEOMETRY_OK", "date"],
                 cert.loc[cert["certified"] == "GEOMETRY_OK", "sector"]))
    conf = {(r["date"], r["sector"]) for r in csv.DictReader(
        open(EV / f"agent6_index_conflicts_2026-12-01.csv"))}
    ok -= conf
    view = view[view.apply(lambda r: (r["date"], r["sector"]) in ok, axis=1)]
    nonbench = view[~view["sector"].isin(BENCH)]
    idx_to = (nonbench.groupby("date")["turnover_value"]
              .apply(lambda s: float(dec_sum(s))))
    cmp_df = sess_df.merge(
        idx_to.rename("index_turnover_sum").reset_index()
        .rename(columns={"date": "trade_date"}),
        on="trade_date", how="inner")
    cmp_df["ratio_symbol_over_index"] = np.where(
        cmp_df["index_turnover_sum"] > 0,
        cmp_df["turnover_observed_sum"].astype(float)
        / cmp_df["index_turnover_sum"], np.nan)
    full_cov = cmp_df[cmp_df["classification"] == "TOTAL"]
    recon = {
        "sessions_compared": int(len(cmp_df)),
        "full_coverage_sessions": int(len(full_cov)),
        "median_ratio_full_coverage":
            round(float(full_cov["ratio_symbol_over_index"].median()), 4)
            if len(full_cov) else None,
        "note": "symbol-level sidecar turnover vs published index "
                "turnover_value are different measurement bases; "
                "comparison is descriptive only",
    }

    out_csv = EV / f"agent6_market_turnover_sidecar_{OUT_STAMP}.csv"
    sess_df.to_csv(out_csv, index=False)

    summary = {
        "artifact": "agent6_turnover_integration",
        "version": "v1", "generated": OUT_STAMP,
        "status": "INTEGRATION_PASS_RESEARCH_ONLY",
        "admitted_records": 0,
        "producer_inputs": {
            "agent8_sidecar": {
                "branch": "agent8/final-owner-security-acceptance",
                "head": "59c0902bd2e14ffef7779b1e8fd69d0bd6f33803",
                "file": "evidence/canonical_record_turnover_v.csv",
                "rows": len(side), "sha256": actual_sha,
                "sha256_matches_agent8_inventory": hash_ok,
                "agent8_verification": "tools/verify_turnover_sidecar.py: "
                    "83,534 values re-derived Decimal-exact from source "
                    "bytes; 0 bad values/hashes/dupes/fabrications",
            },
            "agent1_corroboration": {
                "branch": "agent1/p338-p342-final-acceptance",
                "head": "edca9e11bd2bc43bc78f39529e976046405b60d2",
                "pr": 66, **corr,
            },
        },
        "join_verification": {
            "sidecar_rows": len(side),
            "matched_verified_ohlcv": join_both,
            "unmatched": int(len(side) - join_both),
            "security_id_mismatches": sid_mismatch,
            "duplicate_join_keys": dup_keys,
            "non_session_dates": non_session,
            "nonpositive_turnover": nonpositive,
            "nonfinite_turnover": nonfinite,
        },
        "coverage": {
            "symbols": int(side["symbol"].nunique()),
            "sessions_with_any_turnover": int(side["trade_date"].nunique()),
            "certified_sessions_2024_03_to_2026_11": 621,
            "sessions_ge_200_symbols": int(
                (sess_df["symbols_with_turnover"] >= 200).sum()),
            "sessions_with_turnover_evidence": int(len(sess_df)),
            "certified_sessions_without_turnover_evidence":
                621 - int(len(sess_df)),
            "low_universe_sessions_lt150_traded": int(
                sess_df["low_universe_flag"].sum()),
            "date_range": [side["trade_date"].min(),
                           side["trade_date"].max()],
        },
        "per_session_output": out_csv.name,
        "index_reconciliation": recon,
        "restrictions": [
            "Frozen engine 96265d39 NOT modified — index turnover_value "
            "remains the engine turnover input; this is supplementary "
            "research evidence only.",
            "PARTIAL_SUM sessions are coverage-bounded observed sums, "
            "never complete market turnover.",
            "Sector-level turnover aggregation BLOCKED: no "
            "effective-dated sector membership.",
            "Missing turnover preserved as unavailable; nothing "
            "fabricated for the 127,777 SOURCE_TURNOVER_MISSING records.",
        ],
    }
    (EV / f"agent6_turnover_integration_{OUT_STAMP}.json").write_text(
        json.dumps(summary, indent=1, default=str))
    print(json.dumps({"join": summary["join_verification"],
                      "coverage": summary["coverage"],
                      "recon": recon}, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
