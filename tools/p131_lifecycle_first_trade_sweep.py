#!/usr/bin/env python3
"""P131 lifecycle first-trade sweep against kaggle_floorsheet/NEPSE_data.

Contract-level first positive-volume date per eligible equity, validated
against the session calendar, lifecycle/security-identity boundaries,
measured floorsheet session completeness, effective-dated broker identity
evidence where available, and independent staged OHLCV archives grouped by
upstream publisher lineage. Derived evidence only: admitted_records=0, no
canonical promotion.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evidence/p131_lifecycle_first_trade_sweep_2026-11-30"
NEPSE_DATA = ROOT / "data/staging/kaggle_floorsheet/NEPSE_data"
SECURITY_MASTER = ROOT / "security_master/security_master.csv"
CALENDAR = ROOT / "calendar/trading_calendar.csv"
SOURCE_REGISTRY = ROOT / "manifests/source_registry.csv"
SECURITY_IDENTITY_MASTER = ROOT / "evidence/security_identity_lifecycle_master_2026-11-29.csv"
LIFECYCLE_EVENTS = ROOT / "evidence/pr469_baseline/nepse_security_lifecycle_events_2026-11-26.csv"
BROKER_COVERAGE = ROOT / "nepse_historical_validation/broker_coverage_report.csv"
LINEAGE_EVIDENCE = ROOT / "evidence/p131_source_lineage_2026-11-30.json"
BROKER_MASTER = ROOT / "security_master/broker_master.csv"
OFFICIAL_MARKET_SUMMARY = ROOT / "nepse_historical_validation/official_market_summary_raw/official_market_summary.csv"
MARKET_SUMMARY_DAILY = ROOT / "verified/market_sentiment/market_summary_daily.csv"
LIFECYCLE_REVIEW_QUEUE = OUT / "lifecycle_review_queue.csv"
ARCHIVE_START_FALLBACK = "2014-05-05"
NPT = timezone(timedelta(hours=5, minutes=45))
VERIFIED_OPEN = {"verified_open", "verified_exceptional_open"}
# Independent agreement is counted by distinct upstream publisher lineage.
# srijan and zeuton are documented ShareSansar-lineage; menace upstream is
# unverified and can never corroborate. See p131_source_lineage_2026-11-30.json.
SOURCE_LINEAGE = {
    "chukul": "chukul_historydata",
    "srijan": "sharesansar_lineage",
    "zeuton": "sharesansar_lineage",
    "menace": "unverified_lineage",
    "sharesansar": "sharesansar_lineage",
    "sharehub_ltp": "sharehub_nepal",
}
KNOWN_INDEPENDENT_LINEAGES = {"chukul_historydata", "sharesansar_lineage", "sharehub_nepal"}
CONTRACT_DATE_RE = re.compile(r"^(20\d{2})(\d{2})(\d{2})")
EXPECTED_HEADER = ["#", "transact. no.", "symbol", "buyer", "seller", "quantity", "rate", "amount", "date"]
# NEPSE floorsheet publishes Amount = Quantity x Rate. Decimals are exact in
# the staged tape (observed residual 0.0); a 0.01 NPR bound covers 2-dp
# exchange rounding only. Quantities must be positive integers.
AMOUNT_TOLERANCE = Decimal("0.01")
BROKER_CODE_MIN = 1
BROKER_CODE_MAX = 999


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dec(s):
    """Parse a finite Decimal from exchange text; None on malformed input."""
    try:
        t = str(s).replace(",", "").replace('"', "").strip()
        if t == "":
            return None
        d = Decimal(t)
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def fnum(s):
    d = dec(s)
    return float(d) if d is not None else None


def file_date(path: Path) -> str:
    m = re.search(r"(20\d{2})[-_](\d{2})[-_](\d{2})", path.name)
    if not m:
        m = re.search(r"(20\d{2})/(\d{2})/(\d{2})", str(path))
    if not m:
        return ""
    try:
        return datetime.strptime("-".join(m.groups()), "%Y-%m-%d").date().isoformat()
    except ValueError:
        return ""


def read_target_rows(path: Path):
    """Return (header, rows) for a floorsheet file; rows are raw lists."""
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    rdr = csv.reader(io.StringIO(text))
    try:
        header = next(rdr)
    except StopIteration:
        header = []
    return header, list(rdr), raw


def load_security_master():
    rows = list(csv.DictReader(open(SECURITY_MASTER, newline="", encoding="utf-8-sig")))
    targets = {r["symbol"]: r for r in rows if r.get("instrument_type") == "equity"}
    issues = defaultdict(list)
    sid_to_syms = defaultdict(list)
    isin_to_syms = defaultdict(list)
    for r in rows:
        sid_to_syms[r.get("security_id", "")].append(r["symbol"])
        isin_to_syms[r.get("isin", "")].append(r["symbol"])
    dup_sids = {k for k, v in sid_to_syms.items() if k and len(set(v)) > 1}
    dup_isins = {k for k, v in isin_to_syms.items() if k and len(set(v)) > 1}
    for sym, r in targets.items():
        if r.get("security_id", "") in dup_sids:
            issues[sym].append("duplicate_security_id")
        if r.get("isin", "") in dup_isins:
            issues[sym].append("duplicate_isin")
        vf, vt = r.get("lifecycle_valid_from", ""), r.get("lifecycle_valid_to", "")
        if vf and vt and vt < vf:
            issues[sym].append("lifecycle_interval_inverted")
        cs = r.get("classification_trading_start_date", "")
        if cs and vt and cs > vt:
            issues[sym].append("classification_start_after_valid_to")
    return targets, issues


def load_calendar():
    status = {}
    conflicts = set()
    invalid = 0
    by_date = defaultdict(set)
    for r in csv.DictReader(open(CALENDAR, newline="", encoding="utf-8-sig")):
        d = r.get("date", "")
        try:
            datetime.strptime(d, "%Y-%m-%d")
        except ValueError:
            invalid += 1
            continue
        by_date[d].add(r.get("status", ""))
    for d, sts in by_date.items():
        if len(sts) > 1:
            conflicts.add(d)
            status[d] = "calendar_conflict"
        else:
            status[d] = next(iter(sts))
    return status, conflicts, {"invalid_date_rows": invalid, "conflict_dates": len(conflicts)}


def scan_nepse_data(targets):
    files = sorted(
        (p for p in NEPSE_DATA.rglob("*.csv") if p.is_file()),
        key=lambda p: (file_date(p) or "9999-99-99", str(p)),
    )
    best = {}
    row_dates = defaultdict(set)
    pos_dates = defaultdict(set)
    manifest = []
    file_exceptions = []
    exc = Counter()
    unknown = Counter()
    session_file_counts = Counter()
    session_stats = defaultdict(lambda: {"contracts": 0, "volume": Decimal(0), "turnover": Decimal(0), "symbols": set(), "bad_files": 0, "short_rows": 0, "malformed_rows": 0, "invalid_rows": 0})
    for path in files:
        fdate = file_date(path)
        rel = path.relative_to(ROOT).as_posix()
        if not fdate:
            exc["invalid_trade_date_files"] += 1
            file_exceptions.append({"path": rel, "exception": "invalid_or_missing_trade_date"})
            continue
        try:
            raw = path.read_bytes()
        except OSError as e:
            exc["unreadable_files"] += 1
            file_exceptions.append({"path": rel, "exception": f"unreadable:{e}"})
            continue
        digest = sha256_bytes(raw)
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            exc["decode_error_files"] += 1
            file_exceptions.append({"path": rel, "exception": f"decode_error:{e}"})
            continue
        rdr = csv.reader(io.StringIO(text))
        try:
            header = next(rdr)
        except StopIteration:
            header = []
        norm = [h.strip().lower() for h in header[:9]]
        schema_ok = norm == EXPECTED_HEADER
        if not schema_ok:
            exc["schema_exception_files"] += 1
            session_stats[fdate]["bad_files"] += 1
            file_exceptions.append({"path": rel, "trade_date": fdate, "exception": "unexpected_header"})
        row_count = 0
        target_hit = set()
        day_pos = defaultdict(list)
        day_seen = Counter()
        day_nonpos = Counter()
        day_malformed = Counter()
        for row in rdr:
            row_count += 1
            if len(row) < 9:
                exc["short_rows"] += 1
                session_stats[fdate]["short_rows"] += 1
                continue
            sym = row[2].strip()
            qty, rate, amount = dec(row[5]), dec(row[6]), dec(row[7])
            st = session_stats[fdate]
            st["contracts"] += 1
            if qty is None or rate is None or amount is None:
                st["malformed_rows"] += 1
            qty_int = qty is not None and qty == qty.to_integral_value() and qty > 0
            rate_ok = rate is not None and rate.is_finite() and rate > 0
            amount_ok = amount is not None and amount.is_finite() and amount > 0
            if not (qty_int and rate_ok and amount_ok):
                st["invalid_rows"] += 1
            if qty is not None and qty > 0 and rate is not None and rate > 0:
                st["volume"] += qty
                if amount is not None and amount.is_finite():
                    st["turnover"] += amount
                st["symbols"].add(sym)
            if sym not in targets:
                if sym:
                    unknown[sym] += 1
                continue
            target_hit.add(sym)
            row_dates[sym].add(fdate)
            day_seen[sym] += 1
            malformed = qty is None or rate is None or amount is None
            if malformed:
                day_malformed[sym] += 1
                exc["malformed_numeric_target_rows"] += 1
            if qty is not None and rate is not None and qty > 0 and rate > 0:
                day_pos[sym].append({
                    "contract": row[1].strip(), "qty": qty, "rate": rate,
                    "amount": amount, "row_date": row[8].strip()[:10],
                    "buyer": row[3].strip(), "seller": row[4].strip(),
                })
                pos_dates[sym].add(fdate)
            else:
                day_nonpos[sym] += 1
                exc["nonpositive_or_invalid_target_rows"] += 1
        for sym, rows in day_pos.items():
            cur = best.get(sym)
            info = {"path": rel, "sha256": digest}
            if cur is None or fdate < cur["date"]:
                best[sym] = {
                    "date": fdate, "files": [info], "contracts": list(rows),
                    "seen_rows": day_seen[sym], "nonpositive_rows": day_nonpos[sym] + day_malformed[sym],
                    "malformed_rows": day_malformed[sym],
                }
            elif fdate == cur["date"]:
                cur["contracts"].extend(rows)
                cur["files"].append(info)
                cur["seen_rows"] += day_seen[sym]
                cur["nonpositive_rows"] += day_nonpos[sym] + day_malformed[sym]
                cur["malformed_rows"] += day_malformed[sym]
        manifest.append({
            "path": rel, "sha256": digest, "bytes": len(raw),
            "data_rows": row_count, "target_symbols": len(target_hit),
            "trade_date": fdate, "schema_ok": schema_ok,
        })
        session_file_counts[fdate] += 1
        if len(manifest) % 400 == 0:
            print(f"scanned {len(manifest)} files candidates={len(best)}/{len(targets)}", flush=True)
    found = {}
    for sym, b in best.items():
        found[sym] = {
            "date": b["date"], "files": b["files"], "contracts": b["contracts"],
            "seen_rows": b["seen_rows"], "nonpositive_rows": b["nonpositive_rows"],
            "malformed_rows": b["malformed_rows"],
        }
    seen_any = {s: min(ds) for s, ds in row_dates.items()}
    seen_zero_first = {s: min(row_dates[s] - pos_dates[s]) for s in row_dates if row_dates[s] - pos_dates[s]}
    exc["multi_file_sessions"] = sum(1 for c in session_file_counts.values() if c > 1)
    return found, seen_any, seen_zero_first, manifest, unknown, exc, file_exceptions, session_file_counts, session_stats


def broker_code_syntax_ok(s) -> bool:
    """Syntax-only broker code check: positive integer in the observed code range."""
    t = str(s).strip()
    if not re.fullmatch(r"\d+(?:\.0+)?", t):
        return False
    try:
        n = Decimal(t)
    except InvalidOperation:
        return False
    return n == n.to_integral_value() and BROKER_CODE_MIN <= int(n) <= BROKER_CODE_MAX


def load_broker_master():
    """Effective-dated broker identity evidence, if staged. Returns set of
    (broker_code, date) verified pairs or None when unavailable."""
    if not BROKER_MASTER.exists():
        return None
    verified = set()
    with open(BROKER_MASTER, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            code = (r.get("broker_id") or r.get("broker_code") or "").strip()
            vf = (r.get("effective_from") or r.get("valid_from") or "")[:10]
            vt = (r.get("effective_to") or r.get("valid_to") or "")[:10]
            verified.add((code, vf, vt))
    return verified


def broker_identity_verified(buyer, seller, day, broker_verified):
    if broker_verified is None:
        return False
    for code in (buyer, seller):
        t = str(code).strip()
        if not re.fullmatch(r"\d+(?:\.0+)?", t):
            return False
        base = re.sub(r"\.0+$", "", t)
        ok = any(
            c == base and (not vf or vf <= day) and (not vt or day <= vt)
            for c, vf, vt in broker_verified
        )
        if not ok:
            return False
    return True


def load_official_listing_dates():
    """Earliest exchange/lifecycle-event listing date per symbol, if present
    in the pinned lifecycle event register. This is a distinct field and is
    never substituted for trading-start or first-executed trade dates."""
    out = {}
    if not LIFECYCLE_EVENTS.exists():
        return out
    for r in csv.DictReader(open(LIFECYCLE_EVENTS, newline="", encoding="utf-8-sig")):
        et = (r.get("event_type") or "").lower()
        sym = r.get("symbol", "")
        d = (r.get("event_date") or "")[:10]
        if not sym or not d or "list" not in et:
            continue
        if sym not in out or d < out[sym]:
            out[sym] = d
    return out


def validate_first_set(rec: dict, calendar_status: str, broker_verified=None) -> dict:
    rows = rec["contracts"]
    ids = []
    for r in rows:
        cid = str(r["contract"])
        cid = re.sub(r"\.0+$", "", cid.split(".")[0] if "." in cid else cid)
        ids.append(cid)
    id_dates = [CONTRACT_DATE_RE.match(i) for i in ids]
    prefix_ok = sum(1 for m in id_dates if m and "-".join(m.groups()) == rec["date"])
    uniq = len(set(ids)) == len(ids)
    dup_ids = len(ids) - len(set(ids))
    qty_pos = rate_pos = amt_ok = row_date_ok = broker_syn = broker_id = 0
    prices = []
    volume = Decimal(0)
    turnover = Decimal(0)
    for r in rows:
        qty, rate, amount = dec(r.get("qty")), dec(r.get("rate")), dec(r.get("amount"))
        qty_int = qty is not None and qty == qty.to_integral_value() and qty > 0
        rate_ok = rate is not None and rate.is_finite() and rate > 0
        amt_ok_row = (
            amount is not None and amount.is_finite()
            and qty is not None and rate is not None
            and abs(amount - qty * rate) <= AMOUNT_TOLERANCE
        )
        qty_pos += 1 if qty_int else 0
        rate_pos += 1 if rate_ok else 0
        amt_ok += 1 if amt_ok_row else 0
        row_date_ok += 1 if str(r.get("row_date", ""))[:10] == rec["date"] else 0
        bsyn = broker_code_syntax_ok(r.get("buyer")) and broker_code_syntax_ok(r.get("seller"))
        broker_syn += 1 if bsyn else 0
        broker_id += 1 if broker_identity_verified(r.get("buyer"), r.get("seller"), rec["date"], broker_verified) else 0
        if rate is not None and rate > 0:
            prices.append(rate)
        if qty_int:
            volume += qty
        if amount is not None and amount.is_finite():
            turnover += amount
    rates = prices
    return {
        "contracts": len(rows),
        "unique_contract_ids": uniq,
        "duplicate_contract_id_rows": dup_ids,
        "contract_id_date_prefix_rows": prefix_ok,
        "qty_positive_integral_rows": qty_pos,
        "rate_positive_finite_rows": rate_pos,
        "amount_arithmetic_rows": amt_ok,
        "row_date_match_rows": row_date_ok,
        "broker_syntax_rows": broker_syn,
        "broker_identity_verified_rows": broker_id,
        "nonpositive_rows_same_day": rec.get("nonpositive_rows", 0),
        "malformed_rows_same_day": rec.get("malformed_rows", 0),
        "seen_rows_same_day": rec.get("seen_rows", 0),
        "price_min": min(rates) if rates else "",
        "price_max": max(rates) if rates else "",
        "volume": int(volume) if volume == volume.to_integral_value() else str(volume),
        "turnover": float(turnover.quantize(Decimal("0.01"))) if turnover else 0.0,
        "session_status": calendar_status,
        "session_verified_open": calendar_status in VERIFIED_OPEN,
        "broker_identity_status": (
            "EFFECTIVE_DATED_VERIFIED" if broker_verified is not None and broker_id == len(rows)
            else "SYNTAX_ONLY_UNVERIFIED" if broker_verified is None
            else "PARTIAL_OR_UNVERIFIED"
        ),
        "validation_pass": bool(rows) and uniq and prefix_ok == len(rows)
        and qty_pos == len(rows) and rate_pos == len(rows) and amt_ok == len(rows)
        and row_date_ok == len(rows) and broker_syn == len(rows),
    }


def _norm_contract_id(cid):
    cid = str(cid)
    return re.sub(r"\.0+$", "", cid.split(".")[0] if "." in cid else cid)


def contract_exception_ledger_rows(sym, rec):
    """Row-level ledger of contract-tape exceptions inside one symbol's
    earliest positive-volume candidate set.

    Mirrors the per-row checks in validate_first_set but emits one record
    per failing contract with explicit reason flags. Raw field values are
    preserved verbatim; nothing is normalized away. Broker *identity* is
    intentionally not a ledger reason — effective-dated identity evidence
    is not staged (SYNTAX_ONLY_UNVERIFIED is a known global blocker), so
    only broker code *syntax* failures are recorded here.
    """
    rows = rec["contracts"]
    ids = [_norm_contract_id(r["contract"]) for r in rows]
    id_counts = Counter(ids)
    date_ = rec["date"]
    files = "|".join(f["path"] for f in rec.get("files", []))
    out = []
    for r, cid in zip(rows, ids):
        reasons = []
        if id_counts[cid] > 1:
            reasons.append("duplicate_contract_id")
        m = CONTRACT_DATE_RE.match(cid)
        if m is None:
            reasons.append("contract_id_unparseable")
        elif "-".join(m.groups()) != date_:
            reasons.append("contract_id_date_prefix_mismatch")
        qty, rate, amount = dec(r.get("qty")), dec(r.get("rate")), dec(r.get("amount"))
        qty_int = qty is not None and qty == qty.to_integral_value() and qty > 0
        if qty is not None and (not qty_int or qty <= 0):
            reasons.append("quantity_not_positive_integral")
        if rate is None or not rate.is_finite() or rate <= 0:
            reasons.append("rate_not_positive_finite")
        if not (
            amount is not None and amount.is_finite()
            and qty is not None and rate is not None
            and abs(amount - qty * rate) <= AMOUNT_TOLERANCE
        ):
            reasons.append("amount_arithmetic_mismatch")
        if str(r.get("row_date", ""))[:10] != date_:
            reasons.append("row_date_mismatch")
        if not (broker_code_syntax_ok(r.get("buyer")) and broker_code_syntax_ok(r.get("seller"))):
            reasons.append("broker_code_syntax_invalid")
        if reasons:
            out.append({
                "symbol": sym, "candidate_date": date_, "contract_id": cid,
                "contract_id_raw": str(r.get("contract", "")),
                "source_files": files,
                "quantity": str(r.get("qty", "")), "rate": str(r.get("rate", "")),
                "amount": str(r.get("amount", "")), "row_date": str(r.get("row_date", "")),
                "buyer": str(r.get("buyer", "")), "seller": str(r.get("seller", "")),
                "reasons": "|".join(reasons),
            })
    return out


def first_pos_from_pairs(pairs):
    pos = [d for d, v in pairs if v is not None and float(v) > 0]
    return min(pos) if pos else ""


def _hash_add(ind_manifest, path, kind, symbol=""):
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    ind_manifest.append({
        "path": path.relative_to(ROOT).as_posix(), "sha256": sha256_bytes(raw),
        "bytes": len(raw), "source_kind": kind, "symbol": symbol,
    })
    return raw


def independent_first_dates(targets):
    out = {s: {} for s in targets}
    ind_manifest = []
    exc = Counter()
    cdir = ROOT / "data/staging/chukul_historydata"
    if cdir.is_dir():
        for sym in targets:
            p = cdir / f"{sym}.json"
            if not p.exists():
                continue
            raw = _hash_add(ind_manifest, p, "chukul_historydata", sym)
            if raw is None:
                exc["chukul_unreadable"] += 1
                continue
            try:
                d = json.loads(raw.decode("utf-8"))
                pairs = []
                for ts, v in zip(d.get("t", []), d.get("vol", [])):
                    day = datetime.fromtimestamp(ts, tz=NPT).date().isoformat()
                    pairs.append((day, v))
                fd = first_pos_from_pairs(pairs)
                if fd:
                    out[sym]["chukul"] = fd
            except Exception:
                exc["chukul_malformed"] += 1
    sdir = ROOT / "data/staging/srijan_nepse_data/daily"
    if sdir.is_dir():
        pairs_by_sym = defaultdict(list)
        for p in sorted(sdir.glob("*/*.csv")):
            raw = _hash_add(ind_manifest, p, "srijan_daily", "")
            if raw is None:
                exc["srijan_unreadable"] += 1
                continue
            try:
                rdr = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
                if not rdr.fieldnames or "symbol" not in rdr.fieldnames or "date" not in rdr.fieldnames:
                    exc["srijan_schema"] += 1
                    continue
                for r in rdr:
                    sym = r.get("symbol")
                    if sym in targets:
                        pairs_by_sym[sym].append((r.get("date", "")[:10], r.get("volume")))
            except Exception:
                exc["srijan_malformed"] += 1
        for sym, pairs in pairs_by_sym.items():
            fd = first_pos_from_pairs(pairs)
            if fd:
                out[sym]["srijan"] = fd
    zp = ROOT / "data/staging/zeuton/nepse_prices.csv"
    if zp.exists():
        raw = _hash_add(ind_manifest, zp, "zeuton_nepse_prices", "")
        if raw is not None:
            best = {}
            try:
                rdr = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
                if not rdr.fieldnames or "symbol" not in rdr.fieldnames or "date" not in rdr.fieldnames:
                    exc["zeuton_schema"] += 1
                else:
                    for r in rdr:
                        sym = r.get("symbol")
                        if sym not in targets:
                            continue
                        d = r.get("date", "")[:10]
                        v = r.get("volume")
                        try:
                            vv = float(v) if v is not None else 0.0
                        except (TypeError, ValueError):
                            exc["zeuton_malformed_values"] += 1
                            continue
                        if not d or vv <= 0:
                            continue
                        if sym not in best or d < best[sym]:
                            best[sym] = d
            except Exception:
                exc["zeuton_malformed"] += 1
            for sym, fd in best.items():
                out[sym]["zeuton"] = fd
    mdir = ROOT / "data/staging/menace"
    if mdir.is_dir():
        for p in sorted(mdir.glob("*_unadjusted.csv")):
            sym = p.name.split("_unadjusted.csv")[0]
            if sym not in targets:
                continue
            raw = _hash_add(ind_manifest, p, "menace_unadjusted", sym)
            if raw is None:
                exc["menace_unreadable"] += 1
                continue
            pairs = []
            try:
                rdr = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
                if not rdr.fieldnames or "time" not in rdr.fieldnames:
                    exc["menace_schema"] += 1
                    continue
                for r in rdr:
                    pairs.append((r.get("time", "")[:10], r.get("volume")))
            except Exception:
                exc["menace_malformed"] += 1
                continue
            fd = first_pos_from_pairs(pairs)
            if fd:
                out[sym]["menace"] = fd
    sdir = ROOT / "data/staging/sharesansar_history"
    if sdir.is_dir():
        for sym in targets:
            p = sdir / f"{sym}.json"
            if not p.exists():
                continue
            raw = _hash_add(ind_manifest, p, "sharesansar_history", sym)
            if raw is None:
                exc["sharesansar_unreadable"] += 1
                continue
            try:
                d = json.loads(raw.decode("utf-8"))
                cols = d.get("cols", [])
                vi = cols.index("vol") if "vol" in cols else None
                di = cols.index("d") if "d" in cols else 0
                pos_dates = []
                for row in d.get("rows", []):
                    if vi is not None and row[vi]:
                        try:
                            if float(row[vi]) > 0:
                                pos_dates.append(str(row[di])[:10])
                        except (TypeError, ValueError):
                            exc["sharesansar_malformed_values"] += 1
                if pos_dates:
                    out[sym]["sharesansar"] = min(pos_dates)
            except Exception:
                exc["sharesansar_malformed"] += 1
    hdir = ROOT / "data/staging/sharehub_ltp_cache"
    if hdir.is_dir():
        wanted = set(targets)
        candidates = defaultdict(set)
        for mp in sorted(hdir.glob("*.json")):
            raw = _hash_add(ind_manifest, mp, "sharehub_ltp_cache", "")
            if raw is None:
                exc["sharehub_unreadable"] += 1
                continue
            try:
                d = json.loads(raw.decode("utf-8"))
            except Exception:
                exc["sharehub_malformed"] += 1
                continue
            dates = d.get("dates", [])
            series = d.get("series") or {}
            for sym in wanted:
                for entry in series.get(sym, []):
                    try:
                        idx, vol = int(entry[0]), entry[2]
                        vv = float(vol)
                    except Exception:
                        exc["sharehub_malformed_values"] += 1
                        continue
                    if vv > 0 and 0 <= idx < len(dates):
                        candidates[sym].add(dates[idx])
        for sym, ds in candidates.items():
            out[sym]["sharehub_ltp"] = min(ds)
    return out, ind_manifest, exc


def pin_decision_inputs():
    rows = []

    def add(path, kind):
        try:
            st = path.stat()
        except OSError:
            rows.append({"path": path.relative_to(ROOT).as_posix(), "sha256": "", "bytes": 0, "input_kind": kind, "status": "missing"})
            return
        rows.append({
            "path": path.relative_to(ROOT).as_posix(), "sha256": sha256_file(path),
            "bytes": st.st_size, "input_kind": kind, "status": "pinned",
        })

    add(SECURITY_MASTER, "security_master")
    add(CALENDAR, "trading_calendar")
    add(SOURCE_REGISTRY, "source_lineage_registry")
    add(LINEAGE_EVIDENCE, "source_lineage_evidence")
    add(SECURITY_IDENTITY_MASTER, "security_identity_lifecycle_master")
    add(LIFECYCLE_EVENTS, "lifecycle_events")
    add(BROKER_COVERAGE, "broker_coverage_report")
    add(OFFICIAL_MARKET_SUMMARY, "official_market_summary_controls")
    add(MARKET_SUMMARY_DAILY, "market_summary_daily_controls")
    add(Path(__file__).resolve(), "sweep_code")
    add(ROOT / "test_p131_lifecycle_first_trade_sweep.py", "sweep_regression_tests")
    return rows


def credible_earlier_observations(ind_dates, candidate, calendar_status):
    """Bucket earlier independent positive-volume observations.

    verified_open earlier dates are direct first-execution vetoes.
    Anything else (closed, conflict, project-accepted, unknown/unresolved)
    is a contradiction requiring investigation — never silently ignored.
    """
    earlier = {}
    unresolved = {}
    for src, d in ind_dates.items():
        if not d or not candidate or d >= candidate:
            continue
        st = calendar_status.get(d, "")
        if st in VERIFIED_OPEN:
            earlier[src] = d
        else:
            unresolved[src] = {"date": d, "calendar_status": st or "NOT_IN_CALENDAR"}
    return earlier, unresolved


def load_official_controls():
    """Official NEPSE session controls: contract count, share volume,
    turnover and traded-security count per business date."""
    controls = {}
    if OFFICIAL_MARKET_SUMMARY.exists():
        for r in csv.DictReader(open(OFFICIAL_MARKET_SUMMARY, newline="", encoding="utf-8-sig")):
            d = r.get("business_date", "")[:10]
            if not d:
                continue
            controls[d] = {
                "transactions": dec(r.get("transactions")),
                "traded_shares": dec(r.get("traded_shares")),
                "turnover_npr": dec(r.get("turnover_npr")),
                "securities": dec(r.get("securities")),
                "source": "official_market_summary",
            }
    if MARKET_SUMMARY_DAILY.exists():
        for r in csv.DictReader(open(MARKET_SUMMARY_DAILY, newline="", encoding="utf-8-sig")):
            d = r.get("date", "")[:10]
            if not d:
                continue
            cur = controls.setdefault(d, {"source": "market_summary_daily"})
            for k_file, k_ctl in (("transactions", "transactions"), ("traded_shares", "traded_shares"), ("turnover_npr", "turnover_npr"), ("traded_securities", "securities")):
                v = dec(r.get(k_file))
                if v is not None and cur.get(k_ctl) is None:
                    cur[k_ctl] = v
            cur.setdefault("source", "market_summary_daily")
    return controls


# Official reconciliation: contract count, traded shares and traded-security
# count must match EXACTLY (integer equality). Turnover is Decimal with a
# documented 0.01 NPR bound covering 2-dp exchange rounding only. Matches
# within 0.5% but not exact are DIAGNOSTIC_APPROXIMATE_MATCH — evidence only,
# never certification of completeness.
OFFICIAL_APPROX_REL_TOL = Decimal("0.005")
TURNOVER_ROUNDING_TOL = Decimal("0.01")


def _exact_int_ok(a, b):
    return (
        a is not None and b is not None
        and a == b and a == a.to_integral_value() and b == b.to_integral_value()
    )


def _turnover_exact_ok(a, b):
    return a is not None and b is not None and abs(a - b) <= TURNOVER_ROUNDING_TOL


def _approx_ok(a, b):
    if a is None or b is None:
        return False
    if b == 0:
        return a == 0
    return abs(a - b) / abs(b) <= OFFICIAL_APPROX_REL_TOL


def reconcile_session(date, session_stats, official_controls):
    """Reconcile one floorsheet session against official NEPSE controls.

    Returns (status, detail). Exact integer equality is required for
    transactions/traded_shares/securities; turnover must agree within
    0.01 NPR (2-dp rounding). Approximate (<=0.5%) agreement is reported as
    DIAGNOSTIC_APPROXIMATE_MATCH only.
    """
    ctl = official_controls.get(date)
    st = session_stats.get(date)
    if st is None or st["contracts"] == 0:
        return "NO_FLOORSHEET_SESSION", {}
    if ctl is None:
        return "NO_OFFICIAL_CONTROL", {}
    fs = {
        "transactions": Decimal(st["contracts"]),
        "traded_shares": st["volume"],
        "turnover_npr": st["turnover"],
        "securities": Decimal(len(st["symbols"])),
    }
    exact = {
        "transactions": _exact_int_ok(fs["transactions"], ctl.get("transactions")),
        "traded_shares": _exact_int_ok(fs["traded_shares"], ctl.get("traded_shares")),
        "turnover_npr": _turnover_exact_ok(fs["turnover_npr"], ctl.get("turnover_npr")),
        "securities": _exact_int_ok(fs["securities"], ctl.get("securities")),
    }
    approx = {k: _approx_ok(fs[k], ctl.get(k)) for k in fs}
    available = [k for k in exact if ctl.get(k) is not None]
    if not available:
        return "NO_OFFICIAL_CONTROL", {}
    full = all(ctl.get(k) is not None for k in fs)
    exact_all = all(exact[k] for k in available)
    approx_all = all(approx[k] for k in available)
    detail = {
        "floorsheet": {k: str(fs[k]) for k in fs},
        "official": {k: (str(ctl[k]) if ctl.get(k) is not None else "") for k in fs},
        "exact_checks": {k: ("NA" if ctl.get(k) is None else str(exact[k])) for k in fs},
        "approx_checks": {k: ("NA" if ctl.get(k) is None else str(approx[k])) for k in fs},
        "control_source": ctl.get("source", ""),
    }
    if exact_all and full:
        return "RECONCILED_MATCH", detail
    if exact_all:
        return "PARTIAL_CONTROL_MATCH", detail
    if approx_all:
        return "DIAGNOSTIC_APPROXIMATE_MATCH", detail
    return "RECONCILED_MISMATCH", detail


def session_denominator(coverage_start, candidate, verified_dates, calendar_status, file_date_set):
    """Session denominator for coverage: every verified-open session plus
    every unresolved date (non-verified-open calendar rows and floorsheet
    file dates absent from the calendar) inside the window. Unresolved
    dates can never silently disappear from the denominator."""
    lo = bisect_left(verified_dates, coverage_start)
    hi = bisect_right(verified_dates, candidate)
    verified_window = verified_dates[lo:hi]
    denom = set(verified_window)
    unresolved = set()
    for d, st in calendar_status.items():
        if coverage_start <= d <= candidate and st not in VERIFIED_OPEN:
            # verified-closed sessions are legitimately closed; every other
            # non-verified status (project-accepted-open, calendar_conflict,
            # unknown) is unresolved and stays in the denominator.
            if st not in {"verified_closed", "verified_exceptional_closed"}:
                unresolved.add(d)
    for d in file_date_set:
        if coverage_start <= d <= candidate and d not in calendar_status:
            unresolved.add(d)
    denom |= unresolved
    return {
        "denominator_sessions": len(denom),
        "verified_open_sessions": len(verified_window),
        "unresolved_session_dates": sorted(unresolved),
        "unresolved_session_count": len(unresolved),
    }


def coverage_measurements(coverage_start, candidate, file_date_set, verified_dates, calendar_status, session_stats, official_controls):
    """Separate coverage measurements: file availability, valid contract
    coverage, official session reconciliation and lifecycle coverage."""
    denom = session_denominator(coverage_start, candidate, verified_dates, calendar_status, file_date_set)
    lo = bisect_left(verified_dates, coverage_start)
    hi = bisect_right(verified_dates, candidate)
    window_verified = verified_dates[lo:hi]
    denom_dates = set(window_verified) | set(denom["unresolved_session_dates"])
    file_available = sum(1 for d in denom_dates if d in file_date_set)
    valid_contract = 0
    reconciled = 0
    reconciliation_fail = []
    for d in sorted(denom_dates):
        if d not in file_date_set:
            continue
        st = session_stats.get(d)
        if (
            st is not None
            and st["contracts"] > 0
            and st.get("bad_files", 0) == 0
            and st.get("short_rows", 0) == 0
            and st.get("malformed_rows", 0) == 0
            and st.get("invalid_rows", 0) == 0
        ):
            valid_contract += 1
        status, _ = reconcile_session(d, session_stats, official_controls)
        if status == "RECONCILED_MATCH":
            reconciled += 1
        elif status == "RECONCILED_MISMATCH":
            reconciliation_fail.append(d)
    denom_n = denom["denominator_sessions"] or 1
    recon_complete = denom["denominator_sessions"] > 0 and reconciled == denom["denominator_sessions"]
    complete = (
        denom["unresolved_session_count"] == 0
        and file_available == denom["denominator_sessions"]
        and valid_contract == denom["denominator_sessions"]
        and recon_complete
    )
    return {
        **denom,
        "floorsheet_file_availability": file_available,
        "floorsheet_file_availability_pct": round(100.0 * file_available / denom_n, 2),
        "valid_contract_coverage": valid_contract,
        "valid_contract_coverage_pct": round(100.0 * valid_contract / denom_n, 2),
        "official_reconciled_sessions": reconciled,
        "official_reconciliation_complete": recon_complete,
        "official_reconciliation_failures": reconciliation_fail[:20],
        "historical_lifecycle_coverage_complete": complete,
    }


def applicable_lifecycle_start(meta):
    starts = [d for d in (meta.get("classification_trading_start_date", ""), meta.get("lifecycle_valid_from", "")) if d]
    return max(starts) if starts else ""


def archive_start(manifest):
    dates = [m["trade_date"] for m in manifest if m.get("trade_date")]
    return min(dates) if dates else ARCHIVE_START_FALLBACK


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    targets, identity_issues = load_security_master()
    calendar, calendar_conflicts, cal_stats = load_calendar()
    broker_verified = load_broker_master()
    found, seen_any, seen_zero_first, manifest, unknown, exc, file_exceptions, session_file_counts, session_stats = scan_nepse_data(targets)
    ind, ind_manifest, ind_exc = independent_first_dates(targets)
    official_controls = load_official_controls()
    listing_dates = load_official_listing_dates()
    decision_inputs = pin_decision_inputs()
    astart = archive_start(manifest)
    file_date_set = {m["trade_date"] for m in manifest if m.get("trade_date")}
    verified_dates = sorted(d for d, s in calendar.items() if s in VERIFIED_OPEN)

    rows = []
    exception_ledger = []
    for sym in sorted(targets):
        meta = targets[sym]
        rec = found.get(sym)
        ind_dates = ind.get(sym, {})
        ind_vals = [v for v in ind_dates.values() if v]
        earliest_ind = min(ind_vals) if ind_vals else ""
        issues = identity_issues.get(sym, [])
        if rec:
            stats = validate_first_set(rec, calendar.get(rec["date"], ""), broker_verified)
            exception_ledger.extend(contract_exception_ledger_rows(sym, rec))
            candidate = rec["date"]
            earlier, earlier_unresolved = credible_earlier_observations(ind_dates, candidate, calendar)
            life_start = applicable_lifecycle_start(meta)
            coverage_start = life_start or ""
            rec_status, rec_detail = reconcile_session(candidate, session_stats, official_controls)
            cov = coverage_measurements(coverage_start, candidate, file_date_set, verified_dates, calendar, session_stats, official_controls) if life_start else None
            coverage_era = (
                "LIFECYCLE_START_UNKNOWN" if not life_start
                else "MEASURED_COMPLETE_FROM_LIFECYCLE_START" if cov["historical_lifecycle_coverage_complete"]
                else "MEASURED_INCOMPLETE_HISTORICAL_COVERAGE"
            )
            archive_boundary = candidate == astart and ((life_start and life_start < astart) or (earliest_ind and earliest_ind < astart))
            agree = [k for k, v in ind_dates.items() if v == candidate]
            agree_lineages = sorted({
                SOURCE_LINEAGE.get(k) for k in agree
                if SOURCE_LINEAGE.get(k) in KNOWN_INDEPENDENT_LINEAGES
            })
            agree_known_sources = sorted(k for k in agree if SOURCE_LINEAGE.get(k) in KNOWN_INDEPENDENT_LINEAGES)
            identity_ok = not issues
            class_start = meta.get("classification_trading_start_date", "") or ""
            valid_from = meta.get("lifecycle_valid_from", "") or ""
            valid_to = meta.get("lifecycle_valid_to", "") or ""
            boundary_ok = (
                (not class_start or candidate >= class_start)
                and (not valid_from or candidate >= valid_from)
                and (not valid_to or candidate <= valid_to)
            )
            if not stats["validation_pass"]:
                tier = "FLOORSHEET_CONTRACT_VALIDATION_FAIL"
            elif not stats["session_verified_open"]:
                tier = "NON_VERIFIED_SESSION_REVIEW"
            elif not identity_ok or not boundary_ok:
                tier = "LIFECYCLE_IDENTITY_BOUNDARY_REVIEW"
            elif not life_start:
                tier = "LIFECYCLE_START_UNKNOWN_REVIEW"
            elif archive_boundary:
                tier = "PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE"
            elif earlier:
                tier = "EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW"
            elif earlier_unresolved:
                tier = "EARLIER_OBSERVATION_UNRESOLVED_SESSION_REVIEW"
            elif not cov["historical_lifecycle_coverage_complete"]:
                tier = "HISTORICAL_COVERAGE_INCOMPLETE_REVIEW"
            elif len(agree_lineages) >= 2 and rec_status != "RECONCILED_MATCH":
                tier = "OFFICIAL_SESSION_RECONCILIATION_" + (
                    "MISMATCH" if rec_status == "RECONCILED_MISMATCH"
                    else "PARTIAL" if rec_status == "PARTIAL_CONTROL_MATCH"
                    else "APPROXIMATE" if rec_status == "DIAGNOSTIC_APPROXIMATE_MATCH"
                    else "UNAVAILABLE"
                ) + "_REVIEW"
            elif len(agree_lineages) >= 2:
                tier = "MULTI_INDEPENDENT_ARCHIVE_AGREE_FIRST_TRADE_CANDIDATE"
            elif len(agree_lineages) == 1:
                tier = "SINGLE_INDEPENDENT_AGREE_REVIEW"
            else:
                tier = "FLOORSHEET_ONLY_REVIEW"
            proposed = candidate if tier == "MULTI_INDEPENDENT_ARCHIVE_AGREE_FIRST_TRADE_CANDIDATE" else ""
            file_list = "|".join(f["path"] for f in rec["files"])
            rows.append({
                "symbol": sym, "security_id": meta.get("security_id", ""), "isin": meta.get("isin", ""),
                "instrument_type": meta.get("instrument_type", ""),
                "current_first_executed_trade_date": meta.get("first_executed_trade_date", ""),
                "lifecycle_valid_from": meta.get("lifecycle_valid_from", ""),
                "classification_trading_start_date": meta.get("classification_trading_start_date", ""),
                "lifecycle_evidence_status": meta.get("lifecycle_evidence_status", ""),
                "earliest_observed_positive_volume_date": candidate,
                "floorsheet_first_positive_date": candidate,
                "established_first_executed_trade_date": "",
                "floorsheet_file": rec["files"][0]["path"] if rec["files"] else "",
                "floorsheet_sha256": rec["files"][0]["sha256"] if rec["files"] else "",
                "floorsheet_files": file_list, "candidate_session_file_count": session_file_counts.get(candidate, 0),
                "candidate_symbol_file_count": len(rec["files"]),
                "contracts": stats["contracts"], "volume": stats["volume"], "turnover": stats["turnover"],
                "price_min": stats["price_min"], "price_max": stats["price_max"],
                "contract_validation": "PASS" if stats["validation_pass"] else "FAIL",
                "session_status": stats["session_status"], "session_verified_open": stats["session_verified_open"],
                "broker_syntax_rows": stats["broker_syntax_rows"],
                "broker_identity_verified_rows": stats["broker_identity_verified_rows"],
                "broker_identity_status": stats["broker_identity_status"],
                "independent_first_dates": json.dumps(ind_dates, sort_keys=True),
                "independent_agree_count": len(agree), "independent_agree_sources": "|".join(sorted(agree)),
                "independent_agree_known_sources": "|".join(agree_known_sources),
                "independent_agree_lineage_count": len(agree_lineages), "independent_agree_lineages": "|".join(agree_lineages),
                "earlier_independent_observations": json.dumps(earlier, sort_keys=True),
                "earlier_unresolved_observations": json.dumps(earlier_unresolved, sort_keys=True),
                "earliest_independent_first_date": earliest_ind,
                "official_listing_date": listing_dates.get(sym, ""),
                "exchange_reported_trading_start_date": meta.get("classification_trading_start_date", ""),
                "independently_established_first_executed_trade_date": "",
                "official_session_reconciliation": rec_status,
                "official_session_reconciliation_detail": json.dumps(rec_detail, sort_keys=True),
                "verified_first_execution_eligible": tier == "MULTI_INDEPENDENT_ARCHIVE_AGREE_FIRST_TRADE_CANDIDATE",
                "coverage_era": coverage_era, "coverage_start": coverage_start,
                "coverage_denominator_sessions": cov["denominator_sessions"] if cov else "",
                "coverage_unresolved_session_count": cov["unresolved_session_count"] if cov else "",
                "floorsheet_file_availability_pct": cov["floorsheet_file_availability_pct"] if cov else "",
                "valid_contract_coverage_pct": cov["valid_contract_coverage_pct"] if cov else "",
                "official_reconciled_sessions": cov["official_reconciled_sessions"] if cov else "",
                "historical_lifecycle_coverage_complete": bool(cov and cov["historical_lifecycle_coverage_complete"]),
                "archive_boundary": archive_boundary,
                "input_validation_issues": "|".join(issues),
                "seen_any_date": seen_any.get(sym, ""), "first_zero_volume_seen_date": seen_zero_first.get(sym, ""),
                "proposed_first_executed_trade_date": proposed,
                "tier": tier,
                "admitted_records": 0,
            })
        else:
            zdate = seen_zero_first.get(sym, "") or seen_any.get(sym, "")
            tier = "ZERO_VOLUME_ONLY_REVIEW" if zdate else "NO_FLOORSHEET_POSITIVE_VOLUME"
            rows.append({
                "symbol": sym, "security_id": meta.get("security_id", ""), "isin": meta.get("isin", ""),
                "instrument_type": meta.get("instrument_type", ""),
                "current_first_executed_trade_date": meta.get("first_executed_trade_date", ""),
                "lifecycle_valid_from": meta.get("lifecycle_valid_from", ""),
                "classification_trading_start_date": meta.get("classification_trading_start_date", ""),
                "lifecycle_evidence_status": meta.get("lifecycle_evidence_status", ""),
                "earliest_observed_positive_volume_date": "",
                "floorsheet_first_positive_date": "", "established_first_executed_trade_date": "",
                "official_listing_date": listing_dates.get(sym, ""),
                "exchange_reported_trading_start_date": meta.get("classification_trading_start_date", ""),
                "independently_established_first_executed_trade_date": "",
                "floorsheet_file": "", "floorsheet_sha256": "", "floorsheet_files": "",
                "candidate_session_file_count": 0, "candidate_symbol_file_count": 0,
                "contracts": 0, "volume": "", "turnover": "", "price_min": "", "price_max": "",
                "contract_validation": "", "session_status": "", "session_verified_open": "",
                "broker_syntax_rows": 0, "broker_identity_verified_rows": 0,
                "broker_identity_status": "NO_CONTRACTS",
                "independent_first_dates": json.dumps(ind_dates, sort_keys=True),
                "independent_agree_count": 0, "independent_agree_sources": "",
                "independent_agree_known_sources": "", "independent_agree_lineage_count": 0,
                "independent_agree_lineages": "",
                "earlier_independent_observations": "{}", "earlier_unresolved_observations": "{}",
                "earliest_independent_first_date": earliest_ind,
                "official_session_reconciliation": "", "official_session_reconciliation_detail": "{}",
                "verified_first_execution_eligible": False,
                "coverage_era": "", "coverage_start": "", "coverage_denominator_sessions": "",
                "coverage_unresolved_session_count": "", "floorsheet_file_availability_pct": "",
                "valid_contract_coverage_pct": "", "official_reconciled_sessions": "",
                "historical_lifecycle_coverage_complete": False,
                "archive_boundary": False,
                "input_validation_issues": "|".join(issues),
                "seen_any_date": seen_any.get(sym, ""), "first_zero_volume_seen_date": seen_zero_first.get(sym, ""),
                "proposed_first_executed_trade_date": "",
                "tier": tier,
                "admitted_records": 0,
            })

    csv_path = OUT / "symbol_level_first_trade_sweep.csv"
    fields = list(rows[0].keys()) if rows else ["symbol"]
    with open(csv_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    with open(OUT / "source_hash_manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["path", "sha256", "bytes", "data_rows", "target_symbols", "trade_date", "schema_ok"])
        w.writeheader()
        w.writerows(manifest)
    with open(OUT / "independent_source_hash_manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["path", "sha256", "bytes", "source_kind", "symbol"])
        w.writeheader()
        w.writerows(ind_manifest)
    with open(OUT / "decision_inputs_manifest.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["path", "sha256", "bytes", "input_kind", "status"])
        w.writeheader()
        w.writerows(decision_inputs)
    with open(OUT / "contract_exception_ledger.csv", "w", newline="") as f:
        lfields = ["symbol", "candidate_date", "contract_id", "contract_id_raw", "source_files",
                   "quantity", "rate", "amount", "row_date", "buyer", "seller", "reasons"]
        w = csv.DictWriter(f, fieldnames=lfields)
        w.writeheader()
        w.writerows(exception_ledger)
    with open(OUT / "floorsheet_file_exceptions.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["path", "trade_date", "exception"])
        w.writeheader()
        for e in file_exceptions:
            w.writerow({"trade_date": "", **e})

    qfields = ["symbol", "tier", "proposed_first_executed_trade_date", "earliest_observed_positive_volume_date",
               "official_listing_date", "exchange_reported_trading_start_date", "lifecycle_valid_from",
               "coverage_era", "official_session_reconciliation", "earlier_independent_observations",
               "earlier_unresolved_observations", "input_validation_issues", "review_reasons"]
    with open(LIFECYCLE_REVIEW_QUEUE, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=qfields)
        w.writeheader()
        for r in rows:
            if r["proposed_first_executed_trade_date"]:
                continue
            reasons = []
            if not r["earliest_observed_positive_volume_date"]:
                reasons.append("no_floorsheet_positive_volume")
            else:
                if r["tier"] == "LIFECYCLE_START_UNKNOWN_REVIEW":
                    reasons.append("missing_lifecycle_start_boundary")
                if r["tier"] == "PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE":
                    reasons.append("pre_archive_boundary")
                if r["earlier_independent_observations"] not in ("{}", ""):
                    reasons.append("earlier_verified_open_observation")
                if r["earlier_unresolved_observations"] not in ("{}", ""):
                    reasons.append("earlier_unresolved_session_contradiction")
                if r["tier"] == "HISTORICAL_COVERAGE_INCOMPLETE_REVIEW":
                    reasons.append("incomplete_historical_coverage")
                if r["official_session_reconciliation"] and r["official_session_reconciliation"] != "RECONCILED_MATCH":
                    reasons.append("official_session_not_reconciled")
                if r["input_validation_issues"]:
                    reasons.append("identity_or_lifecycle_input_issue")
            w.writerow({**{k: r.get(k, "") for k in qfields[:-1]}, "review_reasons": "|".join(reasons)})

    sap = next((r for r in rows if r["symbol"] == "SAPDBL"), {})
    sap_observed = sap.get("earliest_observed_positive_volume_date") or sap.get("floorsheet_first_positive_date") or ""
    sap_status = sap.get("lifecycle_evidence_status") or targets.get("SAPDBL", {}).get("lifecycle_evidence_status", "")
    summary = {
        "kind": "p131_lifecycle_first_trade_sweep",
        "stamp": "2026-11-30",
        "source": "data/staging/kaggle_floorsheet/NEPSE_data",
        "archive_start": astart,
        "coverage_method": "separated_measured_coverage_file_availability_valid_contracts_official_reconciliation_lifecycle_start",
        "eligible_equities": len(targets),
        "floorsheet_files": len(manifest),
        "floorsheet_positive_symbols": len(found),
        "sessions_with_multiple_files": exc["multi_file_sessions"],
        "floorsheet_sessions_with_contracts": sum(1 for s in session_stats.values() if s["contracts"] > 0),
        "official_control_dates": len(official_controls),
        "official_session_reconciliation_counts": dict(Counter(r.get("official_session_reconciliation", "") for r in rows if r.get("official_session_reconciliation"))),
        "official_session_reconciliation_session_counts": dict(sorted(Counter(
            reconcile_session(d, session_stats, official_controls)[0] for d in file_date_set
        ).items())),
        "lifecycle_review_queue_rows": sum(1 for r in rows if not r.get("proposed_first_executed_trade_date")),
        "contract_exception_ledger_rows": len(exception_ledger),
        "contract_exception_reason_counts": dict(Counter(
            reason for e in exception_ledger for reason in e["reasons"].split("|")
        )),
        "independent_source_files": len(ind_manifest),
        "decision_input_files": len(decision_inputs),
        "source_manifest_scope": "floorsheet_plus_independent_archives_plus_decision_inputs",
        "tier_counts": dict(Counter(r["tier"] for r in rows)),
        "contract_validation_pass": sum(1 for r in rows if r.get("contract_validation") == "PASS"),
        "proposed_first_trade_count": sum(1 for r in rows if r.get("proposed_first_executed_trade_date")),
        "exception_accounting": {
            "floorsheet": dict(exc),
            "independent_archives": dict(ind_exc),
            "calendar": cal_stats,
            "identity_issues_symbols": sum(1 for v in identity_issues.values() if v),
        },
        "admitted_records": 0,
        "sapdbl_reconciliation": {
            "symbol": "SAPDBL",
            "earliest_observed_positive_volume_date": sap_observed,
            "proposed_first_executed_trade_date": sap.get("proposed_first_executed_trade_date", ""),
            "established_first_executed_trade_date": "",
            "candidate_not_established": True,
            "tier": sap.get("tier", ""),
            "lifecycle_evidence_status": sap_status,
            "action": "RECONCILED_IN_SWEEP_OUTPUT_ONLY" if sap_observed else "NO_FLOORSHEET_POSITIVE_VOLUME",
            "canonical_security_master_changed": False,
        },
        "unknown_noneligible_symbols_seen": len(unknown),
        "method_note": "Contract tape is exchange-origin content via Kaggle mirror, not authenticated primary capture. Coverage is measured separately (floorsheet file availability, valid contract coverage, official session reconciliation vs NEPSE controls, historical lifecycle coverage) over a denominator that includes unresolved calendar dates. Proposal requires Decimal-exact contract PASS, verified-open session, lifecycle/identity boundaries with explicit lifecycle start, no earlier verified-open or unresolved-session independent observation, complete measured coverage, official session reconciliation MATCH, and >=2 distinct known upstream publisher lineages agreeing. Broker fields are syntax-validated only unless effective-dated broker identity evidence is staged. No admission.",
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (OUT / "sapdbl_reconciliation.csv").write_text(
        "symbol,earliest_observed_positive_volume_date,proposed_first_executed_trade_date,established_first_executed_trade_date,tier,lifecycle_evidence_status,action,canonical_security_master_changed,admitted_records\n"
        f"SAPDBL,{sap_observed},{sap.get('proposed_first_executed_trade_date', '')},,{sap.get('tier', '')},{sap_status},{'RECONCILED_IN_SWEEP_OUTPUT_ONLY' if sap_observed else 'NO_FLOORSHEET_POSITIVE_VOLUME'},false,0\n")
    (OUT / "methodology.md").write_text(f"""# P131 lifecycle first-trade sweep methodology (final corrections)

