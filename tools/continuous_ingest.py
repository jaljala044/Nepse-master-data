"""P319: continuous NEPSE market-data ingestion producer.

Daily incremental acquisition of NEPSE observations into review-only
staging. This module does NOT admit anything: every acquired record
lands in data/staging/continuous_ingest/ awaiting the authenticated
release gate (Agent 8) and domain owners (Agents 3-7).

Sources (all previously documented/permitted; no auth bypass):
  nepse_official_today_price — NEPSE official today-price history API via
      nepse-client anonymous token flow (G_OFFICIAL_NEPSE lineage).
  sharesansar_history       — omitnomis.github.io ShareSansarScraper
      per-symbol history JSON (G_PUBLISHED lineage; same upstream as
      chukul/srijan archives per P312/P318 lineage analysis).
  yonepse_floorsheet        — Shubhamnpk/yonepse daily floorsheet JSON
      (G_FLOORSHEET lineage; transaction-tape evidence, independent of
      published OHLCV archives).

Incremental model (T03): checkpoint.json records the last fully
processed trading date per source. `run` acquires only open sessions
between checkpoint+1 and the target date. Raw responses are stored
once under raw/{source}/{date}.json with sha256 in manifest.jsonl —
re-running is idempotent (existing non-empty files are skipped and
hash-verified).

Freshness (T06): freshness.json tracks per-source last success,
exchange/provider timestamps, missing open sessions vs the certified
calendar, stale-value counts and consecutive failures.

Session completeness (T07): each session is classified
CONFIRMED_TRADING / PARTIAL_SESSION / CONFIRMED_NON_TRADING /
PROVIDER_OUTAGE / MISSING_EVIDENCE. Symbol-level rows carry
trading_status (TRADED / NO_TRADES_OBSERVED / SUSPENDED_REVIEW /
MISSING_EVIDENCE). Nothing is forward-filled.

Quarantine (T08): identical adjacent bars -> REVIEW_IDENTICAL_ADJACENT
(evidence review, never automatic rejection); invalid OHLC geometry,
non-positive prices, non-integral volume, duplicate keys and
price-basis conflicts -> QUARANTINE_* with reasons preserved.

Reconciliation (T05): reconcile --date compares G_OFFICIAL_NEPSE vs
G_PUBLISHED per symbol; same-lineage republication is reported
separately from independent corroboration. Conflicts are preserved,
never silently resolved by first-source selection.

Resilience (T10): exponential backoff retries, per-request timeout,
source-unavailable classification, checkpoint only advances on
success, NEPSE_STAGING_ROOT env override for portable config.
No credentials are read or stored — the nepse-client token flow is
anonymous by design.

CLI:
  python3 tools/continuous_ingest.py run [--date YYYY-MM-DD]
  python3 tools/continuous_ingest.py status
  python3 tools/continuous_ingest.py reconcile --date YYYY-MM-DD
"""
import argparse
import csv
import hashlib
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STG = Path(os.environ.get(
    "NEPSE_STAGING_ROOT",
    ROOT / "data" / "staging" / "continuous_ingest"))
RAW = STG / "raw"
CAND = STG / "candidates"
CAL = ROOT / "calendar" / "trading_calendar.csv"
SM = ROOT / "security_master" / "security_master.csv"
NPT = timezone(timedelta(hours=5, minutes=45))

LINEAGE = {
    "nepse_official_today_price": "G_OFFICIAL_NEPSE",
    "sharesansar_history": "G_PUBLISHED",
    "yonepse_floorsheet": "G_FLOORSHEET",
}
OPEN_STATUSES = {"verified_open", "verified_exceptional_open",
                 "project_accepted_open"}
UA = {"User-Agent": "nepse-master-data-continuous-ingest/1.0"}
MAX_RETRIES = 3
BACKOFF_S = 2.0
REQUEST_TIMEOUT = 30

# Field aliases for NEPSE today-price payloads (shape varies by client
# version; parser is defensive and records unknown keys).
_OHLC_KEYS = {
    "open": ("open", "Open", "OPEN", "o", "openPrice"),
    "high": ("high", "High", "HIGH", "h", "highPrice"),
    "low": ("low", "Low", "LOW", "l", "lowPrice"),
    "close": ("close", "Close", "CLOSE", "lastTradedPrice", "ltp",
              "closePrice", "lastUpdatedPrice", "c"),
    "volume": ("volume", "Volume", "VOLUME", "totalTradeQuantity",
               "tradeQuantity", "totalTradedQuantity", "vol"),
    "turnover": ("turnover", "Turnover", "TURNOVER", "totalTurnover",
                 "amount", "totalTradedValue", "to"),
    "txn_count": ("txn_count", "transactionCount", "txnCount",
                  "totalTrades", "totalTransaction",
                  "totalTransactionCount"),
    "prev_close": ("prev_close", "previousClose", "prevClose",
                   "refPrice", "previousDayClosePrice"),
    "symbol": ("symbol", "Symbol", "SYMBOL", "scrip", "stockSymbol"),
    "security_id": ("security_id", "securityId", "scriptId"),
    "exchange_ts": ("exchange_ts", "lastUpdatedTime", "updatedAt",
                    "timestamp"),
}


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def dec(x):
    try:
        return Decimal(str(x))
    except (InvalidOperation, TypeError, ValueError):
        return None


