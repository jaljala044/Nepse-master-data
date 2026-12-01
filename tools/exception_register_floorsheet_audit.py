"""Audit smc-data OHLCV exception registers against NEPSE-origin floorsheets.

For every row in nepse-smc-data reference/*ohlc_exception_register*.csv and
P443_EXCEPTIONAL*.csv, reconstruct per-symbol session stats from the staged
floorsheet archives and compare field-by-field:

  - high/low: exact extrema over all contracts
  - close: session VWAP excluding odd-lot contracts (quantity < 10) — the
    convention proven in docs/P129 (archive "close" == VWAP ex-odd-lot)
  - volume: sum(quantity) over all contracts
  - open: rate of the lowest Transact.No contract (ordering assumption —
    validated ~96% on 2025-07-28 probe; flagged ORDERING_ASSUMED)

Floorsheet coverage: kaggle/nepse_historical_floorsheet 2014-05 -> 2026-04,
HF archive 2024-01 -> 2026-08 (same NEPSE-official upstream lineage).

Review-only: emits evidence CSV+JSON; mutates nothing.
"""
import argparse
import csv
import gzip
import json
import hashlib
from collections import defaultdict
from pathlib import Path

KAGGLE = Path("data/staging/nepse_historical_floorsheet")
HF = Path("data/staging/hf_floorsheet")
TOL = 0.02


def floorsheet_path(day):
    y, m, d = day.split("-")
    kg = KAGGLE / y / f"{y}_{m}_{d}_floorsheet.csv"
    if kg.is_file():
        return kg, "kaggle_historical"
    hf = HF / f"{day}.csv.gz"
    if hf.is_file():
        return hf, "hf"
    return None, None


def symbol_stats(path, kind, symbol):
    """Return dict of session stats for one symbol, or None if absent."""
    q_all = q_lot = 0.0
    amt_lot = 0.0
    rates = []
    contracts = []
    n = 0
    if kind == "hf":
        op = gzip.open(path, "rt", encoding="utf-8-sig", newline="")
        rows = csv.DictReader(op)
        symcol, qcol, rcol, acol, ccol = ("stock_symbol", "quantity", "rate",
                                        "amount", "contract_no")
    else:
        op = open(path, newline="", encoding="utf-8-sig")
        rows = csv.DictReader(op)
        symcol, qcol, rcol, acol, ccol = ("Symbol", "Quantity", "Rate",
                                        "Amount", "Transact. No.")
    with op:
        for r in rows:
            if (r.get(symcol) or "").strip() != symbol:
                continue
            try:
                q = float(r[qcol] or 0)
                rate = float(r[rcol] or 0)
            except ValueError:
                continue
            n += 1
            q_all += q
            rates.append(rate)
            contracts.append((str(r[ccol]), rate))
            if q >= 10:
                q_lot += q
                amt_lot += rate * q
    if n == 0:
        return None
    contracts.sort()
    return {
        "n_contracts": n,
        "volume": q_all,
        "high": max(rates),
        "low": min(rates),
        "vwap_ex_oddlot": (amt_lot / q_lot) if q_lot else None,
        "open_first_contract": contracts[0][1],
        "close_last_contract": contracts[-1][1],
    }


def close(a, b):
    return a is not None and b is not None and abs(a - b) <= TOL


