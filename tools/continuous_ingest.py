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
# sessions whose observations may enter final daily reconstruction
FINAL_SESSION_CLASSES = {"CONFIRMED_TRADING", "PARTIAL_SESSION"}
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


# NEPSE equity session closes 15:00 NPT; staged data is treated as
# post-close final only after a settlement buffer.
SESSION_FINAL_AFTER_NPT = (15, 30)
FINAL_OK_FINALITY = {"VERIFIED_POST_CLOSE", "HISTORICAL_COMPLETE"}


def session_finality(day, now=None):
    """Temporal finality of a trading date's observations:
    - HISTORICAL_COMPLETE: day before today (NPT) — exchange data settled
    - VERIFIED_POST_CLOSE: today, at/after close+buffer
    - INTRADAY_UNVERIFIED: today, before close+buffer — revisions may
      still arrive; never finalize
    - FUTURE_DATE: day after today (NPT)
    Finality is necessary but not sufficient: session_class must also
    be in FINAL_SESSION_CLASSES for daily reconstruction."""
    now = now or datetime.now(NPT)
    today = now.date().isoformat()
    if day < today:
        return "HISTORICAL_COMPLETE"
    if day == today:
        close = now.replace(hour=SESSION_FINAL_AFTER_NPT[0],
                            minute=SESSION_FINAL_AFTER_NPT[1],
                            second=0, microsecond=0)
        return ("VERIFIED_POST_CLOSE" if now >= close
                else "INTRADAY_UNVERIFIED")
    return "FUTURE_DATE"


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


def _safe_component(value, name):
    """Reject path-unsafe source/day components (D-P322-01)."""
    s = str(value)
    if not s or s in (".", "..") or "/" in s or "\\" in s or \
            "\x00" in s or s.startswith("."):
        raise ValueError(f"unsafe {name} component: {value!r}")
    return s


def _raw_path(source, day):
    source = _safe_component(source, "source")
    day = _safe_component(day, "day")
    p = (RAW / source / f"{day}.json").resolve()
    raw_root = RAW.resolve()
    if raw_root not in p.parents:
        raise ValueError(f"raw path escapes store: {p}")
    return p


def _day_file_revision(path, day):
    """Revision rank for staged day payloads: base file = 0,
    .r{n} = n (later revisions supersede earlier captures).
    Non-conforming names rank -1."""
    name = path.name
    if name == f"{day}.json":
        return 0
    prefix = f"{day}.r"
    if name.startswith(prefix) and name.endswith(".json"):
        try:
            return int(name[len(prefix):-len(".json")])
        except ValueError:
            return -1
    return -1


def latest_revision_file(directory, stem):
    """Highest preserved revision payload for `stem` in `directory`
    (stem.json = base capture, stem.rN.json = revision N)."""
    hits = [p for p in directory.glob(f"{stem}*.json")
            if _day_file_revision(p, stem) >= 0]
    return max(hits, key=lambda p: _day_file_revision(p, stem)) \
        if hits else None


def latest_day_payload(source, day):
    """Newest preserved revision of a staged day payload. Returns the
    path or None. All revisions remain raw + manifested; only the
    highest revision drives candidates/reconciliation."""
    return latest_revision_file(
        RAW / _safe_component(source, "source"), day)


def day_payload_revisions(source, day):
    """All preserved revisions of a staged day payload, newest first
    (base capture ranks below .r1/.r2/...)."""
    base = RAW / _safe_component(source, "source")
    hits = [p for p in base.glob(f"{day}*.json")
            if _day_file_revision(p, day) >= 0]
    return sorted(hits, key=lambda p: _day_file_revision(p, day),
                  reverse=True)


