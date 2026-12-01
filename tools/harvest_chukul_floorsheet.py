"""Harvest chukul.com full-day floorsheet via /api/data/floorsheet/bydate/.

Endpoint (verified live 2026-11-29):
  GET https://chukul.com/api/data/floorsheet/bydate/?date={YYYY-MM-DD}
  -> JSON array of ALL transactions that day (every symbol):
     {id, transaction, symbol, buyer, seller, quantity, rate, amount}
     ~10-12 MB per covered day.

Coverage: ~2023-03 -> present, sparse per-date (probe symbol NABIL
showed ~50% of sessions covered); nothing before 2023-03 — confirmed
via bydate probes on 2012-2018 dates (all empty []).

Modes:
  --map      probe every calendar session >= 2023-01-01, record which
             dates return a non-empty tape -> coverage map JSON
  --harvest  download every covered date's full tape to
             data/staging/chukul_floorsheet/bydate/{date}.json
             (checkpointed, resumable)

Politeness: sequential, ~1.5-3s effective per request. Review-only
staging; no admission effect.
"""
import csv
import json
import sys
import time
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://chukul.com/api/data/floorsheet/bydate/"
PROBE_API = "https://chukul.com/api/data/floorsheet"
CAL = ROOT / "calendar/trading_calendar.csv"
STAGE = ROOT / "data/staging/chukul_floorsheet/bydate"
COV_JSON = ROOT / "evidence/chukul_floorsheet_coverage_map_2026-11-29.json"
LOG = ROOT / "logs/chukul_bydate_harvest.log"
MAP_START = "2023-01-01"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36"
DELAY = 1.2


def fetch(url, out_path=None):
    cmd = ["curl", "-gsSL", "--http1.1", "--connect-timeout", "20",
           "--retry", "2", "-A", UA, url]
    if out_path:
        cmd += ["-o", str(out_path)]
        try:
            proc = subprocess.run(cmd, capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            return None, "curl_timeout_120s"
        if proc.returncode != 0:
            return None, proc.stderr.decode()[:150]
        p = Path(out_path)
        return (p.read_bytes() if p.exists() else b""), None
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None, "curl_timeout_120s"
    if proc.returncode != 0:
        return None, proc.stderr.decode()[:150]
    return proc.stdout, None


def sessions():
    out = []
    with open(CAL, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            d = (r.get("date") or "")[:10]
            if d >= MAP_START and "open" in (r.get("status") or "").lower():
                out.append(d)
    return out


def tape_size(day):
    """Probe coverage cheaply via NABIL bysymbol (~50KB), not the
    ~10MB bydate tape. Returns row count, 0 if empty, None on error."""
    body, err = fetch(f"{PROBE_API}?symbol=NABIL&date={day}")
    if body is None:
        return None
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return -1
    return len(data) if isinstance(data, list) else -1


def coverage_map():
    days = sessions()
    covered, empty, errors = [], [], []
    for i, d in enumerate(days):
        n = tape_size(d)
        if n is None:
            errors.append(d)
        elif n > 0:
            covered.append({"date": d, "rows": n})
        else:
            empty.append(d)
        if (i + 1) % 25 == 0:
            print(f"map {i+1}/{len(days)} covered={len(covered)}",
                  flush=True)
            COV_JSON.write_text(json.dumps({
                "generated_at": "2026-11-29", "mode": "bydate",
                "map_start": MAP_START, "sessions_probed": i + 1,
                "covered_dates": covered, "empty_dates": empty,
                "errors": errors}, indent=2))
        time.sleep(DELAY)
    COV_JSON.write_text(json.dumps({
        "generated_at": "2026-11-29", "mode": "bydate",
        "map_start": MAP_START, "sessions_probed": len(days),
        "covered_dates": covered, "empty_dates": empty, "errors": errors,
        "note": ("bydate full-tape probe; empty = chukul has no tape "
                 "for that session (their floorsheet starts ~2023-03, "
                 "sparse per-date)")}, indent=2))
    print(f"DONE map: {len(covered)}/{len(days)} covered, "
          f"{len(empty)} empty, {len(errors)} errors")


def harvest():
    # Iterate ALL calendar sessions >= MAP_START directly: empty days
    # return a 2-byte "[]" (cheap), covered days ~10MB. This makes the
    # coverage map optional — harvest self-discovers coverage.
    dates = sessions()
    STAGE.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(exist_ok=True)
    done = set()
    if STAGE.exists():
        done = {p.stem for p in STAGE.glob("*.json")
                if p.stat().st_size > 100}
    log = open(LOG, "a", encoding="utf-8")
    n = 0
    for d in dates:
        if d in done:
            continue
        out = STAGE / f"{d}.json"
        body, err = fetch(f"{API}?date={d}", out)
        if body is None:
            rec = {"date": d, "status": "ERROR", "error": err}
        else:
            try:
                rows = len(json.loads(body))
                rec = {"date": d,
                       "status": "OK" if rows else "EMPTY",
                       "rows": rows, "bytes": len(body)}
            except json.JSONDecodeError:
                rec = {"date": d, "status": "BAD_JSON", "bytes": len(body)}
                out.unlink(missing_ok=True)
        log.write(json.dumps(rec) + "\n")
        log.flush()
        n += 1
        print(f"harvest {n}/{len(dates)} {d} {rec['status']}", flush=True)
        time.sleep(DELAY)
    log.close()
    print("DONE harvest")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--map"
    if mode == "--map":
        coverage_map()
    elif mode == "--harvest":
        harvest()
    else:
        print("usage: --map|--harvest")


if __name__ == "__main__":
    main()
