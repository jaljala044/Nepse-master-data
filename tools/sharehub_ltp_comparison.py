"""ShareHub monthly LTP archive exception comparison.

For each symbol/date key in the OHLCV exception ledger that is not already
covered by preserved evidence, fetch the Shubhamnpk/yonepse monthly LTP
archive for the key's month, extract the symbol's LTP/volume on that date,
and compare archive LTP against the ledger's original close.

Keys absent from the monthly archive are recovered from the dated alternate
archive srijankarki07/nepse-data data/daily/YYYY/YYYY-MM-DD.csv when present.

All output rows are HOLD_FIELD_EVIDENCE_ONLY: LTP/volume corroboration does
not rewrite OHLC, establish session scope, or admit exception rows.
"""
import csv, hashlib, json, subprocess, sys, time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
LEDGER = EVIDENCE / "ohlcv_exception_recovery_ledger_2026-11-28.csv"
CACHE = ROOT / "data" / "staging" / "sharehub_ltp_cache"
ALT_CACHE = {}

MONTHLY_REPO = "Shubhamnpk/yonepse"
MONTHLY_PATH = "data/ltp/monthly/{month}.json"
ALT_REPO = "srijankarki07/nepse-data"
ALT_PATH = "data/daily/{year}/{date}.csv"

COVERED_GLOBS = [
    "sharehub_ltp_exception_comparison_batch*.csv",
    "sharehub_ltp_missing_key_recovery_batch*.csv",
    "recent_exception_ltp_comparison_*.csv",
    "ahpc_sharehub_archive_field_evidence_*.csv",
]


def fetch(url):
    proc = subprocess.run(
        ["curl", "-sfL", "--max-time", "60", "-A", "nepse-master-data-validation", url],
        capture_output=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"fetch failed {proc.returncode}: {url}")
    return proc.stdout


def monthly_url(month):
    return f"https://raw.githubusercontent.com/{MONTHLY_REPO}/main/{MONTHLY_PATH.format(month=month)}"


def alt_url(d):
    return f"https://raw.githubusercontent.com/{ALT_REPO}/main/{ALT_PATH.format(year=d[:4], date=d)}"


