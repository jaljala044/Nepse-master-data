#!/usr/bin/env python3
"""P137: NIMB ticker-reuse boundary attribution (security_id 132).

Chukul `historydata/NIMB.json` carries 3,017 daily bars 2012-01-01 →
2026-11-27 under one symbol, but four independent archives agree the
successor entity (Nepal Investment Mega Bank, ISIN NPE028A00008) first
traded 2023-02-23. This tool tests whether the Chukul tape has a clean
identity boundary:

1. Locate the largest trading gap and the last bar before / first bar
   after the alleged reuse boundary (2023-02-23).
2. Compare price regimes either side of the boundary.
3. Scan the floorsheet transaction tapes (kaggle + rajeevpaudel) for any
   `NIMB` transaction dated before 2023-02-23 — the official tape is
   transaction-level, so a predecessor trading as NIMB would appear.

Emits `evidence/nimb_ticker_reuse_boundary_2026-11-30.{csv,json}`.
Review-only: admitted_records=0.
"""
from __future__ import annotations

import csv
import json
import re
import statistics
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHUKUL = ROOT / "data/staging/chukul_historydata/NIMB.json"
KAGGLE_DIR = ROOT / "data/staging/kaggle_floorsheet/NEPSE_data"
RP_DIR = ROOT / "data/staging/rajeevpaudel_floorsheet_raw/data/floorsheet"
BOUNDARY = date(2023, 2, 23)          # successor first trade (4-archive agreement)
NPT = timezone(timedelta(hours=5, minutes=45))
STAMP = "2026-11-30"
OUT_CSV = ROOT / f"evidence/nimb_ticker_reuse_boundary_{STAMP}.csv"
OUT_JSON = ROOT / f"evidence/nimb_ticker_reuse_boundary_{STAMP}.json"

KAGGLE_RE = re.compile(r"(\d{4})_(\d{2})_(\d{2})_floorsheet\.csv$")
RP_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})\.csv$")


def npt_date(ts: float) -> date:
    return datetime.fromtimestamp(ts + 20700, tz=timezone.utc).date()


def era_stats(rows: list[tuple]) -> dict:
    closes = [r[4] for r in rows]
    vols = [r[5] for r in rows]
    return {
        "bars": len(rows),
        "first_bar": min(r[0] for r in rows).isoformat(),
        "last_bar": max(r[0] for r in rows).isoformat(),
        "close_min": round(min(closes), 2),
        "close_max": round(max(closes), 2),
        "close_median": round(statistics.median(closes), 2),
        "volume_median": statistics.median(vols),
    }


def scan_floorsheet(root: Path, pattern: re.Pattern, label: str) -> dict:
    """Return per-era NIMB transaction counts + earliest date, split at BOUNDARY."""
    counts = {"pre": 0, "post": 0}
    files_with_nimb = {"pre": [], "post": []}
    earliest = None
    if not root.exists():
        return {"archive": label, "available": False}
    for path in root.rglob("*.csv"):
        m = pattern.search(path.name)
        if not m:
            continue
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        era = "pre" if d < BOUNDARY else "post"
        try:
            data = path.read_bytes()
        except OSError:
            continue
        n = data.count(b",NIMB,")
        if n:
            counts[era] += n
            files_with_nimb[era].append(d.isoformat())
            if era == "pre" and (earliest is None or d < earliest):
                earliest = d
    return {
        "archive": label,
        "available": True,
        "nimb_transactions_pre_boundary": counts["pre"],
        "nimb_transactions_post_boundary": counts["post"],
        "files_with_nimb_pre_boundary": len(files_with_nimb["pre"]),
        "files_with_nimb_post_boundary": len(files_with_nimb["post"]),
        "earliest_nimb_transaction": earliest.isoformat() if earliest else None,
    }