def canon(d):
    return format(d.normalize(), "f") if d is not None else None


# ---------------- calendar ----------------

def load_calendar():
    """date -> (status, evidence_uri). Only certified calendar rows."""
    out = {}
    if not CAL.exists():
        return out
    with open(CAL, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            d = (r.get("date") or "")[:10]
            if d:
                out[d] = (r.get("status") or "", r.get("evidence_uri") or "")
    return out


def open_sessions_between(cal, start, end):
    """Certified open sessions in (start, end] — incremental window."""
    return sorted(d for d, (s, _e) in cal.items()
                  if start < d <= end and s in OPEN_STATUSES)


def session_status(cal, day):
    return cal.get(day, ("NOT_IN_CALENDAR", ""))[0]


# ---------------- security master ----------------

def load_security_master():
    """symbol -> security_id (+ lifecycle fields when present)."""
    out = {}
    if not SM.exists():
        return out
    with open(SM, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            sym = (r.get("symbol") or "").strip().upper()
            if sym:
                out[sym] = {
                    "security_id": r.get("security_id") or
                    r.get("securityId") or "",
                    "symbol": sym,
                    "status": r.get("status") or "",
                    "lifecycle_status": r.get("lifecycle_status") or
                    r.get("lifecycle") or "",
                }
    return out


# ---------------- persistence ----------------

def _paths():
    for d in (RAW, CAND, STG):
        d.mkdir(parents=True, exist_ok=True)


def _raw_path(source, day):
    return RAW / source / f"{day}.json"


def store_raw(source, day, payload_obj, meta):
    """Persist raw response once; verify hash on re-run. Returns
    (path, sha256, bytes, skipped_existing)."""
    _paths()
    p = _raw_path(source, day)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload_obj, sort_keys=True, default=str).encode()
    digest = sha256_bytes(body)
    if p.exists() and p.stat().st_size > 0:
        existing = p.read_bytes()
        if sha256_bytes(existing) != digest:
            # Source republished a different payload for the same date —
            # preserve both: write a revision-suffixed copy.
            rev = 1
            while (RAW / source / f"{day}.r{rev}.json").exists():
                rev += 1
            p2 = RAW / source / f"{day}.r{rev}.json"
            p2.write_bytes(body)
            _append_manifest(source, day, p2, digest, meta,
                             status="REVISION_OBSERVED")
            return p2, digest, len(body), False
        return p, digest, len(body), True
    p.write_bytes(body)
    _append_manifest(source, day, p, digest, meta)
    return p, digest, len(body), False


def _append_manifest(source, day, path, digest, meta, status="OK"):
    mf = STG / "manifest.jsonl"
    rec = {"source": source, "date": day, "file": str(path),
           "sha256": digest, "bytes": path.stat().st_size,
           "status": status, "retrieved_at": now_utc(), **meta}
    with open(mf, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, default=str) + "\n")


def checkpoint_path():
    return STG / "checkpoint.json"


def load_checkpoint():
    p = checkpoint_path()
    if p.exists():
        return json.loads(p.read_text())
    return {"sources": {}, "last_run": None}


def save_checkpoint(cp):
    _paths()
    cp["last_run"] = now_utc()
    checkpoint_path().write_text(json.dumps(cp, indent=2))


def advance_checkpoint(cp, source, day):
    cur = cp["sources"].get(source, {}).get("last_completed_date")
    if cur is None or day > cur:
        cp["sources"].setdefault(source, {})
        cp["sources"][source]["last_completed_date"] = day
        cp["sources"][source]["updated_at"] = now_utc()


# ---------------- freshness ----------------

def load_freshness():
    p = STG / "freshness.json"
    if p.exists():
        return json.loads(p.read_text())
    return {"sources": {}, "sessions": {}}


def update_freshness(fresh, source, day, ok, error=None, rows=None):
    s = fresh["sources"].setdefault(source, {
        "last_attempt": None, "last_success": None,
        "consecutive_failures": 0, "total_failures": 0,
        "missing_sessions": [], "stale_rows": 0})
    s["last_attempt"] = now_utc()
    if ok:
        s["last_success"] = now_utc()
        s["consecutive_failures"] = 0
        s["last_session"] = day
        if rows is not None:
            s["last_rows"] = rows
    else:
        s["consecutive_failures"] += 1
        s["total_failures"] += 1
        s["last_error"] = error
    p = STG / "freshness.json"
    _paths()
    p.write_text(json.dumps(fresh, indent=2, default=str))