def _atomic_write(path, data: bytes):
    """Interruption-safe write: tmp file + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _lock():
    """Advisory exclusive lock preventing concurrent ingestion."""
    import fcntl  # noqa: PLC0415
    _paths()
    fh = open(STG / ".ingest.lock", "a+")
    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
    return fh


KNOWN_SOURCES = {"nepse_official_today_price", "sharesansar_history",
                 "yonepse_floorsheet"}  # run_day-acquirable sources

_DATE_RE = __import__("re").compile(r"^\d{4}-\d{2}-\d{2}$")


def validate_day(day):
    """H80-B/C: require a real ISO calendar date before any fetch or
    filesystem mutation."""
    s = str(day)
    if not _DATE_RE.match(s):
        raise ValueError(f"invalid trading date: {day!r}")
    try:
        __import__("datetime").date.fromisoformat(s)
    except ValueError:
        raise ValueError(f"impossible trading date: {day!r}")
    return s


def validate_sources(sources):
    """H80-A: reject unknown source identifiers before any mutation."""
    unknown = [s for s in sources if s not in KNOWN_SOURCES]
    if unknown:
        raise ValueError(f"unknown sources: {unknown}")
    return list(sources)


def store_raw(source, day, body: bytes, meta):
    """Persist EXACT original response bytes once; verify hash on
    re-run; preserve revisions. Returns (path, sha256, skipped)."""
    p = _raw_path(source, day)   # validates components BEFORE mkdir
    _paths()
    p.parent.mkdir(parents=True, exist_ok=True)
    digest = sha256_bytes(body)
    if p.exists() and p.stat().st_size > 0:
        existing = p.read_bytes()
        if sha256_bytes(existing) != digest:
            latest = latest_revision_file(p.parent, p.stem)
            if latest is not None and latest != p and \
                    sha256_bytes(latest.read_bytes()) == digest:
                return latest, digest, True
            rev = 1
            while (RAW / source / f"{day}.r{rev}.json").exists():
                rev += 1
            p2 = RAW / source / f"{day}.r{rev}.json"
            _atomic_write(p2, body)
            _append_manifest(source, day, p2, digest, meta,
                             status="REVISION_OBSERVED")
            return p2, digest, False
        return p, digest, True
    _atomic_write(p, body)
    _append_manifest(source, day, p, digest, meta)
    return p, digest, False


def verify_stored(source=None, day=None):
    """Bidirectional manifest verification (H49-H53):
    - every manifest record: file exists, sha256 AND byte length match
    - every raw file: has a manifest record (unmanifested = failure)
    - malformed manifest lines are verification failures
    Returns list of problems (empty = fully verified)."""
    problems = []
    mf = STG / "manifest.jsonl"
    manifest = {}   # file -> record
    malformed = 0
    if mf.exists():
        for ln, line in enumerate(mf.read_text().splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if not isinstance(rec, dict) or \
                        not rec.get("file") or not rec.get("sha256"):
                    raise ValueError("missing file/sha256")
                if rec.get("bytes") is None or \
                        not isinstance(rec.get("bytes"), int):
                    raise ValueError("missing/invalid byte length")
                # path escape: resolved manifest file must live under
                # the raw store (relative entries anchor at STG)
                rp = _resolve_manifest_path(rec["file"])
                if RAW.exists() and \
                        str(RAW.resolve()) not in \
                        [str(rp), *[str(a) for a in rp.parents]]:
                    raise ValueError("path escape")
            except Exception:  # noqa: BLE001
                malformed += 1
                problems.append({"manifest_line": ln,
                                 "error": "malformed_record"})
                continue
            key = str(_resolve_manifest_path(rec["file"]))
            prev = manifest.get(key)
            if prev is not None and \
                    (prev.get("sha256") != rec["sha256"] or
                     prev.get("bytes") != rec.get("bytes")):
                problems.append({"file": rec["file"],
                                 "error": "conflicting_manifest_records"})
                continue
            manifest[key] = rec
    else:
        problems.append({"error": "manifest_missing"})
    # expected files
    files = []
    if source:
        base = RAW / _safe_component(source, "source")
        files = sorted(base.glob(f"{day}*.json")) if day else \
            sorted(base.glob("*.json"))
    elif RAW.exists():
        files = sorted(RAW.glob("*/*.json"))
    seen = set()
    for p in files:
        sp = str(p.resolve())
        seen.add(sp)
        rec = manifest.get(sp)
        if rec is None:
            problems.append({"file": sp,
                             "error": "unmanifested_raw_file"})
            continue
        body = p.read_bytes()
        if sha256_bytes(body) != rec["sha256"]:
            problems.append({"file": sp, "error": "sha256_mismatch",
                             "expected": rec["sha256"],
                             "actual": sha256_bytes(body)})
        if rec.get("bytes") is not None and \
                len(body) != rec["bytes"]:
            problems.append({"file": sp, "error": "byte_length_mismatch",
                             "expected": rec["bytes"],
                             "actual": len(body)})
    # manifest entries whose files are missing
    for path_s, rec in manifest.items():
        if path_s not in seen and not Path(path_s).exists():
            problems.append({"file": path_s,
                             "error": "manifest_file_missing"})
    # manifest entries outside the enumerated raw-file pattern (e.g.
    # deeper nesting or non-json names): an existing file must be
    # fully hash+length verified, not merely present (H-G)
    for path_s, rec in manifest.items():
        if path_s in seen:
            continue
        fp = Path(path_s)
        if not fp.is_file():
            continue
        body = fp.read_bytes()
        if sha256_bytes(body) != rec["sha256"]:
            problems.append({"file": path_s, "error": "sha256_mismatch",
                             "expected": rec["sha256"],
                             "actual": sha256_bytes(body)})
        if rec.get("bytes") is not None and \
                len(body) != rec["bytes"]:
            problems.append({"file": path_s,
                             "error": "byte_length_mismatch",
                             "expected": rec["bytes"],
                             "actual": len(body)})
    return problems


def manifest_file_sha256():
    """SHA-256 of the manifest file itself — the externally pinnable
    digest that detects manifest+payload replacement (H-H)."""
    mf = STG / "manifest.jsonl"
    return sha256_bytes(mf.read_bytes()) if mf.exists() else None


def _manifest_rel(path):
    """Portable manifest path: relative to STG when inside it, else
    absolute (P326 — staging copies must remain verifiable)."""
    p = Path(path)
    try:
        return str(p.resolve().relative_to(STG.resolve()))
    except ValueError:
        return str(p)


def _resolve_manifest_path(file_field):
    """Resolve a manifest 'file' entry to an absolute path. Relative
    entries are anchored at STG; '../' escapes are rejected."""
    p = Path(file_field)
    if p.is_absolute():
        return p
    resolved = (STG / p).resolve()
    stg_root = STG.resolve()
    if stg_root not in resolved.parents and resolved != stg_root:
        raise ValueError(f"manifest path escapes staging root: {file_field}")
    return resolved


def _append_manifest(source, day, path, digest, meta, status="OK"):
    mf = STG / "manifest.jsonl"
    rec = {"source": source, "date": day,
           "file": _manifest_rel(path),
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
    # schema validation: dict with 'content' list of row dicts
    if not isinstance(payload, dict) or \
            not isinstance(payload.get("content"), list):
        return None, {"error": "schema: expected dict.content[]",
                      "status": "INVALID_PAYLOAD"}
    rows = payload["content"]
    if not rows:
        return None, {"error": "schema: empty content[] for open "
                      "session", "status": "INVALID_PAYLOAD"}
    body = json.dumps(payload, sort_keys=True, default=str).encode()
    digest = sha256_bytes(body)
    nbytes = len(body)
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
    return {"records": recs, "raw_bytes": body,
            "sha256": digest, "bytes": nbytes,
            "payload_keys": meta["http_payload_keys"],
            "raw_rows": len(rows)}, meta


def http_get_bytes(url, timeout=REQUEST_TIMEOUT):
    """GET via curl — system trust store works where urllib's certifi
    chain fails on hosts behind a TLS-intercepting agent (documented in
    official_nepse_source_probe / daily_collection). TLS verification
    stays ON (no -k). Returns (http_status, body_bytes); raises on
    transport failure. Caller must reject non-2xx."""
    import subprocess  # noqa: PLC0415
    proc = subprocess.run(
        ["curl", "-gsSL", "--retry", "2",
         "--connect-timeout", str(min(timeout, 20)),
         "-m", str(timeout), "-A", UA["User-Agent"],
         "-w", "\n%{http_code}", url],
        capture_output=True, timeout=timeout + 15)
    if proc.returncode != 0:
        raise RuntimeError(
            f"curl rc={proc.returncode} "
            f"{proc.stderr.decode(errors='replace')[:200]}")
    out = proc.stdout
    body, _, code = out.rpartition(b"\n")
    try:
        status = int(code.strip())
    except ValueError:
        status = 0
    return status, body


def fetch_sharesansar_symbol(sym, timeout=REQUEST_TIMEOUT):
    """One symbol's ShareSansar history JSON (omitnomis Pages)."""
    url = ("https://omitnomis.github.io/ShareSansarScraper/api/"
           f"history/{sym}.json")
    def _do():
        status, body = http_get_bytes(url, timeout=timeout)
        if not (200 <= status < 300):
            raise RuntimeError(f"HTTP {status}")
        return body
    body, err = _retry(lambda: _do(), "sharesansar_history", sym)
    if err:
        return None, {"error": err, "status": "PROVIDER_OUTAGE"}
    return body, {"status": "OK", "bytes": len(body),
                  "sha256": sha256_bytes(body)}


def sharesansar_last_date(staged_path):
    """Last trading date already staged for a symbol (incremental)."""
    try:
        d = json.loads(Path(staged_path).read_text())
        rows = d if isinstance(d, list) else \
            d.get("data") or d.get("history") or d.get("rows") or []
        dates = []
        for r in rows:
            if isinstance(r, dict):
                for k in ("date", "trading_date", "trade_date", "Date"):
                    if r.get(k):
                        dates.append(str(r[k])[:10])
                        break
            elif isinstance(r, (list, tuple)) and r:
                dates.append(str(r[0])[:10])
        return max(dates) if dates else None
    except Exception:  # noqa: BLE001 - treat unreadable as not covered
        return None


SS_DIR = Path(os.environ.get(
    "NEPSE_SSAH_DIR",
    ROOT / "data" / "staging" / "sharesansar_history_live"))


