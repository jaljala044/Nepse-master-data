"""April 2026 floorsheet contract-level OHLCV field evidence.

Downloads the four public SamirWagle/Nepse-All-Scraper daily floorsheet CSVs
that were empty at the P91 checkpoint (2026-04-24/27/28/29) and aggregates
contract rates per symbol. For each 2026-04 exception-ledger key it compares
floorsheet min/max contract rate, VWAP and quantity against the ledger OHLC.

All rows remain HOLD_FIELD_EVIDENCE_ONLY: contract aggregates do not rewrite
OHLC, do not separate trading sessions (the CSV schema has no timestamps),
and do not admit exception rows.
"""
import csv, hashlib, json, subprocess
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
LEDGER = EVIDENCE / "ohlcv_exception_recovery_ledger_2026-11-28.csv"
CACHE = ROOT / "data" / "staging" / "samir_floorsheet_2026-04"
REPO = "SamirWagle/Nepse-All-Scraper"
DATES = ["2026-04-24", "2026-04-27", "2026-04-28", "2026-04-29"]


def fetch(url):
    proc = subprocess.run(["curl", "-sfL", "--max-time", "120", url], capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"fetch failed: {url}")
    return proc.stdout


def num(x):
    return float(str(x).replace(",", "").strip())


def blob_sha(raw):
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


def load_floorsheet(d):
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"floorsheet_{d}.csv"
    if path.exists():
        raw = path.read_bytes()
    else:
        raw = fetch(f"https://raw.githubusercontent.com/{REPO}/main/data/floorsheet/floorsheet_{d}.csv")
        path.write_bytes(raw)
    agg = defaultdict(lambda: {"qty": 0.0, "amt": 0.0, "rates": [], "contracts": 0})
    for row in csv.DictReader(raw.decode("utf-8-sig").splitlines()):
        s = row["stock_symbol"]
        rate, qty = num(row["rate"]), num(row["quantity"])
        a = agg[s]
        a["qty"] += qty
        a["amt"] += qty * rate
        a["rates"].append(rate)
        a["contracts"] += 1
    return agg, blob_sha(raw), len(raw)


def main():
    ledger_keys = {}
    with LEDGER.open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["date"] in DATES:
                ledger_keys[(r["symbol"], r["date"])] = r

    out_rows = []
    manifest = []
    for d in DATES:
        agg, blob, size = load_floorsheet(d)
        manifest.append({"date": d, "git_blob_sha": blob, "bytes": size,
                         "symbols": len(agg),
                         "contracts": sum(a["contracts"] for a in agg.values())})
        for (sym, ld), r in sorted(ledger_keys.items()):
            if ld != d or sym not in agg:
                continue
            a = agg[sym]
            vwap = a["amt"] / a["qty"] if a["qty"] else None
            fs_lo, fs_hi = min(a["rates"]), max(a["rates"])
            o, h, l, c = (float(r[k]) for k in ("open", "high", "low", "close"))
            out_rows.append({
                "symbol": sym, "date": d,
                "floorsheet_git_blob": blob,
                "floorsheet_contracts": a["contracts"],
                "floorsheet_quantity": a["qty"],
                "floorsheet_rate_min": fs_lo,
                "floorsheet_rate_max": fs_hi,
                "floorsheet_vwap": round(vwap, 4) if vwap is not None else "",
                "ledger_open": o, "ledger_high": h, "ledger_low": l, "ledger_close": c,
                "high_matches_floorsheet_max": str(h == fs_hi).lower(),
                "low_within_floorsheet_range": str(fs_lo <= l <= fs_hi).lower(),
                "floorsheet_min_below_ledger_low": str(fs_lo < l).lower(),
                "close_near_vwap": str(vwap is not None and abs(vwap - c) <= max(0.05 * c, 1.0)).lower(),
                "status": "HOLD_FIELD_EVIDENCE_ONLY",
            })

    out = EVIDENCE / "april2026_floorsheet_ohlcv_comparison_2026-11-29.csv"
    with out.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        wr.writeheader()
        wr.writerows(out_rows)
    (EVIDENCE / "april2026_floorsheet_manifest_2026-11-29.json").write_text(
        json.dumps(manifest, indent=2) + "\n")
    for m in manifest:
        print(m)
    print(f"rows: {len(out_rows)} -> {out.name}")


if __name__ == "__main__":
    main()
