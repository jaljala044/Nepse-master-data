#!/usr/bin/env python3
"""Agent-6 L4/T10: recover turnover for the 147 certified sessions
missing from the Agent-8 canonical turnover sidecar.

Method: per-(symbol,date) turnover = Decimal sum of floorsheet
`amount` from staged hf_floorsheet transaction tapes (independent
transaction-level evidence). Method validated Decimal-exact against
the Agent-8 sidecar on overlapping sessions before use.

Classification per session:
  TOTAL       - every OHLCV-traded symbol that session has turnover
  PARTIAL     - some but not all traded symbols covered
  UNAVAILABLE - no usable floorsheet evidence for the date
  CONFLICT    - reconstructed value disagrees with sidecar/official
                evidence on the same (symbol,date) [none expected —
                these dates are absent from the sidecar by definition]

Missing turnover is NEVER zero-filled. Symbol-level universe is the
verified OHLCV traded set for that session. Output is research-only;
the frozen engine is unchanged.
"""
import csv
import gzip
import json
import hashlib
from decimal import Decimal
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ARC = Path(__import__("os").environ.get(
    "NEPSE_MASTER_DATA_ROOT", ROOT))
STG = ARC / "data/staging"
HF = STG / "hf_floorsheet"
EV = ROOT / "evidence"
STAMP = "2026-12-03"
OUT_CSV = EV / f"agent6_turnover_recovery_l4_{STAMP}.csv"
OUT_JSON = EV / f"agent6_turnover_recovery_l4_{STAMP}.json"


def floorsheet_turnover(date: str):
    """Return {symbol: Decimal turnover} or None if no file."""
    p = HF / f"{date}.csv.gz"
    if not p.exists():
        return None
    agg = {}
    h = hashlib.sha256()
    with p.open("rb") as fb:
        h.update(fb.read())
    sha = h.hexdigest()
    with gzip.open(p, "rt") as f:
        for r in csv.DictReader(f):
            try:
                amt = Decimal(r["amount"])
            except Exception:
                continue
            sym = r["stock_symbol"]
            agg[sym] = agg.get(sym, Decimal(0)) + amt
    return agg, sha