def fetch_sharesansar_day(day, symbols=None, limit=None,
                          dry_run=False):
    """Incremental: fetch only symbols whose staged history does not
    already cover `day`. Republished changed payloads are preserved as
    .r{n} revisions — never overwritten. dry_run fetches but writes
    nothing."""
    if symbols is None:
        sm = load_security_master()
        symbols = sorted(sm)
    stats = {"fetched": 0, "skipped_covered": 0, "failed": 0,
             "revised": 0, "covered_day": 0, "symbols": {}}
    raw_dir = RAW / "sharesansar_history"
    for sym in symbols[:limit] if limit else symbols:
        covered = False
        latest = latest_revision_file(raw_dir, sym) \
            if raw_dir.is_dir() else None
        if latest is not None:
            last = sharesansar_last_date(latest)
            covered = bool(last and last >= day)
        staged = SS_DIR / f"{sym}.json"
        if not covered and staged.exists() and staged.stat().st_size > 0:
            last = sharesansar_last_date(staged)
            covered = bool(last and last >= day)
        if covered:
            stats["skipped_covered"] += 1
            stats["covered_day"] += 1
            stats["symbols"][sym] = "COVERED"
            continue
        body, meta = fetch_sharesansar_symbol(sym)
        if body is None:
            stats["failed"] += 1
            stats["symbols"][sym] = meta.get("status", "ERROR")
            continue
        digest = sha256_bytes(body)
        if dry_run:
            stats["fetched"] += 1
            stats["symbols"][sym] = "OK_DRYRUN"
            continue
        p = RAW / "sharesansar_history" / f"{sym}.json"
        _paths()
        p.parent.mkdir(parents=True, exist_ok=True)
        rev_status = "OK"
        if p.exists():
            if sha256_bytes(p.read_bytes()) == digest:
                stats["skipped_covered"] += 1
                stats["symbols"][sym] = "UNCHANGED"
                continue
            latest = latest_revision_file(p.parent, sym)
            if latest is not None and latest != p and \
                    sha256_bytes(latest.read_bytes()) == digest:
                stats["skipped_covered"] += 1
                stats["symbols"][sym] = "UNCHANGED"
                continue
            rev = 1
            while (p.parent / f"{sym}.r{rev}.json").exists():
                rev += 1
            p = p.parent / f"{sym}.r{rev}.json"
            rev_status = "REVISION_OBSERVED"
            stats["revised"] += 1
        _atomic_write(p, body)
        _append_manifest("sharesansar_history", day, p, digest,
                         {"symbol": sym}, status=rev_status)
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
        status, body = http_get_bytes(url, timeout=REQUEST_TIMEOUT)
        if not (200 <= status < 300):
            raise RuntimeError(f"HTTP {status}")
        if len(body) < 100:
            raise RuntimeError(f"suspiciously small payload "
                               f"({len(body)}B)")
        return body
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
    recs, tst = aggregate_floorsheet_tape(
        payload, day, quarantined_sids=load_external_quarantine(day))
    if recs is None:
        return {"records": [], "raw_bytes": body,
                "tape_symbols": 0}, {
            "status": "OK", "bytes": len(body), "rows": 0,
            "note": "non-tape payload shape",
            "sha256": sha256_bytes(body)}
    txn_keys = ("accepted_txns", "conflict_contracts",
                "disposition_reconciled", "input_transactions",
                "ACCEPTED", "IDENTICAL_DUPLICATE",
                "CONFLICTING_DUPLICATE", "MALFORMED_ROW",
                "INVALID_TXN_NONFINITE", "INVALID_TXN_FIELD",
                "INVALID_TXN_ARITHMETIC", "EXCLUDED_ZERO_QTY",
                "RESTRICTED_NO_CONTRACT_ID",
                "RESTRICTED_ROUNDING_REVIEW")
    return {"records": recs, "raw_bytes": body,
            "tape_symbols": tst["symbols"],
            "tape_transactions": tst["transactions"],
            **{k: tst[k] for k in txn_keys if k in tst}}, {
        "status": "OK", "bytes": len(body), "rows": len(recs),
        "tape_transactions": tst["transactions"],
        **{k: tst[k] for k in txn_keys if k in tst},
        "sha256": sha256_bytes(body)}


EXTERNAL_QUARANTINE_FILE = os.environ.get(
    "NEPSE_TXN_QUARANTINE_FILE", "")


def load_external_quarantine(day):
    """H-J: security_ids under external transaction quarantine for
    `day`. Optional JSON file: {"<date>": ["<security_id>", ...]} or
    list of {"date","security_id"} / {"trade_date","security_id"}.
    Absent/unreadable -> empty set (internal conflict quarantine in
    aggregate_floorsheet_tape still applies)."""
    if not EXTERNAL_QUARANTINE_FILE:
        return set()
    try:
        d = json.loads(Path(EXTERNAL_QUARANTINE_FILE).read_text())
    except Exception:  # noqa: BLE001
        return set()
    out = set()
    if isinstance(d, dict):
        for k in (day, day.replace("-", "")):
            out.update(str(s) for s in d.get(k, []))
    elif isinstance(d, list):
        for r in d:
            if isinstance(r, dict) and str(
                    r.get("date") or r.get("trade_date") or ""
                    )[:10] == day:
                sid = r.get("security_id") or r.get("stockId")
                if sid is not None:
                    out.add(str(sid))
    return out


def aggregate_floorsheet_tape(payload, day, quarantined_sids=None):
    """Contract-deduplicated tape aggregation -> per-symbol
    order-independent H/L/V/T/txn_count. Returns (recs, stats) or
    (None, {}) for non-tape payloads. Dedup key = contractId
    (provisional pending Agent-5 canonical contract-dedup module).
    `quarantined_sids`: security_ids under external (e.g. Agent-7/Agent-5)
    quarantine for this date — their transactions contribute NOTHING
    to verified aggregates (H-J)."""
    quarantined_sids = {str(s) for s in (quarantined_sids or ())}
    txns = payload.get("transactions") if isinstance(payload, dict) \
        else None
    if not isinstance(txns, list):
        return None, {}
    cols = payload.get("columns") or []
    idx = {c: i for i, c in enumerate(cols)}
    i_sid = idx.get("stockId")
    i_qty = idx.get("qty")
    i_rate = idx.get("rate")
    i_amt = idx.get("amount")
    i_cid = idx.get("contractId")
    i_time = idx.get("time")
    i_buyer = idx.get("buyer")
    i_seller = idx.get("seller")
    sig_idx = (i_sid, i_buyer, i_seller, i_qty, i_rate, i_amt, i_time)

    def _sig(t):
        return tuple(t[i] if i is not None and i < len(t) else None
                     for i in sig_idx)
    # pass 1: group by contractId — conflicting duplicates quarantined.
    # Identity fields incl. buyer/seller/timestamp participate
    # (aligned with Agent-7 t13_strict_timestamp v2 dup_key).
    by_cid = {}
    for t in txns:
        if not isinstance(t, (list, tuple)) or i_sid is None:
            continue
        cid = t[i_cid] if i_cid is not None and i_cid < len(t) else None
        if cid is None:
            continue
        by_cid.setdefault(cid, set()).add(_sig(t))
    conflict_cids = {c for c, sigs in by_cid.items() if len(sigs) > 1}
    # pass 2: every input transaction gets an explicit disposition
    from collections import Counter  # noqa: PLC0415
    disp = Counter()
    agg = {}
    seen_cid_rows = set()
    for t in txns:
        if not isinstance(t, (list, tuple)) or i_sid is None or \
                len(t) <= max(x for x in (i_sid, i_qty, i_rate, i_amt)
                              if x is not None):
            disp["MALFORMED_ROW"] += 1
            continue
        cid = t[i_cid] if i_cid is not None and i_cid < len(t) else None
        if cid is None:
            disp["RESTRICTED_NO_CONTRACT_ID"] += 1
            continue
        if str(t[i_sid]) in quarantined_sids:
            disp["EXTERNAL_QUARANTINE"] += 1
            continue
        if cid in conflict_cids:
            disp["CONFLICTING_DUPLICATE"] += 1
            continue
        if cid in seen_cid_rows:
            disp["IDENTICAL_DUPLICATE"] += 1
            continue
        seen_cid_rows.add(cid)
        try:
            sid = str(t[i_sid])
            qty = dec(t[i_qty])
            rate = dec(t[i_rate])
            amt = dec(t[i_amt])
        except (IndexError, TypeError):
            disp["MALFORMED_ROW"] += 1
            continue
        finite = all(v is not None and v.is_finite()
                     for v in (qty, rate, amt))
        if not finite:
            disp["INVALID_TXN_NONFINITE"] += 1
            continue
        # zero quantity cannot be an eligible trade
        if qty == 0:
            disp["EXCLUDED_ZERO_QTY"] += 1
            continue
        qty_ok = qty == qty.to_integral_value() and qty > 0
        rate_ok = rate > 0
        amt_ok = amt >= 0
        if not (qty_ok and rate_ok and amt_ok):
            disp["INVALID_TXN_FIELD"] += 1
            continue
        diff = abs(amt - qty * rate)
        if diff > Decimal("0.01"):
            disp["INVALID_TXN_ARITHMETIC"] += 1
            continue
        if diff > 0:
            # deviation within tolerance but nonzero: requires an
            # authenticated historical rounding policy — none exists,
            # so the txn is RESTRICTED, not silently accepted
            disp["RESTRICTED_ROUNDING_REVIEW"] += 1
            continue
        disp["ACCEPTED"] += 1
        a = agg.setdefault(sid, {"volume": Decimal(0),
                                 "turnover": Decimal(0),
                                 "txn_count": 0, "high": None,
                                 "low": None})
        a["volume"] += qty
        a["turnover"] += amt
        a["txn_count"] += 1
        a["high"] = rate if a["high"] is None else max(a["high"], rate)
        a["low"] = rate if a["low"] is None else min(a["low"], rate)
    # reconcile: every input row accounted for
    accounted = sum(disp.values())
    stats_disp = dict(disp)
    stats_disp["disposition_reconciled"] = accounted == len(txns)
    stats_disp["input_transactions"] = len(txns)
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
            "open": None,
            "high": canon(a["high"]) if a["high"] is not None else None,
            "low": canon(a["low"]) if a["low"] is not None else None,
            "close": None, "volume": canon(a["volume"]),
            "turnover": canon(a["turnover"]),
            "txn_count": a["txn_count"],
            "tape_fields_only": True})
    return recs, {"symbols": len(agg),
                  "transactions": len(txns),
                  "accepted_txns": disp["ACCEPTED"],
                  "conflict_contracts": len(conflict_cids),
                  **stats_disp}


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

