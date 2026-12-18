"""Exception-ledger HLC corroboration vs the historical floorsheet archive.

The pinned NEPSE historical floorsheet staging
(`data/staging/nepse_historical_floorsheet/`, manifest
`evidence/historical_floorsheet_manifest_2026-11-29.csv`, 2,678 sessions
2014-05-05..2026-04-29) provides transaction-level evidence for most
exception-ledger keys that predate the official today-price capture
window (2025-11-27+).

For every exception-ledger key with a floorsheet day, the tool derives
the symbol's session extremes from the contract tape — once over all
contracts and once excluding odd-lot qty<10 prints (the odd-lot artifact
established in `odd_lot_low_reconciliation`) — and compares them to the
ledger high/low/close and volume.

The ledger open cannot be assessed this way: floorsheet tapes exclude
the pre-open auction prints that produce the ATO open anomaly (established
in `floorsheet_exception_join`). The floorsheet first-trade rate is
reported as a reference only.

Review-only evidence; admitted_records stays 0 and no ledger row is
modified.
"""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

LEDGER = "evidence/admission_source_exception_ledger_2026-11-29.csv"
MANIFEST = "evidence/historical_floorsheet_manifest_2026-11-29.csv"
FS_ROOT = "data/staging/nepse_historical_floorsheet"
ODD_LOT_QTY = 10
TOL = 1e-9

FIELDS = ["symbol", "trade_date", "ledger_hlc", "ledger_volume",
          "fs_hlc_all", "fs_hlc_ex_odd_lot", "fs_first", "fs_last",
          "fs_volume", "fs_trades", "hlc_verdict", "volume_verdict",
          "open_reference", "floorsheet_path"]


def _num(v):
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def fs_symbol_stats(path, symbols):
    """symbol -> aggregates over the day's contract tape."""
    agg = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            sym = (r.get("Symbol") or "").strip()
            if sym not in symbols:
                continue
            rate = _num(r.get("Rate"))
            qty = _num(r.get("Quantity")) or 0
            if rate is None:
                continue
            a = agg.get(sym)
            if a is None:
                a = {"n": 0, "vol": 0.0, "first": rate, "last": rate,
                     "min": rate, "max": rate,
                     "min_x": None, "max_x": None, "vol_x": 0.0}
                agg[sym] = a
            a["n"] += 1
            a["vol"] += qty
            a["last"] = rate
            a["min"] = min(a["min"], rate)
            a["max"] = max(a["max"], rate)
            if qty >= ODD_LOT_QTY:
                a["min_x"] = rate if a["min_x"] is None else min(a["min_x"], rate)
                a["max_x"] = rate if a["max_x"] is None else max(a["max_x"], rate)
                a["vol_x"] += qty
    return agg