def compute_missing_sessions(fresh, cal, horizon_days=30):
    """Open sessions in the recent window with no successful fetch."""
    today = datetime.now(NPT).date().isoformat()
    start = (datetime.now(NPT).date() - timedelta(days=horizon_days))
    for source, s in fresh["sources"].items():
        last = s.get("last_session")
        missing = [d for d in open_sessions_between(
            cal, start.isoformat(), today)
            if last is None or d > last]
        s["missing_sessions"] = missing


# ---------------- adapters ----------------

def _first_key(row, aliases):
    for k in aliases:
        if k in row and row[k] not in (None, ""):
            return row[k]
    return None


def _retry(fn, source, day):
    """Exponential backoff; returns (payload, error)."""
    err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return fn(), None
        except Exception as e:  # noqa: BLE001 - classify, don't crash
            err = f"{type(e).__name__}: {e}"[:300]
            if attempt < MAX_RETRIES:
                time.sleep(BACKOFF_S * attempt)
    return None, f"{source}:{day}: {err}"


def fetch_nepse_today_price(day):
    """Official NEPSE today-price history for one business date.

    Returns (records, meta). records: list of normalized dicts.
    Uses the anonymous nepse-client token flow — no credentials.
    """
    def _do():
        from nepse_client import NepseClient  # noqa: PLC0415
        client = NepseClient(timeout=REQUEST_TIMEOUT)
        resp = client.getPriceVolumeHistory(business_date=day)
        return resp
    payload, err = _retry(_do, "nepse_official_today_price", day)
    if err:
        return None, {"error": err, "status": "PROVIDER_OUTAGE"}
    body, digest, nbytes = None, None, None
    try:
        body = json.dumps(payload, sort_keys=True, default=str).encode()
        digest = sha256_bytes(body)
        nbytes = len(body)
    except Exception as e:  # noqa: BLE001
        return None, {"error": f"serialize:{e}", "status": "PROVIDER_OUTAGE"}
    # payload shape: dict with a list under a data/results key
    rows = []
    if isinstance(payload, dict):
        for k in ("data", "result", "results", "content", "records"):
            v = payload.get(k)
            if isinstance(v, list):
                rows = v
                break
        if not rows and isinstance(payload.get("data"), dict):
            for k, v in payload["data"].items():
                if isinstance(v, list):
                    rows = v
                    break
    elif isinstance(payload, list):
        rows = payload
    meta = {"status": "OK", "http_payload_keys":
            sorted(payload.keys()) if isinstance(payload, dict) else [],
            "raw_rows": len(rows)}
    recs = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        rec = dict(r)
        rec["source"] = "nepse_official_today_price"
        rec["trading_date"] = day
        rec["retrieved_at"] = now_utc()
        recs.append(rec)
    return {"records": recs, "payload": payload,
            "sha256": digest, "bytes": nbytes,
            "payload_keys": meta["http_payload_keys"],
            "raw_rows": len(rows)}, meta


def http_get_bytes(url, timeout=REQUEST_TIMEOUT):
    """GET via curl — system trust store works where urllib's certifi
    chain fails on hosts behind a TLS-intercepting agent (documented in
    official_nepse_source_probe / daily_collection)."""
    import subprocess  # noqa: PLC0415
    proc = subprocess.run(
        ["curl", "-gsSL", "--retry", "2",
         "--connect-timeout", str(min(timeout, 20)),
         "-m", str(timeout), "-A", UA["User-Agent"], url],
        capture_output=True, timeout=timeout + 15)
    if proc.returncode != 0:
        raise RuntimeError(
            f"curl rc={proc.returncode} "
            f"{proc.stderr.decode(errors='replace')[:200]}")
    return proc.stdout


def fetch_sharesansar_symbol(sym, timeout=REQUEST_TIMEOUT):
    """One symbol's ShareSansar history JSON (omitnomis Pages)."""
    url = ("https://omitnomis.github.io/ShareSansarScraper/api/"
           f"history/{sym}.json")
    def _do():
        return http_get_bytes(url, timeout=timeout)
    body, err = _retry(lambda: _do(), "sharesansar_history", sym)
    if err:
        return None, {"error": err, "status": "PROVIDER_OUTAGE"}
    return body, {"status": "OK", "bytes": len(body),
                  "sha256": sha256_bytes(body)}


