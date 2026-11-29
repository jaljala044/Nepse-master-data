"""Harvest chukul.com per-symbol floorsheet (transaction-level).

Endpoint (verified live 2026-11-29):
  GET https://chukul.com/api/data/floorsheet?symbol={SYM}&date={YYYY-MM-DD}
  -> JSON array of {transaction, symbol, buyer, seller, quantity, rate,
                    amount} — one row per contract, that symbol, that day.

Coverage findings (probed): data exists ~2023-03 -> present, sparse
per-date (~50% of probed trading days), nothing before 2023-03.
Empty list [] = no data for that symbol-date (non-trading day for the
symbol, uncovered date, or genuinely zero trades — indistinguishable;
kept as EMPTY).

Modes:
  --map      probe one liquid symbol per calendar session -> coverage
             map evidence/chukul_floorsheet_coverage_map.json
  --harvest  for each covered date x each security_master symbol,
             fetch and store data/staging/chukul_floorsheet/
             {date}/{SYM}.json ; checkpointed + resumable

Politeness: ~3 req/s with jitter; honors robots-free public API used by
the site's own frontend. Review-only staging; no admission effect.
"""
import csv
import json
import random
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://chukul.com/api/data/floorsheet"
CAL = ROOT / "calendar/trading_calendar.csv"
SM = ROOT / "security_master/security_master.csv"
STAGE = ROOT / "data/staging/chukul_floorsheet"
COV_JSON = ROOT / "evidence/chukul_floorsheet_coverage_map_2026-11-29.json"
HARVEST_LOG = ROOT / "logs/chukul_floorsheet_harvest.jsonl"
MAP_START = "2023-01-01"
PROBE_SYMBOL = "NABIL"
DELAY = 0.35
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 Chrome/120 Safari/537.36"}


def http_json(url, retries=3):
    import subprocess
    for i in range(retries):
        try:
            # curl: system certs work where this Python's urllib chain fails
            proc = subprocess.run(
                ["curl", "-gsSL", "--http1.1", "--connect-timeout", "15",
                 "--retry", "1", "-A",
                 "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                 "AppleWebKit/537.36 Chrome/120 Safari/537.36",
                 url],
                capture_output=True, timeout=45)
            if proc.returncode != 0:
                raise RuntimeError(f"curl rc={proc.returncode} "
                                   f"{proc.stderr[:120]!r}")
            return json.loads(proc.stdout)
        except Exception as e:  # noqa: BLE001
            if i == retries - 1:
                return {"__error__": str(e)[:200]}
            time.sleep(2 * (i + 1))


def sessions():
    out = []
    with open(CAL, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            d = (r.get("date") or "")[:10]
            st = (r.get("status") or "").lower()
            if d >= MAP_START and "open" in st:
                out.append(d)
    return out


def load_symbols():
    syms = []
    with open(SM, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            s = (r.get("symbol") or "").strip().upper()
            if s:
                syms.append(s)
    return syms


def coverage_map():
    days = sessions()
    covered, empty, errors = [], [], []
    for i, d in enumerate(days):
        res = http_json(f"{API}?symbol={PROBE_SYMBOL}&date={d}")
        if isinstance(res, dict) and "__error__" in res:
            errors.append({"date": d, "error": res["__error__"]})
        elif isinstance(res, list) and res:
            covered.append({"date": d, "n_transactions": len(res)})
        else:
            empty.append(d)
        if (i + 1) % 50 == 0:
            print(f"map {i+1}/{len(days)} covered={len(covered)}",
                  flush=True)
            COV_JSON.write_text(json.dumps({
                "generated_at": "2026-11-29", "mode": "map",
                "probe_symbol": PROBE_SYMBOL, "map_start": MAP_START,
                "sessions_probed": i + 1, "covered_dates": covered,
                "empty_dates": empty, "errors": errors,
            }, indent=2))
        time.sleep(DELAY + random.random() * 0.2)
    COV_JSON.write_text(json.dumps({
        "generated_at": "2026-11-29", "mode": "map",
        "probe_symbol": PROBE_SYMBOL, "map_start": MAP_START,
        "sessions_probed": len(days), "covered_dates": covered,
        "empty_dates": empty, "errors": errors,
        "note": ("covered = probe symbol returned >=1 transaction; "
                 "empty may mean uncovered date OR symbol had no trades "
                 "(unlikely for NABIL) — treat as chukul tape gap"),
    }, indent=2))
    print(f"DONE map: {len(covered)}/{len(days)} covered")


def harvest():
    cov = json.loads(COV_JSON.read_text())
    dates = sorted(c["date"] for c in cov["covered_dates"])
    syms = load_symbols()
    STAGE.mkdir(parents=True, exist_ok=True)
    HARVEST_LOG.parent.mkdir(exist_ok=True)
    done = set()
    if HARVEST_LOG.exists():
        for line in HARVEST_LOG.read_text().splitlines():
            try:
                rec = json.loads(line)
                if rec.get("status") == "OK":
                    done.add((rec["date"], rec["symbol"]))
            except json.JSONDecodeError:
                pass
    log = open(HARVEST_LOG, "a", encoding="utf-8")
    n = 0
    t0 = time.time()
    for d in dates:
        ddir = STAGE / d
        ddir.mkdir(parents=True, exist_ok=True)
        for s in syms:
            if (d, s) in done:
                continue
            out = ddir / f"{s}.json"
            if out.exists() and out.stat().st_size > 2:
                rec = {"date": d, "symbol": s, "status": "OK",
                       "bytes": out.stat().st_size, "resumed": True}
            else:
                res = http_json(f"{API}?symbol={s}&date={d}")
                if isinstance(res, dict) and "__error__" in res:
                    rec = {"date": d, "symbol": s, "status": "ERROR",
                           "error": res["__error__"]}
                elif isinstance(res, list):
                    out.write_text(json.dumps(res))
                    rec = {"date": d, "symbol": s, "status": "OK",
                           "n": len(res), "bytes": out.stat().st_size}
                else:
                    rec = {"date": d, "symbol": s, "status": "BAD_RESPONSE"}
                time.sleep(DELAY + random.random() * 0.2)
            log.write(json.dumps(rec) + "\n")
            log.flush()
            n += 1
            if n % 200 == 0:
                rate = n / max(time.time() - t0, 1)
                print(f"harvest {n} reqs, {rate:.1f}/s, "
                      f"last={d}/{s}", flush=True)
    log.close()
    print("DONE harvest")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--map"
    if mode == "--map":
        coverage_map()
    elif mode == "--harvest":
        harvest()
    else:
        print("usage: harvest_chukul_floorsheet.py --map|--harvest")


if __name__ == "__main__":
    main()