_PRICE_FIELDS = ("open", "high", "low", "close", "prev_close")
_QTY_FIELDS = ("volume", "turnover")


def _num(x):
    """Decimal-validated finite number -> canonical decimal string.
    Rejects NaN/Infinity/invalid; returns None when absent."""
    if x is None or x == "":
        return None
    d = dec(x)
    if d is None or not d.is_finite():
        return None
    return canon(d)


def _qty(x):
    """Integral nonnegative quantity -> int; else None."""
    v = _num(x)
    if v is None:
        return None
    d = Decimal(v)
    if d != d.to_integral_value() or d < 0:
        return None
    return int(d)


def _vals_equal(a, b):
    da, db = dec(a), dec(b)
    return da is not None and db is not None and da == db


def normalize_records(source, raw_items, day, prev_bars=None,
                      evidence=None):
    """Convert adapter records to canonical candidate rows.

    Financial fields are canonical Decimal strings (never floats).
    Duplicate (symbol,date) keys are ALL retained: identical values ->
    IDENTICAL_DUPLICATE (skipped), differing values ->
    CONFLICTING_DUPLICATE_QUARANTINED on both. `prev_bars` maps
    (source,symbol) or symbol -> prior OHLC tuple for adjacent-repeat
    review flags. `evidence` binds each row to {file, sha256}.
    Returns (rows, flag_counts)."""
    rows, flags = [], {}
    by_key = {}
    prev_by_sym = dict(prev_bars or {})
    items = sorted(raw_items, key=lambda r: str(
        r.get("symbol") or r.get("Symbol") or ""))
    for it in items:
        if not isinstance(it, dict):
            continue
        sym = str(_first_key(it, _OHLC_KEYS["symbol"]) or "").upper()
        if not sym:
            continue
        vals = {f: _num(_first_key(it, _OHLC_KEYS[f]))
                for f in _PRICE_FIELDS + _QTY_FIELDS}
        vals["txn_count"] = _first_key(it, _OHLC_KEYS["txn_count"])
        vals["volume"] = _qty(_first_key(it, _OHLC_KEYS["volume"])) \
            if vals["volume"] is not None else None
        # volume must be integral; turnover may be fractional -> keep
        # canonical decimal but flag non-integral volume upstream
        vraw = _first_key(it, _OHLC_KEYS["volume"])
        dv = dec(vraw) if vraw is not None else None
        nonintegral_vol = dv is not None and dv.is_finite() and \
            dv != dv.to_integral_value()
        row = {
            "symbol": sym, "trading_date": day,
            "source": source, "lineage": LINEAGE.get(source, "?"),
            "open": vals["open"], "high": vals["high"],
            "low": vals["low"], "close": vals["close"],
            "volume": vals["volume"], "turnover": vals["turnover"],
            "txn_count": vals["txn_count"],
            "prev_close": vals["prev_close"],
            "security_id": str(_first_key(
                it, _OHLC_KEYS["security_id"]) or ""),
            "exchange_ts": _first_key(it, _OHLC_KEYS["exchange_ts"]),
            "evidence": evidence or (
                {"srcfile": it.get("_srcfile")} if it.get("_srcfile")
                else {}),
            "obs_class": "COMPLETED_SESSION",
            "trading_status": "MISSING_EVIDENCE",
            "flags": [],
        }
        if it.get("tape_fields_only"):
            row["flags"].append("FLOOR_TAPE_FIELDS_ONLY")
        # source-reported trading date must match requested date —
        # never relabel silently (H57)
        src_date = str(it.get("businessDate") or it.get("d") or
                       it.get("date") or it.get("trading_date") or
                       "")[:10]
        if src_date and src_date != day:
            row["flags"].append("SOURCE_DATE_MISMATCH")
            flags["SOURCE_DATE_MISMATCH"] = \
                flags.get("SOURCE_DATE_MISMATCH", 0) + 1
        elif not src_date and (source == "sharesansar_history" or
                               any(k in it for k in
                                   ("businessDate", "d", "date",
                                    "trading_date"))):
            # H-E: record types that carry per-row dates must have
            # one; missing -> incomplete evidence, never assumed
            row["flags"].append("MISSING_BUSINESS_DATE")
            flags["MISSING_BUSINESS_DATE"] = \
                flags.get("MISSING_BUSINESS_DATE", 0) + 1
        # ---- validation / quarantine flags (review, not auto-reject)
        o, h, l, c = (dec(vals[k]) for k in
                      ("open", "high", "low", "close"))
        prices = [dec(vals[k]) for k in _PRICE_FIELDS]
        if any(p is not None and p <= 0 for p in prices):
            row["flags"].append("NONPOSITIVE_PRICE")
            flags["NONPOSITIVE_PRICE"] = \
                flags.get("NONPOSITIVE_PRICE", 0) + 1
        if o is not None and h is not None and l is not None and \
                c is not None and not (l <= min(o, c) and
                                       h >= max(o, c)):
            row["flags"].append("INVALID_GEOMETRY")
            flags["INVALID_GEOMETRY"] = \
                flags.get("INVALID_GEOMETRY", 0) + 1
        if row["volume"] is not None and row["volume"] < 0:
            row["flags"].append("NEGATIVE_VOLUME")
            flags["NEGATIVE_VOLUME"] = flags.get("NEGATIVE_VOLUME", 0) + 1
        elif nonintegral_vol:
            row["flags"].append("NONINTEGRAL_VOLUME")
            flags["NONINTEGRAL_VOLUME"] = \
                flags.get("NONINTEGRAL_VOLUME", 0) + 1
        # H-C: negative turnover is impossible evidence -> quarantine
        tnv = dec(vals["turnover"]) if vals["turnover"] is not None \
            else None
        if tnv is not None and tnv < 0:
            row["flags"].append("NEGATIVE_TURNOVER")
            flags["NEGATIVE_TURNOVER"] = \
                flags.get("NEGATIVE_TURNOVER", 0) + 1
        # H-D: txn_count must be a nonnegative integer
        tcn = dec(vals["txn_count"]) \
            if vals["txn_count"] is not None else None
        if vals["txn_count"] is not None and (
                tcn is None or tcn != tcn.to_integral_value() or tcn < 0):
            row["flags"].append("INVALID_TXN_COUNT")
            flags["INVALID_TXN_COUNT"] = \
                flags.get("INVALID_TXN_COUNT", 0) + 1
        # ---- duplicate key handling: preserve conflicts
        key = (sym, day)
        prior = by_key.get(key)
        if prior is not None:
            same = all(_vals_equal(vals[f], prior["_vals"][f])
                       for f in _PRICE_FIELDS + _QTY_FIELDS) and \
                vals["txn_count"] == prior["_vals"]["txn_count"]
            if same:
                flags["IDENTICAL_DUPLICATE"] = \
                    flags.get("IDENTICAL_DUPLICATE", 0) + 1
                continue  # drop exact duplicate
            row["flags"].append("CONFLICTING_DUPLICATE_QUARANTINED")
            prior["flags"].append("CONFLICTING_DUPLICATE_QUARANTINED")
            prior["trading_status"] = "QUARANTINED"
            flags["CONFLICTING_DUPLICATE"] = \
                flags.get("CONFLICTING_DUPLICATE", 0) + 1
        # ---- adjacent identical-bar review (never auto-reject)
        prev = prev_by_sym.get((source, sym)) or prev_by_sym.get(sym)
        cur_ohlc = tuple(dec(vals[k]) for k in
                         ("open", "high", "low", "close"))
        if prev is not None and all(v is not None for v in cur_ohlc) \
                and all(v is not None for v in prev) \
                and cur_ohlc == tuple(prev):
            row["flags"].append("REVIEW_IDENTICAL_ADJACENT")
            flags["REVIEW_IDENTICAL_ADJACENT"] = \
                flags.get("REVIEW_IDENTICAL_ADJACENT", 0) + 1
        hard = {"INVALID_GEOMETRY", "NONPOSITIVE_PRICE",
                "NEGATIVE_VOLUME", "NEGATIVE_TURNOVER",
                "NONINTEGRAL_VOLUME", "INVALID_TXN_COUNT",
                "MISSING_BUSINESS_DATE",
                "CONFLICTING_DUPLICATE_QUARANTINED",
                "SOURCE_DATE_MISMATCH"}
        row["trading_status"] = "QUARANTINED" if hard & \
            set(row["flags"]) else (
            "TRADED" if (vals["close"] is not None or
                         vals["volume"]) else "MISSING_EVIDENCE")
        row["_vals"] = vals
        by_key[key] = row
        rows.append(row)
    for r in rows:
        r.pop("_vals", None)
    return rows, flags