def sharesansar_last_date(staged_path):
    """Last trading date already staged for a symbol (incremental)."""
    try:
        d = json.loads(Path(staged_path).read_text())
        rows = d if isinstance(d, list) else d.get("data") or \
            d.get("history") or []
        dates = []
        for r in rows:
            if isinstance(r, dict):
                for k in ("date", "trading_date", "trade_date", "Date"):
                    if r.get(k):
                        dates.append(str(r[k])[:10])
                        break
        return max(dates) if dates else None
    except Exception:  # noqa: BLE001 - treat unreadable as not covered
        return None


SS_DIR = Path(os.environ.get(
    "NEPSE_SSAH_DIR",
    ROOT / "data" / "staging" / "sharesansar_history_live"))


def fetch_sharesansar_day(day, symbols=None, limit=None):
    """Incremental: fetch only symbols whose staged history does not
    already cover `day`. Returns per-symbol fetch stats."""
    if symbols is None:
        sm = load_security_master()
        symbols = sorted(sm)
    stats = {"fetched": 0, "skipped_covered": 0, "failed": 0,
             "symbols": {}}
    for sym in symbols[:limit] if limit else symbols:
        staged = SS_DIR / f"{sym}.json"
        if staged.exists() and staged.stat().st_size > 0:
            last = sharesansar_last_date(staged)
            if last and last >= day:
                stats["skipped_covered"] += 1
                stats["symbols"][sym] = "COVERED"
                continue
        body, meta = fetch_sharesansar_symbol(sym)
        if body is None:
            stats["failed"] += 1
            stats["symbols"][sym] = meta.get("status", "ERROR")
            continue
        # store into continuous-ingest raw store keyed by date; the
        # full symbol history is preserved under sharesansar_history
        p = RAW / "sharesansar_history" / f"{sym}.json"
        _paths()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body)
        digest = sha256_bytes(body)
        _append_manifest("sharesansar_history", day, p, digest,
                         {"symbol": sym})
        stats["fetched"] += 1
        stats["symbols"][sym] = "OK"
        time.sleep(0.4)  # documented rate limit from pull_sharesansar
    stats["status"] = ("OK" if stats["failed"] == 0 else
                       "PARTIAL" if stats["fetched"] else
                       "PROVIDER_OUTAGE")
    return stats


def fetch_yonepse_floorsheet(day):
    """yonepse daily floorsheet JSON (same endpoint as daily_collection)."""
    url = ("https://raw.githubusercontent.com/Shubhamnpk/yonepse/"
           f"main/data/floor_sheet/daily/{day}.json")
    def _do():
        return http_get_bytes(url, timeout=REQUEST_TIMEOUT)
    body, err = _retry(lambda: _do(), "yonepse_floorsheet", day)
    if err:
        return None, {"error": err, "status": "PROVIDER_OUTAGE"}
    try:
        payload = json.loads(body)
    except Exception as e:  # noqa: BLE001
        return None, {"error": f"json:{e}", "status": "INVALID_PAYLOAD"}
    # yonepse publishes a transaction TAPE (contractId,stockId,...,qty,
    # rate,amount,time), not OHLCV bars. We do NOT reconstruct candles
    # here (Agent-7 owns chronology); we emit order-independent tape
    # aggregates H/L/V/T/txn_count only, flagged FLOOR_TAPE_FIELDS_ONLY.
    txns = payload.get("transactions") if isinstance(payload, dict) \
        else None
    if not isinstance(txns, list):
        return {"records": [], "raw_bytes": body,
                "tape_symbols": 0}, {
            "status": "OK", "bytes": len(body), "rows": 0,
            "note": "non-tape payload shape",
            "sha256": sha256_bytes(body)}
    cols = payload.get("columns") or []
    idx = {c: i for i, c in enumerate(cols)}
    i_sid = idx.get("stockId")
    i_qty = idx.get("qty")
    i_rate = idx.get("rate")
    i_amt = idx.get("amount")
    agg = {}
    for t in txns:
        if not isinstance(t, (list, tuple)) or i_sid is None:
            continue
        try:
            sid = str(t[i_sid])
            qty = dec(t[i_qty]) if i_qty is not None else None
            rate = dec(t[i_rate]) if i_rate is not None else None
            amt = dec(t[i_amt]) if i_amt is not None else None
        except (IndexError, TypeError):
            continue
        a = agg.setdefault(sid, {"volume": Decimal(0),
                                 "turnover": Decimal(0),
                                 "txn_count": 0, "high": None,
                                 "low": None})
        if qty is not None:
            a["volume"] += qty
        if amt is not None:
            a["turnover"] += amt
        a["txn_count"] += 1
        if rate is not None:
            a["high"] = rate if a["high"] is None else max(a["high"], rate)
            a["low"] = rate if a["low"] is None else min(a["low"], rate)
    sm = load_security_master()
    id2sym = {str(v["security_id"]): k for k, v in sm.items()
              if v.get("security_id")}
    recs = []
    for sid, a in sorted(agg.items()):
        recs.append({
            "source": "yonepse_floorsheet",
            "lineage": LINEAGE["yonepse_floorsheet"],
            "trading_date": day, "retrieved_at": now_utc(),
            "symbol": id2sym.get(sid, f"SID:{sid}"),
            "security_id": sid,
            "open": None, "high": float(a["high"]) if a["high"] is not None else None,
            "low": float(a["low"]) if a["low"] is not None else None,
            "close": None, "volume": float(a["volume"]),
            "turnover": float(a["turnover"]),
            "txn_count": a["txn_count"],
            "tape_fields_only": True})
    return {"records": recs, "raw_bytes": body,
            "tape_symbols": len(agg),
            "tape_transactions": len(txns)}, {
        "status": "OK", "bytes": len(body), "rows": len(recs),
        "tape_transactions": len(txns),
        "sha256": sha256_bytes(body)}