def load_monthly(month):
    """Return (parsed_json_or_None, git_blob_sha_or_None)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / f"{month}.json"
    if cached.exists():
        raw = cached.read_bytes()
    else:
        try:
            raw = fetch(monthly_url(month))
        except Exception:
            return None, None
        cached.write_bytes(raw)
        time.sleep(0.3)
    blob = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    try:
        return json.loads(raw), blob
    except Exception:
        return None, blob


def load_alternate(d):
    """Return (raw_csv_text_or_None, git_blob_sha_or_None) for a dated file."""
    try:
        raw = fetch(alt_url(d))
    except Exception:
        return None, None
    time.sleep(0.3)
    blob = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
    return raw.decode("utf-8-sig"), blob


def covered_keys():
    keys = set()
    for pattern in COVERED_GLOBS:
        for path in EVIDENCE.glob(pattern):
            with path.open(newline="", encoding="utf-8-sig") as f:
                for row in csv.DictReader(f):
                    keys.add((row["symbol"], row["date"]))
    return keys


def add_year(d, years=1):
    y, m, dd = int(d[:4]), int(d[5:7]), int(d[8:10])
    try:
        return date(y + years, m, dd).isoformat()
    except ValueError:
        return date(y + years, m, 28).isoformat()


def main():
    done = covered_keys()
    ledger = []
    with LEDGER.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            key = (row["symbol"], row["date"])
            if key not in done:
                ledger.append(row)
    ledger.sort(key=lambda r: r["date"])
    print(f"uncovered ledger keys: {len(ledger)}")

    windows = []
    i = 0
    while i < len(ledger):
        start = ledger[i]["date"]
        end = add_year(start)
        j = i
        while j < len(ledger) and ledger[j]["date"] < end:
            j += 1
        windows.append(ledger[i:j])
        i = j
    print(f"windows: {len(windows)}")

    batch_no = 4
    for path in EVIDENCE.glob("sharehub_ltp_*_batch*.csv"):
        suffix = path.stem.rsplit("batch", 1)[-1]
        if suffix.isdigit():
            batch_no = max(batch_no, int(suffix) + 1)
    summary = []
    for w in windows:
        start, end = w[0]["date"], w[-1]["date"]
        months = sorted({r["date"][:7] for r in w})
        monthly = {}
        for m in months:
            monthly[m] = load_monthly(m)
            if monthly[m][0] is None:
                print(f"  month {m}: archive unavailable")

        comp_path = EVIDENCE / f"sharehub_ltp_exception_comparison_batch{batch_no:02d}.csv"
        miss_path = EVIDENCE / f"sharehub_ltp_missing_key_recovery_batch{batch_no:02d}.csv"
        comp_rows, miss_rows = [], []
        for r in w:
            sym, d = r["symbol"], r["date"]
            doc, blob = monthly.get(d[:7], (None, None))
            hit = None
            if doc and sym in doc.get("series", {}):
                dates = doc["dates"]
                for row in doc["series"][sym]:
                    if 0 <= row[0] < len(dates) and dates[row[0]] == d:
                        hit = row
                        break
            if hit is not None:
                ltp, vol = hit[1], hit[2]
                comp_rows.append({
                    "symbol": sym, "date": d, "archive_git_blob": blob,
                    "archive_ltp": ltp, "archive_volume": vol,
                    "original_close": r["close"],
                    "ltp_matches_original_close": str(float(ltp) == float(r["close"])).lower(),
                    "status": "HOLD_FIELD_EVIDENCE_ONLY",
                })
            else:
                alt, alt_blob = load_alternate(d)
                alt_close = alt_vol = ""
                alt_close_match = ""
                alt_hit = None
                if alt:
                    for arow in csv.DictReader(alt.splitlines()):
                        if arow.get("symbol") == sym and arow.get("date") == d:
                            alt_hit = arow
                            break
                if alt_hit:
                    alt_close = alt_hit.get("close", "")
                    alt_vol = alt_hit.get("volume", "")
                    alt_close_match = str(float(alt_close) == float(r["close"])).lower() if alt_close else ""
                miss_rows.append({
                    "symbol": sym, "date": d,
                    "archive_status": "MISSING_DATE_IN_MONTHLY_LTP_ARCHIVE" if doc else "MISSING_MONTHLY_ARCHIVE",
                    "archive_repository": MONTHLY_REPO,
                    "archive_path": MONTHLY_PATH.format(month=d[:7]),
                    "archive_git_blob": blob or "",
                    "alternate_repository": ALT_REPO,
                    "alternate_path": ALT_PATH.format(year=d[:4], date=d),
                    "alternate_git_blob": alt_blob or "",
                    "alternate_close": alt_close,
                    "alternate_volume": alt_vol,
                    "original_close": r["close"],
                    "close_matches_original": alt_close_match,
                    "status": "HOLD_FIELD_EVIDENCE_ONLY" if alt_hit else "HOLD_NO_ARCHIVE_EVIDENCE",
                })

        with comp_path.open("w", newline="") as f:
            wr = csv.DictWriter(f, fieldnames=["symbol", "date", "archive_git_blob", "archive_ltp",
                                               "archive_volume", "original_close",
                                               "ltp_matches_original_close", "status"])
            wr.writeheader()
            wr.writerows(comp_rows)
        if miss_rows:
            with miss_path.open("w", newline="") as f:
                wr = csv.DictWriter(f, fieldnames=["symbol", "date", "archive_status", "archive_repository",
                                                   "archive_path", "archive_git_blob", "alternate_repository",
                                                   "alternate_path", "alternate_git_blob", "alternate_close",
                                                   "alternate_volume", "original_close",
                                                   "close_matches_original", "status"])
                wr.writeheader()
                wr.writerows(miss_rows)
        summary.append((batch_no, start, end, len(w), len(comp_rows), len(miss_rows)))
        print(f"batch{batch_no:02d}: {start}..{end} keys={len(w)} compared={len(comp_rows)} missing={len(miss_rows)}")
        batch_no += 1

    for s in summary:
        print(s)


if __name__ == "__main__":
    main()
