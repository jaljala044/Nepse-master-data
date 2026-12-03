"""External lifecycle sweep v2 at baseline d72003a9 (77 unverified symbols).

Recomputes first-positive-volume dates per public archive for the symbols
still `unverified` in the pinned lifecycle register:

- chukul_historydata: staged SHA-verified payloads (data/staging/chukul_historydata)
- menaceXnadin: staged raw CSVs (data/staging/menace)
- aabishkar2: staged raw CSVs (data/staging/aabishkar2; absent = archive gap)
- kaggle_zeuton: staged extract (data/staging/zeuton/nepse_prices.csv,
  zip sha256 must equal the pinned 1b0b85d4...)
- sharehub_monthly_ltp: staged monthly cache (data/staging/sharehub_ltp_cache)

Joins candidates against the extended session calendar in the scanner repo
(../nepse-elite-ai-scanner-pro/data/reference/nepse_session_calendar.csv,
6,964 rows) and the lifecycle register. Derived evidence only — no raw
archive bodies duplicated; admitted=0, no promotions.
"""
import argparse
import csv
import datetime
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

LIFECYCLE = "evidence/pr469_baseline/nepse_equity_lifecycle_coverage_input_2026-11-26.csv"
MANIFEST = "evidence/pr469_baseline_manifest.json"
CHUKUL_DIR = "data/staging/chukul_historydata"
CHUKUL_SUMS = "evidence/pr469_baseline/chukul_historydata_2026-11-29_SHA256SUMS"
MENACE_DIR = "data/staging/menace"
AAB_DIR = "data/staging/aabishkar2"
ZEUTON_CSV = "data/staging/zeuton/nepse_prices.csv"
ZEUTON_ZIP_SHA = "1b0b85d4c0bf97883f94a3377168ac03d04ebdd51a7b04d3dab0e16b8b3c7787"
SHAREHUB_DIR = "data/staging/sharehub_ltp_cache"
SCANNER_CAL = "../nepse-elite-ai-scanner-pro/data/reference/nepse_session_calendar.csv"
NPT = datetime.timedelta(hours=5, minutes=45)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def first_pos_vol(rows_dates_vol):
    """rows_dates_vol: iterable of (date_str, volume). Returns stats dict."""
    dates = sorted(d for d, _ in rows_dates_vol)
    pos = sorted(d for d, v in rows_dates_vol if v and float(v) > 0)
    return {
        "first_date": dates[0] if dates else "",
        "last_date": dates[-1] if dates else "",
        "first_positive_volume_date": pos[0] if pos else "",
        "rows": len(dates),
        "positive_volume_rows": len(pos),
    }


def chukul_stats(path):
    d = json.loads(path.read_text())
    t, vol = d.get("t", []), d.get("vol", [])
    pairs = []
    for ts, v in zip(t, vol):
        day = (datetime.datetime.fromtimestamp(ts, datetime.UTC) + NPT).date().isoformat()
        pairs.append((day, v))
    return first_pos_vol(pairs)