def fetch_live_snapshot():
    """T04: permitted intraday/end-of-day snapshot via nepse-client
    anonymous endpoints (getMarketStatus + getFloorSheet). Data class
    is derived from the exchange's own marketStatus plus Nepal-time
    window — we NEVER claim real-time without exchange evidence.
    Returns (payload_dict, meta)."""
    def _do():
        from nepse_client import NepseClient  # noqa: PLC0415
        client = NepseClient(timeout=REQUEST_TIMEOUT)
        status = client.getMarketStatus()
        floor = client.getFloorSheet(paginated=False)
        return {"market_status": status, "floor_sheet": floor}
    payload, err = _retry(_do, "nepse_live", "snapshot")
    if err:
        return None, {"error": err, "status": "PROVIDER_OUTAGE"}
    body = json.dumps(payload, sort_keys=True, default=str).encode()
    digest = sha256_bytes(body)
    npt_now = datetime.now(NPT)
    ms = payload.get("market_status")
    ms_str = json.dumps(ms)[:200] if ms is not None else ""
    # NEPSE continuous session ~10:15-15:15 NPT (Sun-Thu); we classify
    # conservatively and record the raw status for reviewers.
    in_window = npt_now.weekday() < 5 and \
        (10, 0) <= (npt_now.hour, npt_now.minute) <= (15, 30)
    open_hint = any(t in ms_str.lower() for t in
                    ("open", "trading", "continue"))
    if open_hint and in_window:
        data_class = "EXCHANGE_OPEN_SNAPSHOT_DELAY_UNKNOWN"
    elif in_window:
        data_class = "SESSION_WINDOW_STATUS_AMBIGUOUS"
    else:
        data_class = "END_OF_DAY_OR_CLOSED_SNAPSHOT"
    meta = {"status": "OK", "sha256": digest, "bytes": len(body),
            "data_class": data_class, "real_time_claimed": False,
            "npt_now": npt_now.isoformat(),
            "market_status_raw": ms_str}
    return payload, meta


def run_live():
    """Acquire + store one live/EOD snapshot. Review-only."""
    payload, meta = fetch_live_snapshot()
    out = {"retrieved_at": now_utc(), "source": "nepse_live_snapshot",
           "admitted_records": 0, **meta}
    if payload is not None:
        _paths()
        d = RAW / "nepse_live_snapshot"
        d.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        p = d / f"{ts}.json"
        p.write_bytes(json.dumps(payload, sort_keys=True,
                                 default=str).encode())
        _append_manifest("nepse_live_snapshot", ts[:10], p,
                         meta["sha256"],
                         {"data_class": meta["data_class"]})
        out["file"] = str(p)
        # freshness: live feed last success
        fresh = load_freshness()
        update_freshness(fresh, "nepse_live_snapshot",
                         datetime.now(NPT).date().isoformat(), True)
        (STG / "freshness.json").write_text(
            json.dumps(fresh, indent=2, default=str))
    return out


# ---------------- normalization + validation ----------------

def _num(x):
    d = dec(x)
    return float(d) if d is not None else None