Source contract tape: `data/staging/kaggle_floorsheet/NEPSE_data` ({len(manifest)} files, archive_start={astart}). Eligible universe: `security_master/security_master.csv` equities ({len(targets)}). Floorsheets are processed in validated chronological order (`file_date` must parse as a real YYYY-MM-DD date). Multiple files for the same session are merged for the candidate date and counted (`candidate_session_file_count`/`candidate_symbol_file_count`); duplicate contract IDs across files fail `unique_contract_ids`. Unreadable, undecodable, invalid-date, schema-mismatch files and malformed/nonpositive/short rows are counted in `exception_accounting` and `floorsheet_file_exceptions.csv` — nothing is silently skipped.

Contract validation uses `Decimal` arithmetic only: quantity must be a positive integer, rate a positive finite Decimal, amount finite with `|amount - qty*rate| <= 0.01` NPR (exchange publishes Amount = Quantity x Rate; observed residual is 0.0). Buyer/seller must parse as integer broker codes in 1..999 — this is **syntax-only** validation (`broker_identity_status=SYNTAX_ONLY_UNVERIFIED`) unless effective-dated broker identity evidence is staged (`security_master/broker_master.csv`), in which case `EFFECTIVE_DATED_VERIFIED` is reported per row.

Session status joins `calendar/trading_calendar.csv`; duplicate calendar dates with conflicting statuses are marked `calendar_conflict` and never treated as verified open. Security identity duplicates (security_id/ISIN) and inverted lifecycle intervals are flagged in `input_validation_issues` and block proposals.

