"""Extract ShareSansar/Chukul OHLCV from staged payloads for 2015-01-01+.

Reads the already-pulled per-symbol JSON captures and writes
year-partitioned CSVs under data/staging/ (gitignored bulk staging):

  data/staging/chukul_historydata/<SYM>.json      -> chukul_ohlcv_YYYY.csv
  data/staging/sharesansar_history/<SYM>.json     -> sharesansar_ohlcv_YYYY.csv

Chukul timestamps are epoch seconds; converted to Asia/Kathmandu date
(UTC+5:45) which lands on the NPT trading date. Chukul historydata is
treated as unadjusted; ShareSansar price basis is not confirmed, so it is
marked raw/unverified. All rows are UNVERIFIED_SOURCE_ONLY staging — no
admission effect.
"""
import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
START = "2015-01-01"
NPT = timezone(timedelta(hours=5, minutes=45))

CHUKUL_DIR = ROOT / "data/staging/chukul_historydata"
SHARE_DIR = ROOT / "data/staging/sharesansar_history"
CHUKUL_OUT = ROOT / "data/staging/chukul_ohlcv_2015_2026"
SHARE_OUT = ROOT / "data/staging/sharesansar_ohlcv_2015_2026"
REPORT = ROOT / "reports/source_ohlcv_pull_2015_summary.json"


def _num(v):
    try:
        if v is None or v == "":
            return ""
        f = float(v)
        return int(f) if f.is_integer() else f
    except (TypeError, ValueError):
        return ""


def _write_years(rows_by_year, out_dir, header, prefix):
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for year, rows in sorted(rows_by_year.items()):
        p = out_dir / f"{prefix}_{year}.csv"
        with open(p, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        counts[year] = len(rows)
    return counts


def extract_chukul():
    rows_by_year = defaultdict(list)
    symbols = set()
    dates = []
    for p in sorted(CHUKUL_DIR.glob("*.json")):
        sym = p.stem.upper()
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        t = d.get("t") or []
        o = d.get("o") or []
        h = d.get("h") or []
        l = d.get("l") or []
        c = d.get("c") or []
        vol = d.get("vol") or []
        amt = d.get("amt") or []
        n = len(t)
        for i in range(n):
            try:
                ts = float(t[i])
            except (TypeError, ValueError):
                continue
            try:
                day = datetime.fromtimestamp(ts, tz=NPT).date().isoformat()
            except (OverflowError, OSError, ValueError):
                continue
            if day < START:
                continue
            def col(arr, idx=i):
                return arr[idx] if idx < len(arr) else None
            row = [sym, day, _num(col(o)), _num(col(h)), _num(col(l)),
                   _num(col(c)), _num(col(vol)), _num(col(amt)),
                   "unadjusted", "chukul_historydata", p.name,
                   "UNVERIFIED_SOURCE_ONLY"]
            rows_by_year[day[:4]].append(row)
            symbols.add(sym)
            dates.append(day)
    header = ["symbol", "trade_date", "open", "high", "low", "close",
              "volume", "amount", "price_basis", "source_id",
              "provenance_ref", "verification_status"]
    counts = _write_years(rows_by_year, CHUKUL_OUT, header, "chukul_ohlcv")
    return {"rows": sum(counts.values()), "symbols": len(symbols),
            "min_date": min(dates) if dates else None,
            "max_date": max(dates) if dates else None,
            "year_partitions": counts, "output_dir": str(CHUKUL_OUT)}


def extract_sharesansar():
    rows_by_year = defaultdict(list)
    symbols = set()
    dates = []
    for p in sorted(SHARE_DIR.glob("*.json")):
        sym = p.stem.upper()
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        for r in d.get("rows") or []:
            if not r or len(r) < 10:
                continue
            day = str(r[0])[:10]
            if day < START:
                continue
            row = [sym, day, _num(r[1]), _num(r[2]), _num(r[3]), _num(r[4]),
                   _num(r[5]), _num(r[6]), _num(r[7]), _num(r[8]),
                   "raw", "sharesansar_history", p.name,
                   "UNVERIFIED_SOURCE_ONLY"]
            rows_by_year[day[:4]].append(row)
            symbols.add(sym)
            dates.append(day)
    header = ["symbol", "trade_date", "open", "high", "low", "close",
              "ltp", "vwap", "volume", "turnover", "price_basis",
              "source_id", "provenance_ref", "verification_status"]
    counts = _write_years(rows_by_year, SHARE_OUT, header,
                          "sharesansar_ohlcv")
    return {"rows": sum(counts.values()), "symbols": len(symbols),
            "min_date": min(dates) if dates else None,
            "max_date": max(dates) if dates else None,
            "year_partitions": counts, "output_dir": str(SHARE_OUT)}


def main():
    ch = extract_chukul()
    sh = extract_sharesansar()
    result = {
        "generated_at": "2026-11-29",
        "start_date": START,
        "sources": {"chukul": ch, "sharesansar": sh},
        "note": ("staged-payload extraction only; chukul=NPT-converted "
                 "unadjusted OHLCV+amount, sharesansar=raw OHLC+ltp/vwap/"
                 "turnover with unconfirmed price basis; all rows "
                 "UNVERIFIED_SOURCE_ONLY"),
    }
    REPORT.write_text(json.dumps(result, indent=2))
    print(json.dumps({k: {kk: v[kk] for kk in
                          ("rows", "symbols", "min_date", "max_date")}
                      for k, v in result["sources"].items()}, indent=2))


if __name__ == "__main__":
    main()
