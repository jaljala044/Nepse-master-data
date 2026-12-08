"""Chukul unadjusted OHLCV corroboration for OHLCV exception-ledger keys.

Reads the pinned Chukul ``historydata`` captures committed in
nepse-elite-ai-scanner-pro (``data/evidence/raw/chukul/historydata/2026-11-29/``)
and compares each exception-ledger symbol/date OHLCV tuple against the
Chukul bar for the same NPT date.

All rows remain HOLD_FIELD_EVIDENCE_ONLY: a second-source OHLCV bar does not
rewrite the ledger row, does not establish session scope, and does not admit
the exception.
"""
import csv, hashlib, json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
LEDGER = EVIDENCE / "ohlcv_exception_recovery_ledger_2026-11-28.csv"
DEFAULT_CHUKUL = (ROOT.parent / "nepse-elite-ai-scanner-pro" / "data" / "evidence"
                  / "raw" / "chukul" / "historydata" / "2026-11-29" / "symbols")
NPT = timezone(timedelta(hours=5, minutes=45))


def npt_date(ts):
    return datetime.fromtimestamp(ts, tz=NPT).date().isoformat()


def load_symbol(path):
    import math
    raw = path.read_bytes()
    doc = json.loads(raw)
    bars = {}
    times = doc.get("t", [])
    if not isinstance(times, list):
        times = []
    columns = {k: doc[k] for k in ("o", "h", "l", "c", "vol", "amt")
               if isinstance(doc.get(k), list)}
    for i, ts in enumerate(times):
        if not isinstance(ts, (int, float)) or isinstance(ts, bool) or not math.isfinite(ts):
            continue
        try:
            d = npt_date(ts)
        except (OverflowError, OSError, ValueError):
            continue
        bars[d] = {k: cols[i] for k, cols in columns.items() if i < len(cols)}
    return bars, hashlib.sha256(raw).hexdigest()


def eq(a, b):
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return False


def main(chukul_dir=DEFAULT_CHUKUL):
    chukul_dir = Path(chukul_dir)
    needed = {}
    with LEDGER.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            needed.setdefault(r["symbol"], []).append(r)

    rows, manifest = [], {}
    for sym in sorted(needed):
        path = chukul_dir / f"{sym}.json"
        if not path.exists():
            manifest[sym] = {"status": "MISSING_CAPTURE"}
            continue
        bars, sha = load_symbol(path)
        manifest[sym] = {"status": "OK", "sha256": sha, "bars": len(bars)}
        for r in needed[sym]:
            bar = bars.get(r["date"])
            if bar is None:
                rows.append({"symbol": sym, "date": r["date"], "status": "NO_CHUKUL_BAR"})
                continue
            fmap = {"o": "open", "h": "high", "l": "low", "c": "close"}
            matches = {k: eq(bar[k], r[fmap[k]]) for k in ("o", "h", "l", "c")}
            rows.append({
                "symbol": sym, "date": r["date"],
                "chukul_open": bar["o"], "chukul_high": bar["h"],
                "chukul_low": bar["l"], "chukul_close": bar["c"],
                "chukul_volume": bar.get("vol", ""), "chukul_amount": bar.get("amt", ""),
                "ledger_open": r["open"], "ledger_high": r["high"],
                "ledger_low": r["low"], "ledger_close": r["close"],
                "open_match": str(matches["o"]).lower(),
                "high_match": str(matches["h"]).lower(),
                "low_match": str(matches["l"]).lower(),
                "close_match": str(matches["c"]).lower(),
                "all_ohlc_match": str(all(matches.values())).lower(),
                "status": "HOLD_FIELD_EVIDENCE_ONLY",
            })

    out = EVIDENCE / "chukul_ohlcv_exception_comparison_2026-11-29.csv"
    fields = ["symbol", "date", "chukul_open", "chukul_high", "chukul_low",
              "chukul_close", "chukul_volume", "chukul_amount",
              "ledger_open", "ledger_high", "ledger_low", "ledger_close",
              "open_match", "high_match", "low_match", "close_match",
              "all_ohlc_match", "status"]
    with out.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        wr.writeheader()
        wr.writerows(rows)
    (EVIDENCE / "chukul_exception_comparison_manifest_2026-11-29.json").write_text(
        json.dumps({"source": "chukul.com historydata unadjusted",
                    "capture": "nepse-elite-ai-scanner-pro data/evidence/raw/chukul/historydata/2026-11-29",
                    "symbols": manifest}, indent=2) + "\n")

    with_bar = [r for r in rows if r.get("status") == "HOLD_FIELD_EVIDENCE_ONLY"]
    full = [r for r in with_bar if r["all_ohlc_match"] == "true"]
    print(f"ledger keys: {sum(len(v) for v in needed.values())}; "
          f"chukul bars found: {len(with_bar)}; full OHLC match: {len(full)}; "
          f"no bar: {sum(1 for r in rows if r.get('status') == 'NO_CHUKUL_BAR')}")
    for sym, m in manifest.items():
        if m["status"] != "OK":
            print("missing capture:", sym)


if __name__ == "__main__":
    main(*sys.argv[1:])