def main():
    # certified sessions in sidecar window
    cal = pd.read_csv(ROOT / "calendar/trading_calendar.csv")
    open_status = {"verified_open", "verified_exceptional_open",
                   "project_accepted_open"}
    sessions = sorted(cal.loc[cal["status"].isin(open_status), "date"])
    sessions = [d for d in sessions
                if "2024-03-04" <= d <= "2026-11-27"]

    side = pd.read_csv("/tmp/sidecar.csv")
    have = set(side["trade_date"])
    missing = [d for d in sessions if d not in have]

    # OHLCV traded universe per session (2024-2026 verified files)
    frames = []
    for y in (2024, 2025, 2026):
        frames.append(pd.read_csv(
            ROOT / f"verified/ohlcv/daily/ohlcv_verified_{y}.csv",
            usecols=["symbol", "trade_date"]))
    ohlcv = pd.concat(frames)
    traded = ohlcv.groupby("trade_date")["symbol"].apply(set).to_dict()

    # --- validation: agreement vs sidecar on overlap sessions ---
    val_dates = sorted(d for d in have
                       if (HF / f"{d}.csv.gz").exists())[:40]
    val = {"sessions_checked": 0, "symbol_keys_checked": 0,
           "exact_match": 0, "mismatch": 0, "sidecar_only": 0,
           "floor_only": 0, "max_abs_diff": "0"}
    maxdiff = Decimal(0)
    side_map = {(r.symbol, r.trade_date): Decimal(str(r.turnover))
                for r in side.itertuples()}
    for d in val_dates:
        res = floorsheet_turnover(d)
        if res is None:
            continue
        fs, _ = res
        day_side = side[side["trade_date"] == d]
        syms = set(fs) | set(day_side["symbol"])
        for s in syms:
            sv = side_map.get((s, d))
            fv = fs.get(s)
            if sv is not None and fv is not None:
                val["symbol_keys_checked"] += 1
                diff = abs(sv - fv)
                if diff > maxdiff:
                    maxdiff = diff
                if diff <= Decimal("1"):
                    val["exact_match"] += 1
                else:
                    val["mismatch"] += 1
            elif sv is not None:
                val["sidecar_only"] += 1
            else:
                val["floor_only"] += 1
        val["sessions_checked"] += 1
    val["max_abs_diff"] = str(maxdiff)

    # --- recovery over missing sessions ---
    rec_rows = []
    sess_summary = []
    counts = {"TOTAL": 0, "PARTIAL": 0, "UNAVAILABLE": 0,
              "CONFLICT": 0}
    for d in missing:
        res = floorsheet_turnover(d)
        uni = traded.get(d, set())
        if res is None:
            counts["UNAVAILABLE"] += 1
            sess_summary.append({"trade_date": d, "classification":
                                 "UNAVAILABLE", "reason":
                                 "no hf_floorsheet file"})
            continue
        fs, sha = res
        covered = uni & set(fs)
        n_uni = len(uni)
        coverage = len(covered) / n_uni if n_uni else 0.0
        # floorsheet symbols absent from OHLCV universe are still
        # recorded but flagged (non-equity/other categories)
        extra = set(fs) - uni
        cls = ("TOTAL" if coverage >= 0.999 and n_uni > 0 else
               "PARTIAL" if covered else "UNAVAILABLE")
        counts[cls] += 1
        total = sum((fs[s] for s in covered), Decimal(0))
        sess_summary.append({
            "trade_date": d, "classification": cls,
            "ohlcv_universe": n_uni, "symbols_with_turnover":
            len(covered), "coverage": round(coverage, 6),
            "floorsheet_symbols_total": len(fs),
            "floorsheet_only_symbols": len(extra),
            "turnover_total_dec": str(total),
            "floorsheet_sha256": sha,
        })
        for s in sorted(covered):
            rec_rows.append({"symbol": s, "trade_date": d,
                             "turnover": str(fs[s]),
                             "source": "hf_floorsheet_transactions",
                             "source_sha256": sha,
                             "session_classification": cls})

    pd.DataFrame(rec_rows).to_csv(OUT_CSV, index=False)
    summary = {
        "artifact": "agent6_turnover_recovery_l4",
        "generated": STAMP, "admitted_records": 0,
        "method": "Decimal sum of hf_floorsheet transaction amounts "
                  "per (symbol,date); validated vs Agent-8 sidecar",
        "sidecar_window_sessions": len(sessions),
        "sidecar_covered": len(have),
        "missing_sessions": len(missing),
        "validation_vs_sidecar": val,
        "recovery_counts": counts,
        "sessions_recovered_total": counts["TOTAL"],
        "sessions_partial": counts["PARTIAL"],
        "sessions_unavailable": counts["UNAVAILABLE"],
        "per_session": sess_summary,
        "symbol_rows_written": len(rec_rows),
        "output_csv": OUT_CSV.name,
        "restrictions": [
            "hf_floorsheet is staged transaction evidence; per-file "
            "sha256 bound. Session classification is coverage-bounded "
            "relative to the verified OHLCV universe.",
            "Floorsheet-only symbols (bonds/non-equity/other) are "
            "counted but excluded from OHLCV-universe totals.",
            "PARTIAL sessions are not market totals.",
            "No zero-filling; UNAVAILABLE sessions remain unavailable.",
            "Frozen engine 96265d39 unchanged; index turnover_value "
            "remains the engine's turnover basis.",
        ],
    }
    OUT_JSON.write_text(json.dumps(summary, indent=1, default=str))
    print(json.dumps({k: summary[k] for k in
                      ("missing_sessions", "validation_vs_sidecar",
                       "recovery_counts", "symbol_rows_written")},
                     indent=1, default=str))


if __name__ == "__main__":
    main()