Independent archives are hashed and parsed from the same immutable bytes (`independent_source_hash_manifest.csv`). Agreement is counted by **upstream publisher lineage** (`SOURCE_LINEAGE` + `evidence/p131_source_lineage_2026-11-30.json`): chukul=`chukul_historydata`, sharehub_ltp=`sharehub_nepal`, and sharesansar/zeuton/srijan all=`sharesansar_lineage` (documented shared upstream). menace=`unverified_lineage` never counts. A proposal requires >=2 distinct known independent lineages agreeing with the floorsheet earliest observed positive-volume date.

Session status joins `calendar/trading_calendar.csv`; duplicate calendar dates with conflicting statuses are marked `calendar_conflict` and never treated as verified open. Security identity duplicates (security_id/ISIN) and inverted lifecycle intervals are flagged in `input_validation_issues` and block proposals. The applicable lifecycle start is `max(classification_trading_start_date, lifecycle_valid_from)`; when absent the row is `LIFECYCLE_START_UNKNOWN_REVIEW` — archive start is never used as proof of lifecycle commencement.

Coverage is measured separately per symbol over `[lifecycle_start, candidate]`:
- **floorsheet file availability** — fraction of denominator sessions with a floorsheet file;
- **valid contract coverage** — fraction whose session has >0 contract rows in structurally clean files (header-only, short-row/truncated, malformed-numeric, nonpositive/non-integral or schema-mismatch sessions do not count);
- **official session reconciliation** — floorsheet session aggregates (contract count, share volume, turnover, traded securities) reconciled against official NEPSE controls (`official_market_summary_raw` + `market_summary_daily`). Integer controls (transactions, traded shares, traded securities) must match **exactly**; turnover is a Decimal comparison allowing at most 0.01 NPR (one final 2-dp rounding cent — the documented exchange rounding rule). `RECONCILED_MATCH` requires all four controls present and matching; approximate (<=0.5%) agreement is `DIAGNOSTIC_APPROXIMATE_MATCH` — evidence only, never completeness; sessions without controls are unverifiable and block verified completeness;
- **historical lifecycle coverage** — complete only when the denominator has zero unresolved dates, every denominator session has a file with valid contracts, and **every** denominator session is `RECONCILED_MATCH` against all four official controls. Missing, partial, approximate or mismatched controls block completeness.