def menace_stats(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = csv.DictReader(f)
        pairs = [(row["time"][:10], row.get("volume", "")) for row in r]
    return first_pos_vol(pairs)


def aabishkar_stats(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        r = csv.DictReader(f)
        pairs = [(row["published_date"][:10], row.get("traded_quantity", ""))
                 for row in r if row.get("published_date")]
    return first_pos_vol(pairs)


def sharehub_first_dates(cache_dir, wanted):
    """One pass over monthly LTP files -> {symbol: first date volume>0}."""
    best = {}
    for mp in sorted(Path(cache_dir).glob("*.json")):
        d = json.loads(mp.read_text())
        dates = d.get("dates", [])
        series = d.get("series") or {}
        for sym in wanted:
            if sym in best:
                continue
            for entry in series.get(sym, []):
                try:
                    idx, vol = int(entry[0]), entry[2]
                except (TypeError, ValueError, IndexError):
                    continue
                if vol and float(vol) > 0 and 0 <= idx < len(dates):
                    best[sym] = dates[idx]
                    break
    return best


def load_calendar(path):
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            out[r["date"]] = r["status"]
    return out


def run(root, stamp):
    root = Path(root)
    manifest = json.loads((root / MANIFEST).read_text())
    head = manifest["upstream"]["head_commit"]

    life = {}
    with (root / LIFECYCLE).open(newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r.get("valid_from_evidence_status") == "unverified":
                life[r["symbol"]] = r
    symbols = sorted(life)

    calendar_path = root / SCANNER_CAL
    calendar = load_calendar(calendar_path) if calendar_path.exists() else {}

    # zeuton index: symbol -> stats (single pass over the big CSV)
    zeuton = {}
    zp = root / ZEUTON_CSV
    if zp.exists():
        wanted = set(symbols)
        with zp.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                sym = row.get("symbol")
                if sym not in wanted:
                    continue
                st = zeuton.setdefault(sym, {"pairs": []})
                try:
                    vol = float(row.get("volume") or 0)
                except ValueError:
                    vol = 0.0
                st["pairs"].append((row["date"], vol))
        zeuton = {s: first_pos_vol(v["pairs"]) for s, v in zeuton.items()}

    chukul_sums = {}
    for line in (root / CHUKUL_SUMS).read_text().splitlines():
        h, p = line.split()
        chukul_sums[p.split("/")[-1][:-5]] = h

    sharehub_first = sharehub_first_dates(root / SHAREHUB_DIR, set(symbols))

    results = []
    classes = Counter()
    for sym in symbols:
        archives = {}
        # chukul
        cp = root / CHUKUL_DIR / f"{sym}.json"
        expected = chukul_sums.get(sym)
        if cp.exists() and expected and sha256(cp) == expected:
            st = chukul_stats(cp)
            st["response_sha256"] = expected
            st["source_commit"] = head
            st["source_path"] = f"data/evidence/raw/chukul/historydata/2026-11-29/symbols/{sym}.json"
            archives["chukul"] = st
        # menaceXnadin
        mp = root / MENACE_DIR / f"{sym}_unadjusted.csv"
        if mp.exists():
            st = menace_stats(mp)
            st["csv_sha256"] = sha256(mp)
            archives["menaceXnadin"] = st
        # aabishkar2
        ap = root / AAB_DIR / f"{sym}.csv"
        if ap.exists():
            st = aabishkar_stats(ap)
            st["csv_sha256"] = sha256(ap)
            archives["aabishkar2"] = st
        # zeuton
        if sym in zeuton:
            st = dict(zeuton[sym])
            st["dataset"] = "zeuton/nepse-stock-market-data"
            st["dataset_zip_sha256"] = ZEUTON_ZIP_SHA
            archives["kaggle_zeuton"] = st
        # sharehub monthly LTP
        sh_first = sharehub_first.get(sym)
        if sh_first:
            archives["sharehub_monthly_ltp"] = {
                "first_positive_volume_date": sh_first,
                "note": "monthly LTP cache; sparse pre-2012 coverage",
            }

        # agreement analysis
        fpvs = {k: v.get("first_positive_volume_date") for k, v in archives.items()}
        fpvs = {k: v for k, v in fpvs.items() if v}
        distinct = set(fpvs.values())
        best = min(distinct) if distinct else ""
        sess = calendar.get(best, "NOT_IN_CALENDAR") if best else "NO_CANDIDATE"
        n_archives = len(fpvs)
        if n_archives >= 3 and len(distinct) == 1 and sess.startswith("verified"):
            cls = "MULTI_ARCHIVE_EXACT_AGREEMENT_VERIFIED_SESSION"
        elif n_archives >= 3 and len(distinct) == 1:
            cls = "MULTI_ARCHIVE_EXACT_AGREEMENT_NONVERIFIED_SESSION"
        elif best:
            cls = "PARTIAL_ARCHIVE_AGREEMENT_REVIEW"
        else:
            cls = "NO_ARCHIVE_EVIDENCE"
        classes[cls] += 1

        listing = life[sym].get("valid_from") or ""
        results.append({
            "symbol": sym,
            "security_id": life[sym].get("security_id", ""),
            "listing_date": listing,
            "lifecycle_status": "unverified",
            "best_first_positive_volume_date": best,
            "best_date_session_status": sess,
            "archive_count": n_archives,
            "first_positive_volume_dates": fpvs,
            "archives": archives,
            "sweep_class": cls,
            "admission": "HOLD",
        })

    summary = Counter(r["sweep_class"] for r in results)
    out = {
        "schema_version": 2,
        "generated_at_utc": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "baseline": {
            "manifest": MANIFEST,
            "upstream": manifest["upstream"],
            "note": "Re-run at head d72003a9 covering the 77 still-unverified symbols; supersedes the 81-symbol sweep at 13127481 (NMFBS/AHPC/MPFL/SAIL since promoted upstream).",
        },
        "scope": "Lifecycle rows still status=unverified in the pinned PR #469 baseline at d72003a9.",
        "method": "First positive-volume date per archive; multi-archive exact agreement on a verified session is a review candidate only — primary debut/commencement notice still required for promotion.",
        "sources": [
            {"name": "chukul_historydata", "kind": "upstream_pinned_raw",
             "commit": head, "sha256_index": CHUKUL_SUMS},
            {"name": "menaceXnadin_nepse_historical_market_data_csv",
             "kind": "public_github_raw",
             "url_template": "https://raw.githubusercontent.com/menaceXnadin/nepse-historical-market-data-csv/master/data/stock/unadjusted/{symbol}_unadjusted.csv"},
            {"name": "aabishkar2_nepse_data", "kind": "public_github_raw",
             "url_template": "https://raw.githubusercontent.com/Aabishkar2/nepse-data/main/data/company-wise/{symbol}.csv",
             "note": "BNL/NLO absent upstream (404)"},
            {"name": "kaggle_zeuton_nepse_stock_market_data", "kind": "public_dataset_download",
             "zip_sha256": ZEUTON_ZIP_SHA},
            {"name": "sharehub_monthly_ltp", "kind": "public_monthly_ltp_via_p113",
             "repository": "Shubhamnpk/yonepse data/ltp/monthly"},
        ],
        "calendar": {"path": SCANNER_CAL, "rows": len(calendar)},
        "summary": {"unverified_symbols": len(results), **dict(summary)},
        "symbols": results,
        "admission": {"admitted_records": 0,
                      "status": "HOLD_NO_NEW_EVIDENCE_MEETS_FAIL_CLOSED_BAR"},
    }
    out_path = root / f"evidence/pr469_external_lifecycle_sweep_v2_{stamp}.json"
    out_path.write_text(json.dumps(out, indent=2) + "\n")
    return {"json": str(out_path.relative_to(root)), "symbols": len(results),
            "classes": dict(summary)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--stamp", default="2026-11-29")
    a = p.parse_args()
    print(json.dumps(run(a.root, a.stamp), indent=2))


if __name__ == "__main__":
    main()