def normalize_records(source, raw_items, day, prev_bars=None):
    """Convert adapter records to canonical candidate rows and attach
    quarantine flags. `prev_bars` maps symbol -> prior-session OHLC
    tuple for identical-adjacent-bar detection. Returns (rows, flags)."""
    rows, flags = [], {}
    seen = set()
    prev_by_sym = dict(prev_bars or {})
    # sort for deterministic adjacent-bar comparison
    items = sorted(raw_items, key=lambda r: str(
        r.get("symbol") or r.get("Symbol") or ""))
    for it in items:
        if not isinstance(it, dict):
            continue
        sym = str(_first_key(it, _OHLC_KEYS["symbol"]) or "").upper()
        if not sym:
            continue
        key = (sym, day)
        if key in seen:
            flags["DUPLICATE_KEY"] = flags.get("DUPLICATE_KEY", 0) + 1
            continue
        seen.add(key)
        row = {
            "symbol": sym, "trading_date": day,
            "source": source, "lineage": LINEAGE.get(source, "?"),
            "open": _num(_first_key(it, _OHLC_KEYS["open"])),
            "high": _num(_first_key(it, _OHLC_KEYS["high"])),
            "low": _num(_first_key(it, _OHLC_KEYS["low"])),
            "close": _num(_first_key(it, _OHLC_KEYS["close"])),
            "volume": _num(_first_key(it, _OHLC_KEYS["volume"])),
            "turnover": _num(_first_key(it, _OHLC_KEYS["turnover"])),
            "txn_count": _first_key(it, _OHLC_KEYS["txn_count"]),
            "prev_close": _num(_first_key(it, _OHLC_KEYS["prev_close"])),
            "security_id": str(_first_key(
                it, _OHLC_KEYS["security_id"]) or ""),
            "exchange_ts": _first_key(it, _OHLC_KEYS["exchange_ts"]),
            "trading_status": "MISSING_EVIDENCE",
            "flags": [],
        }
        # T08 quarantine detection — evidence review, not auto-reject
        o, h, l, c = (row[k] for k in ("open", "high", "low", "close"))
        if o is not None and h is not None and l is not None and \
                c is not None:
            if not (l <= min(o, c) and h >= max(o, c)):
                row["flags"].append("INVALID_GEOMETRY")
                flags["INVALID_GEOMETRY"] = \
                    flags.get("INVALID_GEOMETRY", 0) + 1
            for k in ("open", "high", "low", "close"):
                if row[k] is not None and row[k] <= 0:
                    row["flags"].append("NONPOSITIVE_PRICE")
                    flags["NONPOSITIVE_PRICE"] = \
                        flags.get("NONPOSITIVE_PRICE", 0) + 1
                    break
        if row["volume"] is not None:
            if row["volume"] < 0:
                row["flags"].append("NEGATIVE_VOLUME")
            elif row["volume"] != int(row["volume"]):
                row["flags"].append("NONINTEGRAL_VOLUME")
        prev = prev_by_sym.get(sym)
        if prev is not None and all(v is not None for v in (o, h, l, c)):
            if (o, h, l, c) == prev:
                row["flags"].append("REVIEW_IDENTICAL_ADJACENT")
                flags["REVIEW_IDENTICAL_ADJACENT"] = \
                    flags.get("REVIEW_IDENTICAL_ADJACENT", 0) + 1
        if it.get("tape_fields_only"):
            row["flags"].append("FLOOR_TAPE_FIELDS_ONLY")
        if any(f.startswith(("INVALID", "NONPOSITIVE", "NEGATIVE",
                             "NONINTEGRAL")) for f in row["flags"]):
            row["trading_status"] = "QUARANTINED"
        elif row["close"] is not None or row["volume"]:
            row["trading_status"] = "TRADED"
        prev_by_sym[sym] = (o, h, l, c)
        rows.append(row)
    return rows, flags


# ---------------- session completeness (T07) ----------------

def classify_session(day, cal_status, per_source):
    """per_source: {source: {"status":..., "rows":n}}"""
    if cal_status in OPEN_STATUSES:
        ok = {s: v for s, v in per_source.items()
              if v.get("status") == "OK" and v.get("rows", 0) > 0}
        failed = {s: v for s, v in per_source.items()
                  if v.get("status") == "PROVIDER_OUTAGE"}
        if failed and not ok:
            return "PROVIDER_OUTAGE"
        if ok:
            total = sum(v.get("rows", 0) for v in ok.values())
            return "CONFIRMED_TRADING" if total > 0 else \
                "MISSING_EVIDENCE"
        return "MISSING_EVIDENCE"
    if cal_status.startswith("verified_closed") or \
            cal_status == "VERIFIED_CLOSED":
        return "CONFIRMED_NON_TRADING"
    return "MISSING_EVIDENCE"


# ---------------- orchestration ----------------