def run(root, stamp):
    root = Path(root)
    ledger = list(csv.DictReader(
        io.StringIO((root / LEDGER).read_text(encoding="utf-8-sig"))))
    manifest = {r["trade_date"]: r for r in csv.DictReader(
        io.StringIO((root / MANIFEST).read_text(encoding="utf-8-sig")))}

    by_day = defaultdict(set)
    for r in ledger:
        by_day[r["trade_date"]].add(r["symbol"])

    day_stats = {}
    day_paths = {}
    for day in sorted(by_day):
        entry = manifest.get(day)
        if not entry:
            day_stats[day] = None
            continue
        path = root / entry["path"]
        if not path.is_file():
            day_stats[day] = None
            continue
        # SHA-256 pin from the manifest — fail closed on mismatch.
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            day_stats[day] = {}
            day_paths[day] = "HASH_MISMATCH"
            continue
        day_paths[day] = entry["path"]
        try:
            day_stats[day] = fs_symbol_stats(path, by_day[day])
        except (OSError, csv.Error):
            day_stats[day] = {}

    out_rows = []
    verdicts = Counter()
    vol_verdicts = Counter()
    for r in ledger:
        day, sym = r["trade_date"], r["symbol"]
        stats = day_stats.get(day)
        row = {"symbol": sym, "trade_date": day,
               "ledger_hlc": f"{r['high']}/{r['low']}/{r['close']}",
               "ledger_volume": r["volume"]}
        if stats is None:
            row.update({"hlc_verdict": "NO_FLOORSHEET_FILE",
                        "volume_verdict": "", "open_reference": "",
                        "floorsheet_path": ""})
            verdicts["NO_FLOORSHEET_FILE"] += 1
        elif day_paths.get(day) == "HASH_MISMATCH":
            row.update({"hlc_verdict": "FLOORSHEET_HASH_MISMATCH",
                        "volume_verdict": "", "open_reference": "",
                        "floorsheet_path": ""})
            verdicts["FLOORSHEET_HASH_MISMATCH"] += 1
        else:
            a = stats.get(sym)
            rel = day_paths.get(day, "")
            row["floorsheet_path"] = rel
            if a is None or a["n"] == 0:
                row.update({"hlc_verdict": "SYMBOL_NO_TRADES",
                            "volume_verdict": "", "open_reference": "",
                            "fs_hlc_all": "", "fs_hlc_ex_odd_lot": "",
                            "fs_first": "", "fs_last": "", "fs_volume": "",
                            "fs_trades": ""})
                verdicts["SYMBOL_NO_TRADES"] += 1
            else:
                lh = _num(r["high"]); ll = _num(r["low"]); lc = _num(r["close"])
                # High/low corroborate if EITHER the raw or the
                # odd-lot-adjusted extreme matches (archives record the
                # regular-lot range; odd lots print outside it).
                h_ok = lh is not None and (abs(lh - a["max"]) < TOL
                                           or (a["max_x"] is not None
                                               and abs(lh - a["max_x"]) < TOL))
                l_ok = ll is not None and (abs(ll - a["min"]) < TOL
                                           or (a["min_x"] is not None
                                               and abs(ll - a["min_x"]) < TOL))
                c_ok = lc is not None and abs(lc - a["last"]) < TOL
                if h_ok and l_ok and c_ok:
                    v = "HLC_ALL_MATCH"
                elif h_ok or l_ok or c_ok:
                    v = "HLC_PARTIAL_MATCH"
                else:
                    v = "HLC_MISMATCH"
                verdicts[v] += 1
                lv = _num(r["volume"])
                vv = ("MATCH" if lv is not None and abs(lv - a["vol"]) < TOL
                      else "MISMATCH" if lv is not None else "")
                vol_verdicts[vv] += 1
                row.update({
                    "fs_hlc_all": f"{a['max']}/{a['min']}/{a['last']}",
                    "fs_hlc_ex_odd_lot": (f"{a['max_x']}/{a['min_x']}/{a['last']}"
                                          if a["min_x"] is not None else ""),
                    "fs_first": a["first"], "fs_last": a["last"],
                    "fs_volume": a["vol"], "fs_trades": a["n"],
                    "hlc_verdict": v, "volume_verdict": vv,
                    "open_reference": a["first"],
                })
        out_rows.append(row)

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=FIELDS, extrasaction="ignore")
    w.writeheader()
    w.writerows(out_rows)
    data = buf.getvalue().encode()
    csv_path = root / f"evidence/exception_floorsheet_hlc_resolution_{stamp}.csv"
    csv_path.write_bytes(data)

    summary = {
        "kind": "exception_floorsheet_hlc_resolution", "stamp": stamp,
        "ledger": LEDGER, "floorsheet_manifest": MANIFEST,
        "floorsheet_staging": "data/staging/kaggle_floorsheet (manifest paths)",
        "odd_lot_qty_threshold": ODD_LOT_QTY,
        "ledger_keys": len(ledger), "days_with_floorsheet":
            sum(1 for v in day_stats.values() if v is not None),
        "hlc_verdicts": dict(verdicts), "volume_verdicts": dict(vol_verdicts),
        "csv": csv_path.name, "csv_sha256": hashlib.sha256(data).hexdigest(),
        "admitted_records": 0,
        "note": "Review-only HLC corroboration. Open field not assessable "
                "from floorsheet tapes (auction prints excluded); first "
                "trade rate reported as open_reference only.",
    }
    sum_path = root / f"evidence/exception_floorsheet_hlc_resolution_{stamp}.json"
    sum_path.write_text(json.dumps(summary, indent=2) + "\n")
    return {"csv": str(csv_path.relative_to(root)),
            "summary": str(sum_path.relative_to(root)),
            "ledger_keys": len(ledger), "hlc_verdicts": dict(verdicts)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