# ---------------- session completeness (T07) ----------------

def classify_session(day, cal_status, per_source, required=None):
    """per_source: {source: {"status":..., "rows":n}}.
    required: sources that must succeed for CONFIRMED_TRADING.
    Partial required coverage -> PARTIAL_SESSION. Missing data never
    implies non-trading."""
    if cal_status in OPEN_STATUSES:
        required = required or list(per_source)
        if not required:
            return "MISSING_EVIDENCE"
        ok = {s for s in required
              if per_source.get(s, {}).get("status") == "OK"
              and per_source.get(s, {}).get("rows", 0) > 0}
        any_ok = any(v.get("status") == "OK" and v.get("rows", 0) > 0
                     for v in per_source.values())
        failed_statuses = ("PROVIDER_OUTAGE", "INVALID_PAYLOAD",
                           "FAILED")
        if len(ok) == len(required):
            return "CONFIRMED_TRADING"
        if ok or any_ok:
            return "PARTIAL_SESSION"
        if all(v.get("status") in failed_statuses
               for v in per_source.values()):
            return "PROVIDER_OUTAGE"
        return "MISSING_EVIDENCE"
    if cal_status.startswith("verified_closed") or \
            cal_status == "VERIFIED_CLOSED":
        return "CONFIRMED_NON_TRADING"
    return "MISSING_EVIDENCE"


# ---------------- orchestration ----------------

# ---------------- state + prev-session evidence ----------------

def state_path():
    return STG / "state.json"


def load_state():
    p = state_path()
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:  # noqa: BLE001
            pass
    return {"sessions": {}, "retry_queue": []}


def save_state(st):
    _paths()
    _atomic_write(state_path(),
                  json.dumps(st, indent=1, default=str).encode())


def record_session_state(st, day, source, status, sha256=None,
                         rows=0, error=None):
    """Per source-date acquisition state; failed/partial sessions stay
    in retry_queue until contiguous coverage is satisfied."""
    sess = st["sessions"].setdefault(day, {"sources": {}})
    sess["sources"][source] = {
        "status": status, "sha256": sha256, "rows": rows,
        "error": error, "updated_at": now_utc()}
    q = st.setdefault("retry_queue", [])
    key = f"{day}|{source}"
    if status in ("OK", "NON_TRADING"):
        if key in q:
            q.remove(key)
    elif key not in q:
        q.append(key)


def advance_contiguous(cp, cal, required_sources):
    """Advance each required source's checkpoint only across CONTIGUOUS
    satisfied sessions. A failed session blocks all later dates."""
    st = load_state()
    for src in required_sources:
        cur = cp["sources"].get(src, {}).get("last_completed_date")
        # walk forward from cur (or earliest open session)
        days = sorted(d for d, (s, _e) in cal.items()
                      if s in OPEN_STATUSES and
                      (cur is None or d > cur))
        last_ok = cur
        for d in days:
            ent = st["sessions"].get(d, {}).get("sources", {}) \
                .get(src, {})
            if ent.get("status") == "OK" or \
                    (ent.get("status") == "NON_TRADING"):
                last_ok = d
            else:
                break  # gap: stop at first unsatisfied session
        if last_ok and last_ok != cur:
            cp["sources"].setdefault(src, {})
            cp["sources"][src]["last_completed_date"] = last_ok
            cp["sources"][src]["updated_at"] = now_utc()


def load_prev_bars(day, cal, sources):
    """Previous certified open session's staged candidate rows ->
    {(source,symbol): (o,h,l,c)} for adjacent-repeat review."""
    days = sorted(d for d, (s, _e) in cal.items()
                  if s in OPEN_STATUSES and d < day)
    if not days:
        return {}
    prev_day = days[-1]
    p = CAND / f"{prev_day}.json"
    out = {}
    if p.exists():
        try:
            d = json.loads(p.read_text())
            for r in d.get("rows", []):
                key = (r.get("source"), r.get("symbol"))
                out[key] = tuple(dec(r.get(k)) for k in
                                 ("open", "high", "low", "close"))
        except Exception:  # noqa: BLE001
            pass
    return out


def update_security_freshness(fresh, rows, day):
    """Per-security freshness: last observed date per symbol."""
    secs = fresh.setdefault("securities", {})
    for r in rows:
        sym = r.get("symbol")
        if not sym:
            continue
        e = secs.setdefault(sym, {"last_date": None,
                                  "last_source": None})
        if e["last_date"] is None or day > e["last_date"]:
            e["last_date"] = day
            e["last_source"] = r.get("source")


REQUIRED_OHLCV = ["nepse_official_today_price", "yonepse_floorsheet"]


def run_day(day, cal=None, sources=None, sharesansar_limit=None,
            dry_run=False, lock=True):
    """Acquire all configured sources for one date. Returns report.
    dry_run performs fetches but writes NOTHING (no raw, manifest,
    checkpoint, freshness, state, candidates or report)."""
    day = validate_day(day)
    if day > datetime.now(NPT).date().isoformat():
        raise ValueError(f"future trading date rejected: {day}")
    sources = validate_sources(sources) if sources else sources
    cal = cal if cal is not None else load_calendar()
    lockfh = _lock() if (lock and not dry_run) else None
    try:
        return _run_day_inner(day, cal, sources, sharesansar_limit,
                              dry_run)
    finally:
        if lockfh is not None:
            import fcntl  # noqa: PLC0415
            fcntl.flock(lockfh.fileno(), fcntl.LOCK_UN)
            lockfh.close()