def run(root, smc_root, stamp):
    root = Path(root)
    ev = root / "evidence"
    registers = sorted(Path(smc_root).glob("reference/*ohlc_exception_register*.csv"))
    registers += sorted(Path(smc_root).glob("reference/P443_EXCEPTIONAL*.csv"))
    out_rows = []
    stats = defaultdict(int)
    cache = {}
    for reg in registers:
        with open(reg, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                sym, day = row["symbol"].strip(), row["date"].strip()
                flag = row.get("flag", "")
                try:
                    o, h, l, c = (float(row[k]) for k in ("open", "high", "low", "close"))
                    v = float(row["volume"]) if row.get("volume") not in (None, "") else None
                except (ValueError, KeyError):
                    stats["unparseable_register_row"] += 1
                    continue
                key = (day, sym)
                if key not in cache:
                    path, kind = floorsheet_path(day)
                    cache[key] = (symbol_stats(path, kind, sym) if path else None, kind or "NO_FLOORSHEET_FILE")
                fs, src = cache[key]
                if fs is None:
                    verdict = "NO_FLOORSHEET_COVERAGE" if src == "NO_FLOORSHEET_FILE" else "SYMBOL_ABSENT_FROM_FLOORSHEET"
                    stats[verdict] += 1
                    out_rows.append({"register": reg.name, "symbol": sym, "date": day,
                                     "flag": flag, "verdict": verdict})
                    continue
                checks = {
                    "high": close(fs["high"], h),
                    "low": close(fs["low"], l),
                    "close_vwap": close(fs["vwap_ex_oddlot"], c),
                    "volume": close(fs["volume"], v),
                    "open_first_contract": close(fs["open_first_contract"], o),
                    "close_last_contract": close(fs["close_last_contract"], c),
                }
                n_match = sum(v for k, v in checks.items() if k != "close_last_contract") + checks["close_last_contract"]
                if checks["close_vwap"] or checks["close_last_contract"]:
                    close_ok = True
                else:
                    close_ok = False
                if checks["high"] and checks["low"] and close_ok and checks["volume"] and checks["open_first_contract"]:
                    verdict = "FLOORSHEET_FULL_MATCH"
                elif checks["high"] and checks["low"] and close_ok and checks["volume"]:
                    verdict = "FLOORSHEET_HLCV_MATCH_OPEN_DIFFERS"
                elif checks["high"] and checks["low"]:
                    verdict = "FLOORSHEET_HL_MATCH_ONLY"
                elif close_ok:
                    verdict = "FLOORSHEET_CLOSE_ONLY_MATCH"
                else:
                    verdict = "FLOORSHEET_NO_FIELD_MATCH"
                stats[verdict] += 1
                out_rows.append({
                    "register": reg.name, "symbol": sym, "date": day, "flag": flag,
                    "verdict": verdict, "floorsheet_source": src,
                    "fs_n_contracts": fs["n_contracts"],
                    "fs_high": fs["high"], "fs_low": fs["low"],
                    "fs_vwap_ex_oddlot": fs["vwap_ex_oddlot"],
                    "fs_open_first_contract": fs["open_first_contract"],
                    "fs_close_last_contract": fs["close_last_contract"],
                    "fs_volume": fs["volume"],
                    "reg_open": o, "reg_high": h, "reg_low": l, "reg_close": c, "reg_volume": v,
                    "match_high": checks["high"], "match_low": checks["low"],
                    "match_close_vwap": checks["close_vwap"], "match_volume": checks["volume"],
                    "match_open_first_contract": checks["open_first_contract"],
                    "match_close_last_contract": checks["close_last_contract"],
                })
    csv_path = ev / f"exception_register_floorsheet_audit_{stamp}.csv"
    with open(csv_path, "w", newline="") as f:
        fields = ["register", "symbol", "date", "flag", "verdict", "floorsheet_source",
                  "fs_n_contracts", "fs_high", "fs_low", "fs_vwap_ex_oddlot",
                  "fs_open_first_contract", "fs_close_last_contract", "fs_volume",
                  "reg_open", "reg_high", "reg_low", "reg_close", "reg_volume",
                  "match_high", "match_low", "match_close_vwap", "match_volume",
                  "match_open_first_contract", "match_close_last_contract"]
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(out_rows)
    sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    summary = {
        "kind": "exception_register_floorsheet_audit", "stamp": stamp,
        "registers": [p.name for p in registers],
        "rows_evaluated": len(out_rows),
        "verdicts": dict(sorted(stats.items())),
        "method": "floorsheet H/L extrema; close=VWAP qty>=10 (P129 convention); "
                  "open=first / close-last Transact.No contract (ordering assumption); close also tested as VWAP qty>=10; volume=sum qty",
        "csv": csv_path.name, "csv_sha256": sha, "admitted_records": 0,
    }
    (ev / f"exception_register_floorsheet_audit_{stamp}.json").write_text(
        json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["verdicts"], indent=2))
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--smc-root", required=True)
    ap.add_argument("--stamp", default="2026-11-29")
    args = ap.parse_args()
    run(args.root, args.smc_root, args.stamp)


if __name__ == "__main__":
    main()
