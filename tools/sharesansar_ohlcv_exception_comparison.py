"""ShareSansarScraper OHLCV corroboration for recent exception-ledger keys.

Fetches the pinned ``OmitNomis/ShareSansarScraper`` per-symbol history JSONs
(``docs/api/history/{SYMBOL}.json`` at ref e627168ffb4a9dfd1a56651030140d94baf75422)
for exception-ledger symbols whose keys fall inside ShareSansar coverage
(2024-03 onward) and compares OHLC, LTP, VWAP and volume against the ledger.

All rows remain HOLD_FIELD_EVIDENCE_ONLY.
"""
import csv, hashlib, json, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
LEDGER = EVIDENCE / "ohlcv_exception_recovery_ledger_2026-11-28.csv"
CACHE = ROOT / "data" / "staging" / "sharesansar_history"
REPO = "OmitNomis/ShareSansarScraper"
REF = "e627168ffb4a9dfd1a56651030140d94baf75422"
BASE = f"https://raw.githubusercontent.com/{REPO}/{REF}/docs/api/history"
COVERAGE_START = "2024-03-04"


def fetch(url):
    proc = subprocess.run(["curl", "-sfL", "--max-time", "60", url], capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"fetch failed: {url}")
    return proc.stdout


def blob_sha(raw):
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def eq(a, b):
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return False


def main():
    ledger = {}
    with LEDGER.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["date"] >= COVERAGE_START:
                ledger.setdefault(r["symbol"], []).append(r)

    CACHE.mkdir(parents=True, exist_ok=True)
    rows, manifest = [], {}
    for sym in sorted(ledger):
        path = CACHE / f"{sym}.json"
        if path.exists():
            raw = path.read_bytes()
        else:
            try:
                raw = fetch(f"{BASE}/{sym}.json")
            except RuntimeError:
                manifest[sym] = {"status": "FETCH_FAILED"}
                continue
            path.write_bytes(raw)
        blob = blob_sha(raw)
        doc = json.loads(raw)
        cols = doc.get("cols") or doc.get("columns") or []
        rows_in = doc.get("rows") or []
        ci = {c: i for i, c in enumerate(cols)}

        def cell(row, name):
            i = ci.get(name)
            return row[i] if i is not None and i < len(row) else None

        idx = {cell(row, "d"): n for n, row in enumerate(rows_in)}
        manifest[sym] = {"status": "OK", "git_blob_sha": blob,
                         "sha256": hashlib.sha256(raw).hexdigest(),
                         "rows": len(rows_in), "columns": cols}
        for r in ledger[sym]:
            n = idx.get(r["date"])
            if n is None:
                rows.append({"symbol": sym, "date": r["date"], "status": "NO_SHARESANSAR_BAR"})
                continue
            row = rows_in[n]
            bar = {"o": cell(row, "o"), "h": cell(row, "h"), "l": cell(row, "l"),
                   "c": cell(row, "c"), "ltp": cell(row, "ltp"),
                   "vwap": cell(row, "vwap"), "vol": cell(row, "vol")}
            fmap = {"o": "open", "h": "high", "l": "low", "c": "close"}
            matches = {k: eq(bar[k], r[fmap[k]]) for k in "ohlc"}
            rows.append({
                "symbol": sym, "date": r["date"], "sharesansar_git_blob": blob,
                "ss_open": bar["o"], "ss_high": bar["h"], "ss_low": bar["l"],
                "ss_close": bar["c"], "ss_ltp": bar["ltp"], "ss_vwap": bar["vwap"],
                "ss_volume": bar["vol"],
                "ledger_open": r["open"], "ledger_high": r["high"],
                "ledger_low": r["low"], "ledger_close": r["close"],
                "open_match": str(matches["o"]).lower(),
                "high_match": str(matches["h"]).lower(),
                "low_match": str(matches["l"]).lower(),
                "close_match": str(matches["c"]).lower(),
                "all_ohlc_match": str(all(matches.values())).lower(),
                "status": "HOLD_FIELD_EVIDENCE_ONLY",
            })

    out = EVIDENCE / "sharesansar_ohlcv_exception_comparison_2026-11-29.csv"
    fields = ["symbol", "date", "sharesansar_git_blob", "ss_open", "ss_high",
              "ss_low", "ss_close", "ss_ltp", "ss_vwap", "ss_volume",
              "ledger_open", "ledger_high", "ledger_low", "ledger_close",
              "open_match", "high_match", "low_match", "close_match",
              "all_ohlc_match", "status"]
    with out.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        wr.writeheader()
        wr.writerows(rows)
    (EVIDENCE / "sharesansar_exception_comparison_manifest_2026-11-29.json").write_text(
        json.dumps({"source": f"{REPO} docs/api/history at {REF}", "symbols": manifest},
                   indent=2) + "\n")
    with_bar = [r for r in rows if r.get("status") == "HOLD_FIELD_EVIDENCE_ONLY"]
    full = [r for r in with_bar if r["all_ohlc_match"] == "true"]
    print(f"keys in coverage: {sum(len(v) for v in ledger.values())}; "
          f"bars found: {len(with_bar)}; full OHLC match: {len(full)}; "
          f"no bar: {sum(1 for r in rows if r.get('status') == 'NO_SHARESANSAR_BAR')}")
    for sym, m in manifest.items():
        if m["status"] != "OK":
            print("problem:", sym, m)


if __name__ == "__main__":
    main()