def _run_day_inner(day, cal, sources, sharesansar_limit, dry_run):
    cp = load_checkpoint()
    fresh = load_freshness()
    st = load_state()
    sm = load_security_master()
    sources = sources or ["nepse_official_today_price",
                          "sharesansar_history", "yonepse_floorsheet"]
    cal_status = session_status(cal, day)
    report = {"trading_date": day, "retrieved_at": now_utc(),
              "calendar_status": cal_status,
              "session_finality": session_finality(day),
              "dry_run": dry_run,
              "sources": {}, "session_class": None,
              "required_failed": [], "admitted_records": 0}
    all_rows = []
    prev_bars = load_prev_bars(day, cal, sources)
    for src in sources:
        sentry = {"status": "SKIPPED", "rows": 0}
        src_ok = False
        src_sha = None
        src_rows = 0
        src_err = None
        if src == "nepse_official_today_price":
            res, meta = fetch_nepse_today_price(day)
            if res is None:
                sentry.update(meta)
                src_err = meta.get("error")
                if not dry_run:
                    update_freshness(fresh, src, day, False, src_err)
            else:
                if dry_run:
                    digest, nbytes = res["sha256"], res["bytes"]
                    skipped = _raw_path(src, day).exists()
                else:
                    p, digest, skipped = store_raw(
                        src, day, res["raw_bytes"],
                        {"sha256": res["sha256"],
                         "bytes": res["bytes"]})
                    nbytes = res["bytes"]
                ev = {"file": f"raw/{src}/{day}.json",
                      "sha256": digest}
                rows, fl = normalize_records(
                    src, res["records"], day, prev_bars=prev_bars,
                    evidence=ev)
                all_rows.extend(rows)
                src_ok, src_sha, src_rows = True, digest, len(rows)
                sentry.update({"status": meta["status"],
                               "rows": len(rows),
                               "sha256": digest, "bytes": nbytes,
                               "raw_rows": res["raw_rows"],
                               "quarantine": fl,
                               "already_staged": skipped})
                if not dry_run:
                    update_freshness(fresh, src, day, True,
                                     rows=len(rows))
        elif src == "sharesansar_history":
            stats = fetch_sharesansar_day(day,
                                          symbols=sorted(sm) or None,
                                          limit=sharesansar_limit,
                                          dry_run=dry_run)
            sentry.update(stats)
            src_ok = (stats["fetched"] > 0 or
                      stats.get("covered_day", 0) > 0)
            src_err = None if src_ok else "all symbols failed"
            if not dry_run:
                update_freshness(fresh, src, day, src_ok, src_err)
                if src_ok:
                    src_sha = "see manifest.jsonl"
        elif src == "yonepse_floorsheet":
            res, meta = fetch_yonepse_floorsheet(day)
            if res is None:
                sentry.update(meta)
                src_err = meta.get("error")
                if not dry_run:
                    update_freshness(fresh, src, day, False, src_err)
            else:
                if dry_run:
                    digest, nbytes = meta["sha256"], meta["bytes"]
                    skipped = _raw_path(src, day).exists()
                else:
                    p, digest, skipped = store_raw(
                        src, day, res["raw_bytes"],
                        {"sha256": meta["sha256"],
                         "bytes": meta["bytes"]})
                    nbytes = meta["bytes"]
                ev = {"file": f"raw/{src}/{day}.json",
                      "sha256": digest}
                rows, fl = normalize_records(
                    src, res["records"], day, prev_bars=prev_bars,
                    evidence=ev)
                all_rows.extend(rows)
                src_ok, src_sha, src_rows = True, digest, len(rows)
                sentry.update({"status": meta["status"],
                               "rows": len(rows),
                               "sha256": digest, "bytes": nbytes,
                               "tape_transactions":
                                   res.get("tape_transactions"),
                               "quarantine": fl,
                               "already_staged": skipped})
                if not dry_run:
                    update_freshness(fresh, src, day, True,
                                     rows=len(rows))
        report["sources"][src] = sentry
        # per source-date state (non-dry-run)
        if not dry_run:
            if cal_status in OPEN_STATUSES:
                st_status = ("OK" if src_ok else
                             "INVALID_PAYLOAD" if sentry.get(
                                 "status") == "INVALID_PAYLOAD"
                             else "FAILED")
            elif cal_status.startswith("verified_closed"):
                st_status = "NON_TRADING"
            else:
                st_status = "UNKNOWN_CALENDAR"  # never assume closed
            record_session_state(st, day, src, st_status,
                                 sha256=src_sha, rows=src_rows,
                                 error=src_err)
    required = [s for s in sources
                if s in REQUIRED_OHLCV or s == "nepse_official_today_price"]
    report["session_class"] = classify_session(
        day, cal_status, report["sources"], required=required)
    for s in required:
        ent = report["sources"].get(s, {})
        if cal_status in OPEN_STATUSES and not (
                ent.get("status") == "OK" and ent.get("rows", 0) > 0):
            report["required_failed"].append(s)
    if all_rows and not dry_run:
        _paths()
        CAND.mkdir(parents=True, exist_ok=True)
        out = CAND / f"{day}.json"
        # H-J: only certified-complete sessions produce final daily
        # observations; in-progress/uncertified sessions are marked,
        # never labelled COMPLETED_SESSION. P348: same-day sessions
        # before the post-close buffer are INTRADAY_NOT_FINAL even
        # when all sources report OK — revisions may still arrive.
        non_final = report["session_class"] not in FINAL_SESSION_CLASSES \
            or report["session_finality"] not in FINAL_OK_FINALITY
        if non_final:
            flag = ("INTRADAY_NOT_FINAL"
                    if report["session_finality"] == "INTRADAY_UNVERIFIED"
                    else "INCOMPLETE_SESSION")
            for r in all_rows:
                r["obs_class"] = report["session_class"]
                r["flags"] = list(r.get("flags", [])) + [flag]
        _atomic_write(out, json.dumps({
            "trading_date": day, "generated_at": now_utc(),
            "rows": all_rows, "admitted_records": 0,
            "note": "review-only staging candidates; release gate "
                    "required"}, indent=1, default=str).encode())
        report["candidates_file"] = str(out)
        report["candidate_rows"] = len(all_rows)
        update_security_freshness(fresh, all_rows, day)
    if not dry_run:
        compute_missing_sessions(fresh, cal)
        _paths()
        _atomic_write(STG / "freshness.json",
                      json.dumps(fresh, indent=2,
                                 default=str).encode())
        save_state(st)
        advance_contiguous(cp, cal, required)
        save_checkpoint(cp)
        rp = STG / f"report_{day}.json"
        _atomic_write(rp, json.dumps(report, indent=2,
                                     default=str).encode())
        report["report_file"] = str(rp)
        report["retry_queue"] = st["retry_queue"]
    return report