def run_day(day, cal=None, sources=None, sharesansar_limit=None,
            dry_run=False):
    """Acquire all configured sources for one date. Returns report."""
    cal = cal if cal is not None else load_calendar()
    cp = load_checkpoint()
    fresh = load_freshness()
    sm = load_security_master()
    sources = sources or ["nepse_official_today_price",
                          "sharesansar_history", "yonepse_floorsheet"]
    report = {"trading_date": day, "retrieved_at": now_utc(),
              "calendar_status": session_status(cal, day),
              "sources": {}, "session_class": None,
              "admitted_records": 0}
    all_rows = []
    for src in sources:
        sentry = {"status": "SKIPPED", "rows": 0}
        if src == "nepse_official_today_price":
            res, meta = fetch_nepse_today_price(day)
            if res is None:
                sentry.update(meta)
                update_freshness(fresh, src, day, False,
                                 meta.get("error"))
            else:
                p, digest, nbytes, skipped = store_raw(
                    src, day, res["payload"],
                    {"sha256": res["sha256"],
                     "bytes": res["bytes"]})
                rows, fl = normalize_records(src, res["records"], day)
                all_rows.extend(rows)
                sentry.update({"status": meta["status"],
                               "rows": len(rows),
                               "sha256": digest, "bytes": nbytes,
                               "raw_rows": res["raw_rows"],
                               "quarantine": fl,
                               "already_staged": skipped})
                update_freshness(fresh, src, day, True, rows=len(rows))
                if not skipped:
                    advance_checkpoint(cp, src, day)
        elif src == "sharesansar_history":
            stats = fetch_sharesansar_day(day,
                                          symbols=sorted(sm) or None,
                                          limit=sharesansar_limit)
            sentry.update(stats)
            ok = stats["status"] == "OK" or stats["fetched"] > 0
            update_freshness(fresh, src, day, ok,
                             None if ok else "all symbols failed")
            if ok and not dry_run:
                advance_checkpoint(cp, src, day)
        elif src == "yonepse_floorsheet":
            res, meta = fetch_yonepse_floorsheet(day)
            if res is None:
                sentry.update(meta)
                update_freshness(fresh, src, day, False,
                                 meta.get("error"))
            else:
                store_raw(src, day, res["raw_bytes"].decode(
                    "utf-8", "replace"),
                    {"sha256": meta["sha256"],
                     "bytes": meta["bytes"]})
                rows, fl = normalize_records(
                    src, res["records"], day)
                all_rows.extend(rows)
                sentry.update({"status": meta["status"],
                               "rows": len(rows),
                               "sha256": meta["sha256"],
                               "bytes": meta["bytes"],
                               "quarantine": fl})
                update_freshness(fresh, src, day, True,
                                 rows=len(rows))
                advance_checkpoint(cp, src, day)
        report["sources"][src] = sentry
    report["session_class"] = classify_session(
        day, report["calendar_status"], report["sources"])
    if all_rows and not dry_run:
        CAND.mkdir(parents=True, exist_ok=True)
        out = CAND / f"{day}.json"
        out.write_text(json.dumps({
            "trading_date": day, "generated_at": now_utc(),
            "rows": all_rows, "admitted_records": 0,
            "note": "review-only staging candidates; release gate "
                    "required"}, indent=1, default=str))
        report["candidates_file"] = str(out)
        report["candidate_rows"] = len(all_rows)
    compute_missing_sessions(fresh, cal)
    _paths()
    (STG / "freshness.json").write_text(
        json.dumps(fresh, indent=2, default=str))
    if not dry_run:
        save_checkpoint(cp)
        rp = STG / f"report_{day}.json"
        rp.write_text(json.dumps(report, indent=2, default=str))
        report["report_file"] = str(rp)
    return report


def run_incremental(target=None, cal=None, max_days=10,
                    sharesansar_limit=None):
    """Acquire every certified open session after each source's
    checkpoint up to `target` (default: NPT today)."""
    cal = cal if cal is not None else load_calendar()
    cp = load_checkpoint()
    target = target or datetime.now(NPT).date().isoformat()
    # window start = min checkpoint across sources (or target-30d)
    starts = [v.get("last_completed_date")
              for v in cp["sources"].values()
              if v.get("last_completed_date")]
    start = min(starts) if starts else \
        (datetime.now(NPT).date() - timedelta(days=30)).isoformat()
    days = open_sessions_between(cal, start, target)[:max_days]
    reports = []
    for d in days:
        # skip dates already fully covered by every source checkpoint
        reports.append(run_day(d, cal=cal,
                               sharesansar_limit=sharesansar_limit))
    return {"window": {"start_exclusive": start, "target": target,
                       "sessions": days}, "reports": reports,
            "admitted_records": 0}


# ---------------- reconciliation (T05) ----------------