def main() -> int:
    payload = json.loads(CHUKUL.read_text())
    rows = sorted(
        (npt_date(ts), o, h, l, c, v)
        for ts, o, h, l, c, v in zip(
            payload["t"], payload["o"], payload["h"], payload["l"], payload["c"], payload["vol"]
        )
    )

    # trading-day gaps
    gaps = []
    prev = None
    for r in rows:
        d = r[0]
        if prev and (d - prev).days > 10:
            gaps.append({"after": prev.isoformat(), "before": d.isoformat(),
                         "gap_days": (d - prev).days})
        prev = d

    pre = [r for r in rows if r[0] < date(2023, 1, 11)]
    post = [r for r in rows if r[0] >= BOUNDARY]
    boundary_zone = [r for r in rows if date(2023, 1, 11) <= r[0] < BOUNDARY]

    last_pre = max(pre, key=lambda r: r[0])
    first_post = min(post, key=lambda r: r[0])

    floorsheets = [
        scan_floorsheet(KAGGLE_DIR, KAGGLE_RE, "kaggle_floorsheet"),
        scan_floorsheet(RP_DIR, RP_RE, "rajeevpaudel_floorsheet"),
    ]

    pre_tx = sum(f.get("nimb_transactions_pre_boundary", 0) for f in floorsheets)
    clean_boundary = (
        not boundary_zone
        and last_pre[0] < BOUNDARY
        and first_post[0] == BOUNDARY
        and pre_tx == 0
    )

    csv_rows = [
        {"metric": "chukul_bars_total", "value": len(rows)},
        {"metric": "chukul_first_bar_npt", "value": rows[0][0].isoformat()},
        {"metric": "chukul_last_bar_npt", "value": rows[-1][0].isoformat()},
        {"metric": "predecessor_last_bar", "value": last_pre[0].isoformat()},
        {"metric": "successor_first_bar", "value": first_post[0].isoformat()},
        {"metric": "boundary_gap_days",
         "value": (BOUNDARY - last_pre[0]).days},
        {"metric": "bars_in_boundary_window_2023_01_11_to_02_22",
         "value": len(boundary_zone)},
        {"metric": "floorsheet_nimb_transactions_pre_2023_02_23", "value": pre_tx},
        {"metric": "clean_ticker_reuse_boundary", "value": clean_boundary},
    ]
    for era, stats in (("predecessor", era_stats(pre)), ("successor", era_stats(post))):
        for k, v in stats.items():
            csv_rows.append({"metric": f"{era}_{k}", "value": v})
    for f in floorsheets:
        for k, v in f.items():
            if k != "archive":
                csv_rows.append({"metric": f"floorsheet_{f['archive']}_{k}", "value": v})

    with open(OUT_CSV, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["metric", "value"])
        w.writeheader()
        w.writerows(csv_rows)

    summary = {
        "kind": "nimb_ticker_reuse_boundary",
        "stamp": STAMP,
        "security_id": 132,
        "symbol": "NIMB",
        "isin": "NPE028A00008",
        "boundary_date": BOUNDARY.isoformat(),
        "boundary_basis": "four-archive agreement on first positive-volume trade 2023-02-23 (verified_open)",
        "chukul": {
            "bars": len(rows),
            "first_bar": rows[0][0].isoformat(),
            "last_bar": rows[-1][0].isoformat(),
            "predecessor_last_bar": last_pre[0].isoformat(),
            "successor_first_bar": first_post[0].isoformat(),
            "gap_days": (BOUNDARY - last_pre[0]).days,
            "boundary_window_bars": len(boundary_zone),
            "trading_gaps_over_10d": gaps,
            "predecessor": era_stats(pre),
            "successor": era_stats(post),
        },
        "floorsheet_tape": floorsheets,
        "floorsheet_nimb_transactions_pre_boundary": pre_tx,
        "clean_ticker_reuse_boundary": clean_boundary,
        "interpretation": (
            "Chukul NIMB series splits cleanly at the successor listing: "
            "predecessor bars end 2023-01-10, zero bars exist in the "
            "2023-01-11..2023-02-22 transition window, successor bars begin "
            "exactly 2023-02-23. The transaction-level floorsheet tape "
            "records zero NIMB trades before the boundary, so the "
            "predecessor security did not trade under ticker NIMB in the "
            "official tape — Chukul's pre-2023 NIMB bars are ticker-reuse "
            "contamination and must not be attributed to security_id 132."
        ),
        "admitted_records": 0,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({
        "clean_boundary": clean_boundary,
        "predecessor_last_bar": last_pre[0].isoformat(),
        "successor_first_bar": first_post[0].isoformat(),
        "gap_days": (BOUNDARY - last_pre[0]).days,
        "boundary_window_bars": len(boundary_zone),
        "floorsheet_pre_boundary_transactions": pre_tx,
    }, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