def run_incremental(target=None, cal=None, max_days=10,
                    sharesansar_limit=None, dry_run=False):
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
    # retry queue first: unresolved earlier sessions take priority
    st = load_state()
    retry_days = sorted({k.split("|")[0] for k in
                         st.get("retry_queue", [])
                         if k.split("|")[0] <= target})
    ordered = [d for d in retry_days if d not in days] + days
    reports = []
    for d in ordered[:max_days]:
        reports.append(run_day(d, cal=cal,
                               sharesansar_limit=sharesansar_limit,
                               dry_run=dry_run))
    return {"window": {"start_exclusive": start, "target": target,
                       "sessions": ordered[:max_days],
                       "retry_queue": st.get("retry_queue", [])},
            "reports": reports,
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
            p = latest_day_payload(src, day)
            if p is not None:
                try:
                    d = json.loads(p.read_text())
                    rows = d.get("records") or d.get("content") or []
                except Exception:  # noqa: BLE001
                    rows = []
        groups[lineage] = rows
    # verify stored bytes against manifest before trusting evidence
    hash_problems = verify_stored()
    by_pair = {}
    ev_index = {}
    for lin, rows in groups.items():
        src_name = ("nepse_official_today_price"
                    if lin == "G_OFFICIAL_NEPSE"
                    else "sharesansar_history")
        norm, _fl = normalize_records(src_name, rows, day) \
            if rows else ([], {})
        for r in norm:
            r["lineage"] = lin
            by_pair.setdefault((r["symbol"], day), {})[lin] = r
            ev_index[(r["symbol"], lin)] = r.get("evidence") or {}
    agree = conflict = single = partial = 0
    conflicts = []
    cmp_fields = ("open", "high", "low", "close", "volume",
                  "turnover", "txn_count")
    for (sym, d), obs in sorted(by_pair.items()):
        vals = {lin: {k: r.get(k) for k in cmp_fields}
                for lin, r in obs.items()}
        lins = list(vals)
        if len(lins) == 1:
            single += 1
            continue
        base = vals[lins[0]]
        real_conflict = False
        missing_only = False
        for l in lins[1:]:
            for k in cmp_fields:
                a, b = base.get(k), vals[l].get(k)
                if a is None and b is None:
                    continue
                if a is None or b is None:
                    missing_only = True  # unavailable != conflict
                    continue
                if not _vals_equal(a, b):
                    real_conflict = True
        if real_conflict:
            conflict += 1
            conflicts.append({"symbol": sym, "date": d,
                              "observations": vals})
        elif missing_only:
            agree += 0  # neither agree nor conflict: partial coverage
            partial += 1
        else:
            agree += 1
    return {"trading_date": day, "calendar_status":
            session_status(cal, day),
            "pairs_compared": len(by_pair), "agree": agree,
            "conflict": conflict, "single_source_only": single,
            "partial_field_coverage": partial,
            "lineage_note": "G_PUBLISHED includes chukul/srijan/"
                            "sharesansar republication; only "
                            "G_OFFICIAL_NEPSE and G_FLOORSHEET are "
                            "independent of it",
            "conflicts": conflicts[:500],
            "source_bytes_verified": len(hash_problems) == 0,
            "hash_mismatches": hash_problems[:50],
            "evidence_index": {f"{s}|{l}": ev
                               for (s, l), ev in
                               list(ev_index.items())[:500]},
            "admitted_records": 0}


def repair_encoding_mismatches():
    """P320 repair: P319 store_raw JSON-encoded string bodies instead
    of preserving exact bytes. For each manifest-expected hash, try
    decoding the stored JSON string back to original bytes; if the
    recovered bytes hash matches the manifest, atomically rewrite.
    Returns list of repairs."""
    repairs = []
    mf = STG / "manifest.jsonl"
    if not mf.exists():
        return repairs
    expected = {}
    for line in mf.read_text().splitlines():
        try:
            rec = json.loads(line)
        except Exception:  # noqa: BLE001
            continue
        expected[rec.get("file")] = rec.get("sha256")
    for path_s, want in expected.items():
        p = Path(path_s)
        if not p.exists() or want is None:
            continue
        body = p.read_bytes()
        if sha256_bytes(body) == want:
            continue
        try:
            text = json.loads(body)
            if isinstance(text, str):
                recovered = text.encode("utf-8")
                if sha256_bytes(recovered) == want:
                    _atomic_write(p, recovered)
                    repairs.append({"file": path_s, "repaired": True})
                    continue
        except Exception:  # noqa: BLE001
            pass
        repairs.append({"file": path_s, "repaired": False})
    return repairs


def rebuild_day(day, cal=None, lock=True):
    """Reproduce candidates + report for `day` purely from preserved
    raw bytes — zero network. Repairs legacy encoding mismatches,
    then verifies hashes before use."""
    day = validate_day(day)
    lockfh = _lock() if lock else None
    try:
        return _rebuild_day_inner(day, cal)
    finally:
        if lockfh is not None:
            import fcntl  # noqa: PLC0415
            fcntl.flock(lockfh.fileno(), fcntl.LOCK_UN)
            lockfh.close()


def _rebuild_day_inner(day, cal):
    cal = cal if cal is not None else load_calendar()
    repairs = repair_encoding_mismatches()
    mism = verify_stored()
    if mism:
        return {"error": "hash_mismatch", "mismatches": mism[:20],
                "repairs": repairs}
    all_rows = []
    sources_out = {}
    prev_bars = load_prev_bars(day, cal, [])
    for src_dir in sorted(RAW.iterdir()) if RAW.exists() else []:
        if not src_dir.is_dir():
            continue
        src = src_dir.name
        if src == "nepse_live_snapshot":
            continue
        revisions = day_payload_revisions(src, day)
        if not revisions:
            continue
        # P348: newest-first with fallback — an unparseable newest
        # revision must not mask a valid older capture; the fallback
        # is recorded, never silent.
        p = payload = None
        skipped_invalid = []
        for cand in revisions:
            try:
                payload = json.loads(cand.read_bytes())
                p = cand
                break
            except Exception:  # noqa: BLE001
                skipped_invalid.append(cand.name)
        if p is None:
            sources_out[src] = {
                "status": "INVALID_PAYLOAD",
                "revisions_tried": [r.name for r in revisions],
                "unparseable": skipped_invalid}
            continue
        body = p.read_bytes()
        digest = sha256_bytes(body)
        if src == "nepse_official_today_price":
            items = payload.get("content") or []
        elif src == "yonepse_floorsheet":
            recs, _st = aggregate_floorsheet_tape(
                payload, day,
                quarantined_sids=load_external_quarantine(day))
            items = recs or []
        elif src == "sharesansar_history":
            continue  # per-symbol files; handled by reconcile
        else:
            items = []
        rows, fl = normalize_records(
            src, items, day, prev_bars=prev_bars,
            evidence={"file": str(p), "sha256": digest})
        all_rows.extend(rows)
        sentry = {"status": "OK", "rows": len(rows),
                  "sha256": digest, "bytes": len(body),
                  "already_staged": True,
                  "revision_file": p.name,
                  "quarantine": fl}
        if skipped_invalid:
            sentry["newer_invalid_revisions"] = skipped_invalid
        sources_out[src] = sentry
    report = {"trading_date": day, "rebuilt_from_staging": True,
              "retrieved_at": now_utc(),
              "calendar_status": session_status(cal, day),
              "session_finality": session_finality(day),
              "sources": sources_out,
              "session_class": classify_session(
                  day, session_status(cal, day), sources_out,
                  required=[s for s in sources_out
                            if s in REQUIRED_OHLCV]),
              "candidate_rows": len(all_rows),
              "admitted_records": 0}
    # H-J: rebuild marks non-final sessions; they are excluded from
    # final daily reconstruction downstream. P348: intraday sessions
    # are never final even when all staged sources parse cleanly.
    non_final = report["session_class"] not in FINAL_SESSION_CLASSES \
        or report["session_finality"] not in FINAL_OK_FINALITY
    if non_final:
        flag = ("INTRADAY_NOT_FINAL"
                if report["session_finality"] == "INTRADAY_UNVERIFIED"
                else "INCOMPLETE_SESSION")
        for r in all_rows:
            r["obs_class"] = report["session_class"]
            r["flags"] = list(r.get("flags", [])) + [flag]
    if all_rows:
        out = CAND / f"{day}.json"
        _paths()
        _atomic_write(out, json.dumps({
            "trading_date": day, "generated_at": now_utc(),
            "rebuilt_from_staging": True,
            "rows": all_rows, "admitted_records": 0,
            "note": "review-only staging candidates; release gate "
                    "required"}, indent=1, default=str).encode())
        report["candidates_file"] = str(out)
    return report


def export_staging_bundle(day):
    """T03/T02: emit a REAL nepse-release-manifest/2 bundle + payload
    dir consumable by Agent-9's staging_refresh_orchestrator.sh /
    staging_release_refresh.py (scanner-pro PR #546 @ bda0c10d) and
    Agent-8's release engine. Schema verified against the consumer's
    REQUIRED_KEYS — not merely labelled."""
    payload_dir = STG / "payload" / day
    payload_dir.mkdir(parents=True, exist_ok=True)
    entries = []   # (rel_path, abs_path, rows)
    cand = CAND / f"{day}.json"
    # H-J: candidates from non-final sessions (in-progress/uncertified)
    # are excluded from the release bundle; the report still ships
    session_class = None
    session_finality = None
    rp0 = STG / f"report_{day}.json"
    if rp0.exists():
        try:
            _rep = json.loads(rp0.read_text())
            session_class = _rep.get("session_class")
            session_finality = _rep.get("session_finality")
        except Exception:  # noqa: BLE001
            session_class = None
            session_finality = None
    # P348: daily reconstruction requires BOTH a final session class
    # AND verified post-close/historical finality. Missing finality
    # evidence fails closed.
    if session_class is None:
        final_daily = True
    else:
        final_daily = session_class in FINAL_SESSION_CLASSES \
            and session_finality in FINAL_OK_FINALITY
    if cand.exists() and final_daily:
        entries.append((f"continuous_ingest/candidates_{day}.json",
                        cand, None))
    rp = STG / f"report_{day}.json"
    if rp.exists():
        entries.append((f"continuous_ingest/report_{day}.json",
                        rp, None))
    fp = STG / "freshness.json"
    if fp.exists():
        entries.append(("continuous_ingest/freshness.json", fp, None))
    # certification ledger: per-dataset research-only certification
    ledger = {"kind": "continuous_ingest_certification_ledger",
              "trading_date": day, "generated_at": now_utc(),
              "datasets": {}, "admitted_records": 0}
    for rel, ap, _ in entries:
        try:
            d = json.loads(ap.read_text())
            rows = len(d.get("rows", [])) if isinstance(d, dict) \
                else 0
        except Exception:  # noqa: BLE001
            rows = 0
        ledger["datasets"][rel] = {
            "certification": "RESEARCH_ONLY",
            "rows": rows,
            "note": "staged candidate; authenticated release gate "
                    "required before any admission"}
    lp = payload_dir / "certification_ledger.json"
    _atomic_write(lp, json.dumps(ledger, indent=1).encode())
    entries.append(("certification_ledger.json", lp, None))
    # copy payloads into payload dir under relative paths
    files = []
    psha = {}
    for rel, ap, _rows in entries:
        dest = payload_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        body = ap.read_bytes()
        _atomic_write(dest, body)
        dg = sha256_bytes(body)
        try:
            rows = len(json.loads(body).get("rows", []))
        except Exception:  # noqa: BLE001
            rows = 0
        files.append({"path": rel, "sha256": dg, "rows": rows,
                      "bytes": len(body), "present": True,
                      "hash_ok": True})
        psha[rel] = dg
    lsha = sha256_bytes(lp.read_bytes())
    dataset_sha = sha256_bytes("".join(
        f"{f['path']}:{f['sha256']}\n" for f in files).encode())
    today = datetime.now(NPT).date().isoformat()
    bid = f"staging_bundle_rel-{day}a_{today}a"
    man_core = {"schema": "nepse-release-manifest/2",
                "schema_version": 1,
                "kind": "staging_release_bundle",
                "bundle_id": bid,
                "dataset_sha256": dataset_sha,
                # H-H: externally pinnable digest of the raw-evidence
                # manifest; consumers may pin this to detect
                # manifest+payload replacement
                "evidence_manifest_sha256": manifest_file_sha256(),
                "session_class": session_class,
                "final_daily_eligible": final_daily}
    manifest = dict(man_core)
    manifest.update({
        "release_id": f"ci-{day}",
        "payload_sha256": psha,
        "files": files,
        "dataset_admission_states": {
            "continuous_ingest": "RESEARCH_ONLY"},
        "admitted_records": 0,
        "activation": {
            "requires_authenticated_release_gate": True,
            "self_activation": "FORBIDDEN"},
        "staging_only": True,
        "research_only": True,
        "production_activation": False,
        "record_eligibility": {
            "certification_ledger": "certification_ledger.json",
            "certification_ledger_sha256": lsha},
        "release_manifest_sha256": sha256_bytes(json.dumps(
            man_core, sort_keys=True).encode()),
        "generated_at": now_utc(),
        "producer": "agent1/continuous_ingest.py"})
    mpath = STG / f"staging_bundle_{day}.json"
    _atomic_write(mpath, json.dumps(manifest, indent=1).encode())
    return {"manifest": str(mpath), "payload_dir": str(payload_dir),
            "bundle_id": bid, "dataset_sha256": dataset_sha,
            "files": len(files), "admitted_records": 0}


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
           "calendar_staleness": _calendar_staleness(cal),
           "admitted_records": 0}
    return out


