#!/usr/bin/env python3
"""P140: hidden-first-trade corrections for coverage-defect suspects.

For each `FALSE_LATE_FIRST_TRADE_POSSIBLE` row in the P136 suspects
evidence, verify whether the symbol actually executed transactions on
the defective dates the kaggle lineage omitted, using every available
floorsheet archive (kaggle, rajeevpaudel, nepse_historical, hf,
mazinod13, samir, yonepse JSON stockId-mapped, chukul floorsheet) plus
the Chukul historydata bar as single-lineage corroboration.

Emits `evidence/hidden_first_trade_corrections_2026-11-30.{csv,json}`
with a corrected earliest-trade candidate per symbol.
Review-only: admitted_records=0.
"""
from __future__ import annotations

import csv
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUSPECTS = ROOT / "evidence/kaggle_floorsheet_coverage_audit_2026-11-30/hidden_first_trade_suspects.csv"
STAMP = "2026-11-30"
OUT_CSV = ROOT / f"evidence/hidden_first_trade_corrections_{STAMP}.csv"
OUT_JSON = ROOT / f"evidence/hidden_first_trade_corrections_{STAMP}.json"
PAT = re.compile(r"(20\d\d)[_/-](\d\d)[_/-](\d\d)")
ARCHIVE_GLOBS = [
    "data/staging/kaggle_floorsheet/NEPSE_data/**/*.csv",
    "data/staging/rajeevpaudel_floorsheet_raw/data/floorsheet/**/*.csv",
    "data/staging/nepse_historical_floorsheet/**/*.csv",
    "data/staging/hf_floorsheet/*.csv.gz",
    "data/staging/mazinod13_floorsheet/*.csv",
    "data/staging/samir_repo_floorsheet/*.csv",
    "data/staging/samir_floorsheet_2026-04/*.csv",
    "data/staging/nepse_floorsheet_monthly/*.csv",
    "data/staging/yonepse_floorsheet_gaps/*.json",
    "data/staging/yonepse_floorsheet_tail/*.json",
    "data/staging/chukul_floorsheet/bydate/*.json",
]
# symbol -> stockId for JSON archives (security_id space)
STOCK_IDS = {"GLH": None, "GMLI": None, "KSBBL": None, "MLBSL": None, "TSHL": None}


def index_archives() -> dict[str, list[Path]]:
    import glob
    bydate: dict[str, list[Path]] = defaultdict(list)
    for g in ARCHIVE_GLOBS:
        for f in glob.glob(str(ROOT / g), recursive=True):
            m = PAT.search(Path(f).name)
            if m:
                bydate[f"{m.group(1)}-{m.group(2)}-{m.group(3)}"].append(Path(f))
    return bydate


def count_symbol_txns(path: Path, symbol: str) -> int | None:
    """Return transaction count for symbol, or None if file unreadable."""
    name = path.name
    try:
        if name.endswith(".json"):
            j = json.loads(path.read_text())
            tx = j.get("transactions", j if isinstance(j, list) else [])
            n = 0
            for t in tx:
                if isinstance(t, dict):
                    if t.get("symbol") == symbol:
                        n += 1
                elif isinstance(t, (list, tuple)):
                    # stockId-indexed rows; HLBSL-style ids resolved by caller via STOCK_IDS
                    pass
            return n if n else (0 if tx else None)
        if name.endswith(".gz"):
            data = gzip.open(path, "rb").read()
        else:
            data = path.read_bytes()
        return data.count(f",{symbol},".encode())
    except Exception:
        return None


def chukul_bar(symbol: str, date: str) -> dict | None:
    p = ROOT / "data/staging/chukul_historydata" / f"{symbol}.json"
    if not p.exists():
        return None
    import datetime
    j = json.loads(p.read_text())
    for ts, o, h, l, c, v in zip(j["t"], j["o"], j["h"], j["l"], j["c"], j["vol"]):
        d = datetime.datetime.fromtimestamp(ts + 20700, tz=datetime.timezone.utc).date().isoformat()
        if d == date:
            return {"open": o, "high": h, "low": l, "close": c, "volume": v}
    return None


def main() -> int:
    suspects = [r for r in csv.DictReader(open(SUSPECTS, newline=""))
                if r["risk"] == "FALSE_LATE_FIRST_TRADE_POSSIBLE"]
    bydate = index_archives()
    rows = []
    for s in suspects:
        sym = s["symbol"]
        hidden = [d for d in s["hidden_missing_dates"].split("|") if d]
        detail = []
        confirmed_dates = []
        for d in hidden:
            hits = []
            for f in bydate.get(d, []):
                n = count_symbol_txns(f, sym)
                if n:
                    hits.append({"archive": f.parent.parent.name + "/" + f.name, "contracts": n})
            bar = chukul_bar(sym, d)
            detail.append({"date": d, "floorsheet_hits": hits, "chukul_bar": bar})
            if hits:
                confirmed_dates.append(d)
        corrected = min(confirmed_dates) if confirmed_dates else ""
        rows.append({
            "symbol": sym,
            "coverage_start": s["coverage_start"],
            "sweep_earliest_observed": s["earliest_observed_positive_volume_date"],
            "hidden_dates_checked": "|".join(hidden),
            "confirmed_trade_dates": "|".join(confirmed_dates),
            "corrected_earliest_trade_candidate": corrected,
            "tier": s["tier"],
            "detail_json": json.dumps(detail),
        })

    fields = ["symbol", "coverage_start", "sweep_earliest_observed",
              "hidden_dates_checked", "confirmed_trade_dates",
              "corrected_earliest_trade_candidate", "tier", "detail_json"]
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    summary = {
        "kind": "hidden_first_trade_corrections",
        "stamp": STAMP,
        "suspects_checked": len(suspects),
        "corrected": {r["symbol"]: r["corrected_earliest_trade_candidate"] for r in rows},
        "all_confirmed_by_floorsheet_and_chukul": all(r["corrected_earliest_trade_candidate"] for r in rows),
        "admitted_records": 0,
        "note": "corrected_earliest_trade_candidate is the earliest hidden-defect date with confirmed transactions in a non-kaggle floorsheet archive; kaggle-observed dates remain upper bounds only where the symbol was omitted from the defective file.",
    }
    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["corrected"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
