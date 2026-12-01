#!/usr/bin/env python3
"""P144 — identity-boundary continuity + archive-disagreement reconciliation.

Review-only analysis over staged archives. Emits JSON evidence; never mutates
source data, never promotes records. admitted_records=0 semantics.

Inputs (all local, gitignored staging + committed sweep evidence):
  - data/staging/chukul_historydata/<SYMBOL>.json  (Chukul OHLCV history)
  - evidence/p131_lifecycle_first_trade_sweep_2026-11-30/symbol_level_first_trade_sweep.csv
  - data/reference security identity master (scanner-derived CSV copy)

Chukul bar timestamps are 18:15 UTC => trading_date = UTC date + 1 day.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGING = ROOT / "data" / "staging"
SWEEP = ROOT / "evidence" / "p131_lifecycle_first_trade_sweep_2026-11-30" / "symbol_level_first_trade_sweep.csv"
IDENTITY = ROOT / "evidence" / "security_identity_lifecycle_master_2026-11-29.csv"
OUT = ROOT / "evidence" / "p144_identity_boundary_reconciliation_2026-12-01.json"

IDENTITY_BOUNDARY = ["CZBIL", "GBIME", "JBBL", "KBL", "MNBBL", "PCBL", "SADBL", "SANIMA"]
ARCHIVE_SOURCES = ["chukul", "menace", "aabishkar2", "kaggle_zeuton", "sharehub_monthly_ltp"]
# Lineage groups from AGENTS.md / prior audits: zeuton replicates ShareSansar;
# sharesansar fabricates non-session bars. Counted as non-independent.
LINEAGE_GROUPS = {
    "sharesansar": "sharesansar_lineage",
    "zeuton": "sharesansar_lineage",
}


def trading_date(ts: float) -> str:
    return (dt.datetime.fromtimestamp(ts, dt.timezone.utc) + dt.timedelta(days=1)).date().isoformat()


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_chukul(symbol: str) -> dict | None:
    path = STAGING / "chukul_historydata" / f"{symbol}.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text())
    rows = sorted(
        zip((trading_date(t) for t in data["t"]), data["o"], data["c"], data["vol"]),
        key=lambda r: r[0],
    )
    return {"rows": rows, "sha256": sha256(path)}


def boundary_window(rows: list, target: str, window: int = 3) -> dict:
    dates = [r[0] for r in rows]
    on = [i for i, d in enumerate(dates) if d == target]
    if not on:
        # nearest sessions around target
        before = [i for i, d in enumerate(dates) if d < target]
        after = [i for i, d in enumerate(dates) if d > target]
        i = (before[-1] if before else None, after[0] if after else None)
        exact = False
    else:
        i = (on[0] - 1, on[0] + 1)
        exact = True
    lo = max(0, (i[0] if isinstance(i[0], int) else 0) - window + 1)
    hi = min(len(rows), (i[1] if isinstance(i[1], int) else len(rows)) + window)
    seg = rows[lo:hi]
    closes = [r[2] for r in seg]
    jump = max(
        (abs(closes[k + 1] - closes[k]) / closes[k] for k in range(len(closes) - 1) if closes[k]),
        default=0.0,
    )
    return {
        "target_date": target,
        "bar_on_target": exact,
        "window": [{"date": r[0], "open": r[1], "close": r[2], "volume": r[3]} for r in seg],
        "max_close_jump_pct": round(jump * 100, 3),
    }


def analyze_identity_case(symbol: str, start: str) -> dict:
    loaded = load_chukul(symbol)
    if not loaded:
        return {"symbol": symbol, "error": "chukul_history_missing"}
    rows = loaded["rows"]
    dates = sorted({r[0] for r in rows})
    gaps = []
    prev = None
    for d in dates:
        if prev:
            gap = (dt.date.fromisoformat(d) - dt.date.fromisoformat(prev)).days
            if gap > 10:
                gaps.append({"from": prev, "to": d, "days": gap})
        prev = d
    win = boundary_window(rows, start)
    before = [d for d in dates if d < start]
    after = [d for d in dates if d >= start]
    continuous = bool(before and after) and (
        dt.date.fromisoformat(after[0]) - dt.date.fromisoformat(before[-1])
    ).days <= 10
    return {
        "symbol": symbol,
        "exchange_trading_start": start,
        "chukul_first_bar": dates[0],
        "chukul_last_bar": dates[-1],
        "chukul_bars": len(dates),
        "chukul_sha256": loaded["sha256"],
        "sessions_before_start": len(before),
        "sessions_on_or_after_start": len(after),
        "continuous_through_start": continuous,
        "gap_gt10d": gaps,
        "boundary_window": win,
        "classification": (
            "CONTINUOUS_TRADING_THROUGH_EXCHANGE_START"
            if continuous and win["max_close_jump_pct"] < 20
            else "REVIEW_REQUIRED"
        ),
        "note": (
            "Bars exist on sessions immediately before and after the exchange "
            "tradingStartDate with no boundary gap and no price discontinuity; "
            "consistent with entity continuity (corporate event, not first "
            "trade). Does NOT prove first executed trade — pre-coverage history "
            "and primary continuity notice remain missing."
        ),
    }


def analyze_disagreement(symbol: str, row: dict) -> dict:
    raw = row.get("independent_first_dates") or "{}"
    try:
        dates = json.loads(raw)
    except json.JSONDecodeError:
        dates = {}
    parsed = {k: v for k, v in dates.items() if isinstance(v, str) and v}
    values = sorted(set(parsed.values()))
    spread_days = None
    if len(values) >= 2:
        spread_days = (dt.date.fromisoformat(values[-1]) - dt.date.fromisoformat(values[0])).days
    # Lineage-collapsed view: drop sharesansar/zeuton (ShareSansar lineage)
    lineage_free = {k: v for k, v in parsed.items() if LINEAGE_GROUPS.get(k) != "sharesansar_lineage"}
    lf_values = sorted(set(lineage_free.values()))
    drivers = []
    if len(values) <= 1:
        drivers.append("single_or_no_independent_date")
    if spread_days is not None and spread_days > 365:
        drivers.append("coverage_boundary_divergence")
    if "sharesansar" in parsed and parsed.get("sharesansar") != min(values, default=None):
        drivers.append("sharesansar_outlier_lineage")
    if len(lf_values) <= 1 and len(values) > 1:
        drivers.append("agreement_only_after_lineage_collapse")
    if not drivers:
        drivers.append("genuine_date_conflict")
    return {
        "symbol": symbol,
        "archive_first_dates": parsed,
        "distinct_dates": values,
        "spread_days": spread_days,
        "lineage_free_dates": lf_values,
        "independent_agree_count_reported": row.get("independent_agree_count"),
        "disagreement_drivers": drivers,
        "resolution_path": (
            "NEEDS_PRIMARY_OR_INDEPENDENT_ADJUDICATION"
        ),
    }


def main() -> int:
    sweep_rows = {r["symbol"]: r for r in csv.DictReader(SWEEP.open())}
    identity = {r["symbol"]: r for r in csv.DictReader(IDENTITY.open())}

    identity_cases = []
    for sym in IDENTITY_BOUNDARY:
        start = (identity.get(sym) or {}).get("classification_trading_start_date") or ""
        case = analyze_identity_case(sym, start)
        case["tier"] = "LIFECYCLE_IDENTITY_BOUNDARY_REVIEW"
        case["isin"] = (identity.get(sym) or {}).get("isin")
        case["security_id"] = (identity.get(sym) or {}).get("security_id")
        identity_cases.append(case)

    # All 62 unverified symbols from the sweep (lifecycle_evidence_status)
    unverified = [s for s, r in sweep_rows.items() if r.get("lifecycle_evidence_status") == "unverified"]
    disagreements = [analyze_disagreement(s, sweep_rows[s]) for s in sorted(unverified)]

    result = {
        "artifact": "p144_identity_boundary_reconciliation",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "admitted_records": 0,
        "production_eligible": False,
        "methodology": (
            "Chukul trading_date = UTC+1d; continuity = sessions on both sides of "
            "exchange tradingStartDate with <=10d boundary gap and <20% max close "
            "jump in window; disagreement drivers are diagnostic labels only."
        ),
        "identity_boundary_cases": identity_cases,
        "archive_disagreement_cases": disagreements,
        "summary": {
            "identity_cases": len(identity_cases),
            "identity_continuous": sum(1 for c in identity_cases if c.get("classification") == "CONTINUOUS_TRADING_THROUGH_EXCHANGE_START"),
            "unverified_total": len(unverified),
            "driver_counts": {},
        },
    }
    from collections import Counter
    for d in disagreements:
        for drv in d["disagreement_drivers"]:
            result["summary"]["driver_counts"][drv] = result["summary"]["driver_counts"].get(drv, 0) + 1

    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(result["summary"], indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