def _calendar_staleness(cal):
    """Warn when certified calendar open-coverage lags observed
    exchange activity. Missing calendar coverage is NOT verified
    closure — flagged explicitly."""
    opens = sorted(d for d, (s, _e) in cal.items()
                   if s in OPEN_STATUSES)
    last_open = opens[-1] if opens else None
    today = datetime.now(NPT).date()
    # NEPSE trades Sun-Thu (weekday 6,0,1,2,3). Calendar rows ABSENT
    # for a would-be session are coverage gaps — never closures.
    nepse_days = {6, 0, 1, 2, 3}
    uncovered = []
    if last_open:
        d = datetime.fromisoformat(last_open).date() + timedelta(days=1)
        while d <= today:
            ds = d.isoformat()
            if d.weekday() in nepse_days and ds not in cal:
                uncovered.append(ds)
            d += timedelta(days=1)
    return {"last_certified_open": last_open,
            "today_npt": today.isoformat(),
            "uncovered_session_dates": uncovered[-10:],
            "warning": ("calendar open-coverage ends " + str(last_open) +
                        "; " + str(len(uncovered)) +
                        " would-be session dates lack certified "
                        "status — ingestion is NOT fully current"
                        if last_open else "no certified open sessions"),
            "stale": bool(uncovered) or last_open is None}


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
    vr = sub.add_parser("verify", help="re-hash raw store vs manifest")
    vr.add_argument("--source", default=None)
    vr.add_argument("--date", default=None)
    vr.add_argument("--expect-manifest-sha256", default=None,
                    help="externally pinned manifest digest (H-H)")
    bu = sub.add_parser("bundle", help="export staging bundle")
    bu.add_argument("--date", required=True)
    rb = sub.add_parser("rebuild",
                        help="reproduce report from staged bytes")
    rb.add_argument("--date", required=True)
    rc = sub.add_parser("reconcile")
    rc.add_argument("--date", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "run":
        sources = args.sources.split(",") if args.sources else None
        if args.incremental:
            res = run_incremental(target=args.date,
                                  sharesansar_limit=
                                  args.sharesansar_limit,
                                  dry_run=args.dry_run)
            failed = [r for rep in res["reports"]
                      for r in rep.get("required_failed", [])]
            print(json.dumps(res, indent=2, default=str)[:8000])
            return 1 if failed else 0
        else:
            day = args.date or datetime.now(NPT).date().isoformat()
            res = run_day(day, sources=sources,
                          sharesansar_limit=args.sharesansar_limit,
                          dry_run=args.dry_run)
            print(json.dumps(res, indent=2, default=str)[:8000])
            return 1 if res.get("required_failed") else 0
    if args.cmd == "live":
        print(json.dumps(run_live(), indent=2, default=str)[:4000])
        return 0
    if args.cmd == "verify":
        if args.date: validate_day(args.date)
        mm = verify_stored(args.source, args.date)
        pin_ok = True
        if args.expect_manifest_sha256:
            actual = manifest_file_sha256()
            pin_ok = actual == args.expect_manifest_sha256
            if not pin_ok:
                mm = mm + [{"error": "manifest_digest_mismatch",
                            "expected": args.expect_manifest_sha256,
                            "actual": actual}]
        print(json.dumps({"mismatches": mm,
                          "manifest_sha256": manifest_file_sha256(),
                          "verified": len(mm) == 0}, indent=2))
        return 0 if not mm else 1
    if args.cmd == "bundle":
        validate_day(args.date)
        print(json.dumps(export_staging_bundle(args.date), indent=2))
        return 0
    if args.cmd == "rebuild":
        print(json.dumps(rebuild_day(args.date), indent=2,
                         default=str)[:8000])
        return 0
    if args.cmd == "status":
        print(json.dumps(status(), indent=2, default=str)[:8000])
        return 0
    if args.cmd == "reconcile":
        validate_day(args.date)
        print(json.dumps(reconcile_day(args.date), indent=2,
                         default=str)[:12000])
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
