"""Join Issue-5 gap keys with floorsheet symbol presence (2024+).

Reads the scanner repo's gap-key/lifecycle/calendar join
(../nepse-elite-ai-scanner-pro/data/reports/gap_key_lifecycle_calendar_join_*.csv),
builds per-date traded-symbol sets from the staged HF floorsheet archive
(data/staging/hf_floorsheet/) and the yonepse gap+tail fills
(data/staging/yonepse_floorsheet_{gaps,tail}/ + stocks.json), then classifies
each 2024+ gap key:

- FLOORSHEET_SYMBOL_PRESENT_OHLCV_MISSING : symbol traded per floorsheet but
  no OHLCV bar in either pinned source -> real missing-data defect candidate
- NO_FLOORSHEET_TRADES_EXPECTED_GAP       : session open, symbol absent from
  floorsheet -> legitimate no-trade gap
- OUTSIDE_FLOORSHEET_COVERAGE             : date not covered by either archive
- PRE_2024_NO_FLOORSHEET_SOURCE           : gap predates floorsheet coverage

Review-only; admitted=0.
"""
import argparse
import csv
import gzip
import io
import json
from collections import Counter
from pathlib import Path

HF_FS = "data/staging/hf_floorsheet"
YONEPSE_GAPS = "data/staging/yonepse_floorsheet_gaps"
YONEPSE_TAIL = "data/staging/yonepse_floorsheet_tail"
MAZINOD13_FS = "data/staging/mazinod13_floorsheet"
JOIN_GLOB = "gap_key_lifecycle_calendar_join_*.csv"
SCANNER_REPORTS = "../nepse-elite-ai-scanner-pro/data/reports"


def hf_symbols(path):
    syms = set()
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("stock_symbol"):
                syms.add(r["stock_symbol"].strip())
    return syms


def mazinod13_symbols(path):
    syms = set()
    with path.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("stockSymbol"):
                syms.add(r["stockSymbol"].strip())
    return syms


def yonepse_symbols(path, id_to_symbol, stock_col="stockId"):
    d = json.loads(path.read_text())
    cols = d["columns"]
    si = cols.index(stock_col)
    return {id_to_symbol.get(str(t[si]), "?") for t in d["transactions"]}


def run(root, stamp):
    root = Path(root)
    scanner_reports = root / SCANNER_REPORTS
    join_files = sorted(scanner_reports.glob(JOIN_GLOB))
    if not join_files:
        raise SystemExit(f"no join file matching {JOIN_GLOB} in {scanner_reports}")
    join_path = join_files[-1]

    # floorsheet symbol sets: date -> set(symbol)
    fs_symbols = {}
    hf_dir = root / HF_FS
    for p in sorted(hf_dir.glob("*.csv.gz")):
        fs_symbols[p.name[:10]] = hf_symbols(p)

    stocks = json.loads((root / YONEPSE_GAPS / "stocks.json").read_text())
    id_to_symbol = {k: v.get("symbol", "?") for k, v in stocks.items()}
    for sub in (YONEPSE_GAPS, YONEPSE_TAIL):
        for p in sorted((root / sub).glob("202*.json")):
            try:
                fs_symbols[p.stem] = yonepse_symbols(p, id_to_symbol)
            except (OSError, json.JSONDecodeError):
                continue
    maz_dir = root / MAZINOD13_FS
    if maz_dir.is_dir():
        for p in sorted(maz_dir.glob("2026-*.csv")):
            try:
                fs_symbols[p.stem] = mazinod13_symbols(p)
            except (OSError, csv.Error):
                continue

    out_rows = []
    classes = Counter()
    with join_path.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            day = r["trade_date"]
            if day < "2024-01-01":
                cls = "PRE_2024_NO_FLOORSHEET_SOURCE"
                present = ""
            elif day not in fs_symbols:
                cls = "OUTSIDE_FLOORSHEET_COVERAGE"
                present = ""
            elif r["symbol"] in fs_symbols[day]:
                cls = "FLOORSHEET_SYMBOL_PRESENT_OHLCV_MISSING"
                present = "True"
            else:
                cls = "NO_FLOORSHEET_TRADES_EXPECTED_GAP"
                present = "False"
            classes[cls] += 1
            out_rows.append({**r, "floorsheet_symbol_present": present,
                             "floorsheet_presence_class": cls})

    csv_path = root / f"evidence/gap_key_floorsheet_presence_{stamp}.csv"
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(out_rows[0]))
    w.writeheader()
    w.writerows(out_rows)
    csv_path.write_bytes(buf.getvalue().encode())

    summary = {
        "kind": "gap_key_floorsheet_presence",
        "stamp": stamp,
        "join_input": str(join_path),
        "floorsheet_dates": len(fs_symbols),
        "gap_keys": len(out_rows),
        "classes": dict(classes),
        "admitted_records": 0,
        "canonical_promotion_allowed": False,
        "note": "FLOORSHEET_SYMBOL_PRESENT_OHLCV_MISSING keys traded per exchange floorsheet but lack an OHLCV bar in both pinned sources — priority candidates for missing-data resolution. NO_FLOORSHEET_TRADES_EXPECTED_GAP is consistent with a legitimate no-trade day.",
    }
    json_path = root / f"evidence/gap_key_floorsheet_presence_{stamp}.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "json": str(json_path.relative_to(root)),
            "classes": dict(classes)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