The denominator includes every verified-open session **plus unresolved dates**: non-verified-open calendar rows that are not verified-closed (e.g. `project_accepted_open`, conflicts) and floorsheet file dates absent from the calendar. Unresolved dates can never silently disappear. Header-only, truncated, malformed or unreconciled floorsheets are not proof of complete sessions.

Any staged archive reporting a positive-volume date earlier than the candidate vetoes the proposal when that date is a verified-open session (`EARLIER_INDEPENDENT_POSITIVE_VOLUME_REVIEW`); earlier observations on unresolved/closed/unknown dates are contradictions requiring investigation (`EARLIER_OBSERVATION_UNRESOLVED_SESSION_REVIEW`), never ignored.

A first-execution proposal additionally requires the candidate session to be `RECONCILED_MATCH` against official controls; otherwise the row is `OFFICIAL_SESSION_RECONCILIATION_MISMATCH_REVIEW`, `OFFICIAL_SESSION_RECONCILIATION_PARTIAL_REVIEW`, `OFFICIAL_SESSION_RECONCILIATION_APPROXIMATE_REVIEW` or `OFFICIAL_SESSION_RECONCILIATION_UNAVAILABLE_REVIEW`.

Every contract row failing a validation check inside a symbol's earliest positive-volume candidate set is exported verbatim to `contract_exception_ledger.csv` with pipe-joined reason flags (duplicate_contract_id, contract_id_unparseable, contract_id_date_prefix_mismatch, quantity_not_positive_integral, rate_not_positive_finite, amount_arithmetic_mismatch, row_date_mismatch, broker_code_syntax_invalid). The ledger preserves raw field values and source file paths; broker identity is not a ledger reason because effective-dated broker evidence is not staged. A symbol whose candidate set produces any ledger row necessarily fails `contract_validation`.

`earliest_observed_positive_volume_date` is the earliest positive-volume observation in the tape — it is **not** an established first-executed trade. `official_listing_date`, `exchange_reported_trading_start_date`, `earliest_observed_positive_volume_date`, `proposed_first_executed_trade_date` and `independently_established_first_executed_trade_date` are maintained as separate fields and never substituted. `established_first_executed_trade_date` and `independently_established_first_executed_trade_date` are always empty; `admitted_records=0`. Unresolved equities are queued in `lifecycle_review_queue.csv` with explicit review reasons.

Decision-critical inputs (security master, calendar, source registry, lineage evidence, lifecycle references, broker coverage, code and tests) are pinned in `decision_inputs_manifest.csv`.
""")
    print(json.dumps({"tiers": summary["tier_counts"], "files": len(manifest), "positive_symbols": len(found), "proposed": summary["proposed_first_trade_count"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