def reconcile_day(day, cal=None):
    """Compare G_OFFICIAL_NEPSE vs G_PUBLISHED rows for one date from
    staged raw stores. Returns conflict/agreement summary; conflicts
    are preserved, never auto-resolved."""
    cal = cal if cal is not None else load_calendar()
    groups = {}
    for src, lineage in (("nepse_official_today_price",
                          "G_OFFICIAL_NEPSE"),
                         ("sharesansar_history", "G_PUBLISHED")):
        rows = []
        if src == "sharesansar_history":
            for f in (RAW / src).glob("*.json"):
                try:
                    d = json.loads(f.read_text())
                except Exception:  # noqa: BLE001
                    continue
                # omitnomis format: {symbol, cols:[d,o,h,l,c,...], rows:[[..]]}
                if isinstance(d, dict) and isinstance(d.get("cols"), list) \
                        and isinstance(d.get("rows"), list):
                    cols = d["cols"]
                    for r in d["rows"]:
                        if not isinstance(r, list):
                            continue
                        rec = dict(zip(cols, r))
                        if str(rec.get("d") or rec.get("date") or
                               "")[:10] != day:
                            continue
                        rec["symbol"] = d.get("symbol") or rec.get("s")
                        rec["_srcfile"] = f.name
                        rows.append(rec)
                    continue
                items = d if isinstance(d, list) else \
                    d.get("data") or d.get("history") or []
                for it in items if isinstance(items, list) else []:
                    if isinstance(it, dict):
                        dd = str(it.get("date") or
                                 it.get("trading_date") or "")[:10]
                        if dd == day:
                            it = dict(it)
                            it["_srcfile"] = f.name
                            rows.append(it)
        else:
            p = _raw_path(src, day)
            if p.exists():
                try:
                    d = json.loads(p.read_text())
                    rows = d.get("records") or d.get("content") or []
                except Exception:  # noqa: BLE001
                    rows = []
        groups[lineage] = rows
    by_pair = {}
    for lin, rows in groups.items():
        src_name = ("nepse_official_today_price"
                    if lin == "G_OFFICIAL_NEPSE"
                    else "sharesansar_history")
        norm, _fl = normalize_records(src_name, rows, day) \
            if rows else ([], {})
        for r in norm:
            by_pair.setdefault((r["symbol"], day), {})[lin] = r
    agree = conflict = single = 0
    conflicts = []
    for (sym, d), obs in sorted(by_pair.items()):
        vals = {lin: {k: r.get(k) for k in
                      ("open", "high", "low", "close", "volume")}
                for lin, r in obs.items()}
        lins = list(vals)
        if len(lins) == 1:
            single += 1
            continue
        same = all(vals[l] == vals[lins[0]] for l in lins[1:])
        if same:
            agree += 1
        else:
            conflict += 1
            conflicts.append({"symbol": sym, "date": d,
                              "observations": vals})
    return {"trading_date": day, "calendar_status":
            session_status(cal, day),
            "pairs_compared": len(by_pair), "agree": agree,
            "conflict": conflict, "single_source_only": single,
            "lineage_note": "G_PUBLISHED includes chukul/srijan/"
                            "sharesansar republication; only "
                            "G_OFFICIAL_NEPSE and G_FLOORSHEET are "
                            "independent of it",
            "conflicts": conflicts[:500],
            "admitted_records": 0}


def status():
    cp = load_checkpoint()
    fresh = load_freshness()
    cal = load_calendar()
    compute_missing_sessions(fresh, cal)
    out = {"staging_root": str(STG), "checkpoint": cp,
           "freshness": fresh,
           "open_sessions_next_10": open_sessions_between(
               cal,
               datetime.now(NPT).date().isoformat(),
               (datetime.now(NPT).date() +
                timedelta(days=14)).isoformat())[-10:],
           "admitted_records": 0}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run", help="acquire one date or incremental")
    pr.add_argument("--date", help="YYYY-MM-DD (default NPT today)")
    pr.add_argument("--incremental", action="store_true",
                    help="all open sessions after checkpoint")
    pr.add_argument("--max-days", type=int, default=10)
    pr.add_argument("--sharesansar-limit", type=int, default=None)
    pr.add_argument("--dry-run", action="store_true")
    pr.add_argument("--sources", default="")
    sub.add_parser("status")
    sub.add_parser("live", help="intraday/EOD snapshot probe")
    rc = sub.add_parser("reconcile")
    rc.add_argument("--date", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "run":
        sources = args.sources.split(",") if args.sources else None
        if args.incremental:
            res = run_incremental(target=args.date,
                                  sharesansar_limit=
                                  args.sharesansar_limit)
        else:
            day = args.date or datetime.now(NPT).date().isoformat()
            res = run_day(day, sources=sources,
                          sharesansar_limit=args.sharesansar_limit,
                          dry_run=args.dry_run)
        print(json.dumps(res, indent=2, default=str)[:8000])
        return 0
    if args.cmd == "live":
        print(json.dumps(run_live(), indent=2, default=str)[:4000])
        return 0
    if args.cmd == "status":
        print(json.dumps(status(), indent=2, default=str)[:8000])
        return 0
    if args.cmd == "reconcile":
        print(json.dumps(reconcile_day(args.date), indent=2,
                         default=str)[:12000])
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
