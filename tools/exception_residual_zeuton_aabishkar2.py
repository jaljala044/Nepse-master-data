#!/usr/bin/env python3
"""Join LEDGER_ONLY / ALL_DIFFER exception keys against zeuton + aabishkar2.

The triple-source divergence pass only consumed the chukul and
sharesansar admission feeds. Zeuton (`data/staging/zeuton/nepse_prices.csv`)
and aabishkar2 (`data/staging/aabishkar2/<SYM>.csv`) are staged locally but
were not joined for the 180 keys lacking dual-source coverage
(174 LEDGER_ONLY + 6 ALL_DIFFER). This tool closes that gap: for each
residual key it compares ledger OHLC against both archives and classifies
agreement on high/low (decisive, per project methodology) with close
advisory.

Review-only; admitted_records=0.
"""
import csv
import json
from pathlib import Path

STAMP = "2026-11-29"
ROOT = Path(".")
DIVERGENCE_CSV = ROOT / f"evidence/exception_triple_source_divergence_{STAMP}.csv"
ZEUTON_CSV = ROOT / "data/staging/zeuton/nepse_prices.csv"
AAB_DIR = ROOT / "data/staging/aabishkar2"
OUT_CSV = ROOT / f"evidence/exception_residual_zeuton_aabishkar2_{STAMP}.csv"
OUT_JSON = ROOT / f"evidence/exception_residual_zeuton_aabishkar2_{STAMP}.json"
RESIDUAL_VERDICTS = {"LEDGER_ONLY", "ALL_DIFFER"}
TOL = 0.01


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _parse_ohlc(blob):
    parts = (blob or "").split("/")
    if len(parts) != 4:
        return None
    vals = [_f(p) for p in parts]
    return vals if all(v is not None for v in vals) else None


def _match(a, b):
    return a is not None and b is not None and abs(a - b) <= TOL


def load_zeuton():
    idx = {}
    with ZEUTON_CSV.open(newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            sym = (r.get("symbol") or "").strip().upper()
            day = (r.get("date") or "").strip()[:10]
            if not sym or not day:
                continue
            idx[(sym, day)] = {
                "open": _f(r.get("open")), "high": _f(r.get("high")),
                "low": _f(r.get("low")), "close": _f(r.get("close")),
                "volume": _f(r.get("volume")),
            }
    return idx


def load_aabishkar2():
    idx = {}
    if not AAB_DIR.is_dir():
        return idx
    for path in sorted(AAB_DIR.glob("*.csv")):
        sym = path.stem.upper()
        with path.open(newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                day = (r.get("published_date") or "").strip()[:10]
                if not day:
                    continue
                idx[(sym, day)] = {
                    "open": _f(r.get("open")), "high": _f(r.get("high")),
                    "low": _f(r.get("low")), "close": _f(r.get("close")),
                    "volume": _f(r.get("traded_quantity")),
                }
    return idx


def hl_agreement(ledger, arch):
    """Return (h_match, l_match, c_match) or None if archive row absent."""
    if arch is None or ledger is None:
        return None
    lo, lh, ll, lc = ledger
    return (_match(lh, arch["high"]), _match(ll, arch["low"]),
            _match(lc, arch["close"]))


def classify(ledger, zres, ares):
    zh = hl_agreement(ledger, zres)
    ah = hl_agreement(ledger, ares)
    z_hl = zh is not None and zh[0] and zh[1]
    a_hl = ah is not None and ah[0] and ah[1]
    z_c = zh is not None and zh[2]
    a_c = ah is not None and ah[2]
    if zres and ares:
        if z_hl and a_hl:
            return "BOTH_ARCHIVES_HL_AGREE_LEDGER"
        if z_hl or a_hl:
            return "ONE_ARCHIVE_HL_AGREE_LEDGER"
        if zh == ah:
            return "ARCHIVES_AGREE_LEDGER_DIFFERS"
        return "ALL_SOURCES_DIFFER"
    if zres or ares:
        single = "zeuton" if zres else "aabishkar2"
        if (z_hl if zres else a_hl):
            return f"{single.upper()}_HL_AGREE_LEDGER"
        return f"{single.upper()}_DIFFERS"
    return "NO_ARCHIVE_COVERAGE"


def main():
    rows = []
    with DIVERGENCE_CSV.open(newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            if r["verdict"] in RESIDUAL_VERDICTS:
                rows.append(r)
    zeuton = load_zeuton()
    aab = load_aabishkar2()

    out_rows = []
    verdicts = {}
    for r in rows:
        sym, day = r["symbol"].strip().upper(), r["trade_date"].strip()[:10]
        ledger = _parse_ohlc(r.get("ledger_ohlc"))
        z = zeuton.get((sym, day))
        a = aab.get((sym, day))
        v = classify(ledger, z, a)
        verdicts[v] = verdicts.get(v, 0) + 1
        out_rows.append({
            "symbol": sym, "trade_date": day,
            "prior_verdict": r["verdict"],
            "ledger_ohlc": r.get("ledger_ohlc", ""),
            "zeuton_ohlc": "/".join(str(z[k]) for k in ("open", "high", "low", "close")) if z else "",
            "aabishkar2_ohlc": "/".join(str(a[k]) for k in ("open", "high", "low", "close")) if a else "",
            "verdict": v,
        })

    fields = ["symbol", "trade_date", "prior_verdict", "ledger_ohlc",
              "zeuton_ohlc", "aabishkar2_ohlc", "verdict"]
    with OUT_CSV.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)

    result = {
        "kind": "exception_residual_zeuton_aabishkar2",
        "stamp": STAMP,
        "residual_keys": len(rows),
        "zeuton_index_size": len(zeuton),
        "aabishkar2_index_size": len(aab),
        "verdicts": verdicts,
        "admitted_records": 0,
        "note": "Review-only join of LEDGER_ONLY/ALL_DIFFER keys against "
                "staged zeuton + aabishkar2 archives; h/l decisive, "
                "close advisory. CAVEAT: zeuton is the suspected ledger "
                "upstream lineage (prior adjudications found zeuton "
                "replicates ledger geometry exactly), so zeuton agreement "
                "is NOT independent corroboration; aabishkar2 coverage "
                "was absent for all 180 keys.",
    }
    OUT_JSON.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
