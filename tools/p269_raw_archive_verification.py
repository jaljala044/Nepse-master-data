#!/usr/bin/env python3
"""P269 — verify P267 raw archive candidates and search the seven missing dates.

Work A re-hashes and validates the six P267 PARTIAL kaggle floorsheets against
the committed manifests and reconciles per-symbol aggregates to the P213 v2
derived OHLCV. Work B searches the mounted archive, ZIP central directories and
local mirror roots for the seven P267 NOT_FOUND dates.

Research-only: admitted_records=0, production_activation=false. Raw staged
files are read in place and are never modified or uploaded.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import platform
import re
import subprocess
import sys
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
P267_CSV = EV / "p267_local_archive_candidates_2015_2016.csv"
P267_JSON = EV / "p267_local_archive_candidates_2015_2016.json"
P131_HASH = EV / "p131_contract_exception_ledger_2026-11-30/floorsheet_file_hash_manifest.csv"
HIST_MANIFEST = EV / "historical_floorsheet_manifest_2026-11-29.csv"
P213_DIR = EV / "p213_reconstructed_ohlcv_v2"
CALENDAR_EXT = EV / "session_calendar_extension_2026-11-29.csv"
CALENDAR_BASE = EV / "pr469_baseline/nepse_session_calendar.csv"
OUT_JSON = EV / f"p269_raw_archive_verification_{STAMP}.json"
LEDGER_CSV = EV / f"p269_candidate_ledger_{STAMP}.csv"
SHA_CSV = EV / f"p269_sha256_verification_{STAMP}.csv"

EXPECTED_HEADER = ["#", "transact. no.", "symbol", "buyer", "seller",
                   "quantity", "rate", "amount", "date"]
HEADER_NORM = [h.strip().lower() for h in EXPECTED_HEADER]
CID_RE = re.compile(r"^(20\d{2})(\d{2})(\d{2})")
BROKER_RE = re.compile(r"\d+(?:\.0+)?")
AMOUNT_TOL = Decimal("0.01")
MISSING_DATES = ["2015-06-01", "2016-02-21", "2016-04-05", "2016-08-08",
                 "2016-08-09", "2016-08-10", "2016-11-30"]
CONTENT_EXTS = {".csv", ".json", ".txt", ".tsv", ".log", ".md"}
MAX_CONTENT_BYTES = 300_000_000


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dec(v):
    try:
        t = str(v).replace(",", "").replace('"', "").strip()
        if t == "":
            return None
        d = Decimal(t)
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def broker_code_ok(s) -> bool:
    t = str(s).strip()
    if not BROKER_RE.fullmatch(t):
        return False
    try:
        n = Decimal(t)
    except InvalidOperation:
        return False
    return n == n.to_integral_value() and 1 <= int(n) <= 999


def broker_norm(s):
    t = str(s).strip()
    if not t:
        return ""
    if broker_code_ok(t):
        return re.sub(r"\.0+$", "", t.split(".")[0])
    return t


def norm_contract_id(cid) -> str:
    cid = str(cid).strip()
    return re.sub(r"\.0+$", "", cid.split(".")[0] if "." in cid else cid)


def contract_prefix_date(cid: str) -> str:
    m = CID_RE.match(norm_contract_id(cid))
    return "-".join(m.groups()) if m else ""


def file_date_from_name(path: Path) -> str:
    m = re.search(r"(20\d{2})[-_](\d{2})[-_](\d{2})", path.name)
    if not m:
        return ""
    try:
        return datetime.strptime("-".join(m.groups()), "%Y-%m-%d").date().isoformat()
    except ValueError:
        return ""


def date_tokens(day: str):
    y, m, d = day.split("-")
    toks = {f"{y}_{m}_{d}", f"{y}-{m}-{d}", f"{y}{m}{d}", f"{y}/{m}/{d}",
            f"{y}.{m}.{d}", f"{d}-{m}-{y}", f"{d}/{m}/{y}", f"{d}.{m}.{y}",
            f"{m}-{d}-{y}", f"{m}/{d}/{y}", f"{m}.{d}.{y}"}
    return sorted(toks)


def read_text(path: Path):
    raw = path.read_bytes()
    return raw, raw.decode("utf-8-sig")


def parse_kaggle_floorsheet(path: Path, expected_date: str):
    out = {"path": str(path), "exists": path.is_file(), "expected_date": expected_date}
    if not path.is_file():
        out.update({"sha256": "", "bytes": 0, "header_ok": False,
                    "data_rows": 0, "short_rows": 0, "exceptions": {},
                    "aggregates": {}, "missing_fields": {}, "bad_rows": 0,
                    "symbols": [], "contract_ids": 0, "row_date_mismatches": 0,
                    "hash_column": {}})
        return out
    raw, text = read_text(path)
    out["sha256"] = sha256_bytes(raw)
    out["bytes"] = len(raw)
    rdr = csv.reader(io.StringIO(text))
    try:
        header = next(rdr)
    except StopIteration:
        header = []
    out["header"] = [h.strip() for h in header[:9]]
    out["header_ok"] = [h.strip().lower() for h in header[:9]] == HEADER_NORM
    exceptions = Counter()
    details = []
    data_rows = 0
    short_rows = 0
    row_date_bad = 0
    contract_ids = Counter()
    hash_vals = []
    agg = defaultdict(lambda: {
        "txn_count": 0, "qty": Decimal(0), "amt": Decimal(0),
        "contracts": set(), "buyers": set(), "sellers": set(),
        "rates": [], "order": [], "bad_rows": 0})
    missing = defaultdict(Counter)
    symbols = set()
    for i, row in enumerate(rdr, start=2):
        if len(row) < 9:
            short_rows += 1
            exceptions["SHORT_ROW"] += 1
            continue
        data_rows += 1
        sym = row[2].strip()
        cid_raw = row[1].strip()
        cid = norm_contract_id(cid_raw)
        buyer, seller = row[3].strip(), row[4].strip()
        qty_s, rate_s, amt_s = row[5], row[6], row[7]
        qty, rate, amt = dec(qty_s), dec(rate_s), dec(amt_s)
        row_date = row[8].strip()[:10]
        ex = []
        malformed = qty is None or rate is None or amt is None
        if malformed:
            ex.append("MALFORMED_NUMERIC")
        qty_int = qty is not None and qty == qty.to_integral_value() and qty > 0
        rate_ok = rate is not None and rate.is_finite() and rate > 0
        amt_ok = (not malformed and amt.is_finite()
                  and abs(amt - qty * rate) <= AMOUNT_TOL)
        if not malformed and not amt_ok:
            ex.append("AMOUNT_ARITHMETIC_MISMATCH")
        if not (qty_int and rate_ok):
            ex.append("NONPOSITIVE_OR_INVALID")
        pdate = contract_prefix_date(cid)
        if not pdate:
            ex.append("CONTRACT_ID_UNPARSEABLE")
        elif pdate != expected_date:
            ex.append("CONTRACT_ID_DATE_PREFIX_MISMATCH")
        if not (broker_code_ok(buyer) and broker_code_ok(seller)):
            ex.append("BROKER_CODE_SYNTAX_FAIL")
        if row_date and row_date != expected_date:
            ex.append("ROW_DATE_MISMATCH")
            row_date_bad += 1
        if cid:
            contract_ids[cid] += 1
        try:
            hash_vals.append(int(row[0].strip()))
        except Exception:
            hash_vals.append(None)
        if sym:
            symbols.add(sym)
            a = agg[sym]
            a["txn_count"] += 1
            if qty is not None and qty > 0:
                a["qty"] += qty
            if amt is not None and amt > 0:
                a["amt"] += amt
            if cid:
                a["contracts"].add(cid)
            bn, sn = broker_norm(buyer), broker_norm(seller)
            if bn:
                a["buyers"].add(bn)
            if sn:
                a["sellers"].add(sn)
            for field, rawv in (("contract", cid_raw), ("qty", qty_s),
                                ("rate", rate_s), ("amount", amt_s),
                                ("buyer", buyer), ("seller", seller)):
                if not str(rawv).strip():
                    missing[sym][field] += 1
            if rate is None or rate <= 0:
                a["bad_rows"] += 1
            else:
                a["rates"].append(rate)
                a["order"].append((cid, rate))
        for e in ex:
            exceptions[e] += 1
            if len(details) < 25:
                details.append({"row_number": i, "symbol": sym,
                                "contract_id": cid_raw, "exception": e})
    dup_extra = sum(v - 1 for v in contract_ids.values() if v > 1)
    if dup_extra:
        exceptions["CONTRACT_ID_DUPLICATE"] = dup_extra
    nums = [v for v in hash_vals if v is not None]
    strictly_inc = all(nums[i] is not None and nums[i + 1] is not None
                       and nums[i + 1] > nums[i]
                       for i in range(len(nums) - 1)) and len(nums) == len(hash_vals)
    out.update({
        "sha256": out["sha256"], "bytes": out["bytes"], "header_ok": out["header_ok"],
        "data_rows": data_rows, "short_rows": short_rows,
        "exceptions": dict(exceptions), "exception_details": details,
        "row_date_mismatches": row_date_bad,
        "duplicate_contract_extra": dup_extra,
        "contract_ids": len(contract_ids),
        "hash_column": {
            "strictly_increasing": strictly_inc,
            "unique": len(set(nums)) == len(nums),
            "min": min(nums) if nums else None,
            "max": max(nums) if nums else None,
            "gaps": (max(nums) - min(nums) + 1 - len(set(nums))) if nums else 0,
        },
        "symbols": sorted(symbols),
        "missing_fields": {s: dict(c) for s, c in missing.items()},
        "bad_rows": sum(a["bad_rows"] for a in agg.values()),
        "aggregates": {s: {
            "txn_count": a["txn_count"], "volume": a["qty"],
            "turnover": a["amt"], "unique_contracts": len(a["contracts"]),
            "unique_buyers": len(a["buyers"]), "unique_sellers": len(a["sellers"]),
            "first_rate": sorted(a["order"])[0][1] if a["order"] else None,
            "last_rate": sorted(a["order"])[-1][1] if a["order"] else None,
            "high": max(a["rates"]) if a["rates"] else None,
            "low": min(a["rates"]) if a["rates"] else None,
            "bad_rows": a["bad_rows"],
        } for s, a in agg.items()},
    })
    return out


def load_p267():
    rows = list(csv.DictReader(P267_CSV.open(newline="")))
    return rows


def load_manifest_maps():
    hist = {}
    for r in csv.DictReader(HIST_MANIFEST.open(newline="")):
        hist[r["path"]] = {"sha256": r["sha256"], "bytes": int(r["bytes"]),
                           "row_count": int(r["row_count"])}
    p131 = {}
    for r in csv.DictReader(P131_HASH.open(newline="")):
        p131[r["path"]] = {"sha256": r["sha256"], "data_rows": int(r["data_rows"]),
                           "schema_ok": r["schema_ok"].lower() == "true"}
    return hist, p131


def reconcile_p213(agg: dict, trade_date: str):
    p = P213_DIR / f"{trade_date}.csv"
    mismatches = []
    if not p.is_file():
        return {"match": False, "reason": "p213_file_missing", "mismatches": ["p213_file_missing"]}
    p213 = {r["symbol"]: r for r in csv.DictReader(p.open(newline=""))}
    raw_syms = set(agg)
    p213_syms = set(p213)
    for sym in sorted(raw_syms - p213_syms):
        mismatches.append({"symbol": sym, "field": "symbol_set", "issue": "missing_in_p213"})
    for sym in sorted(p213_syms - raw_syms):
        mismatches.append({"symbol": sym, "field": "symbol_set", "issue": "missing_in_raw"})
    fields = ["txn_count", "volume", "turnover", "unique_contracts",
              "unique_buyers", "unique_sellers", "first_rate", "high", "low", "last_rate"]
    for sym in sorted(raw_syms & p213_syms):
        a = agg[sym]
        pr = p213[sym]
        exp = {
            "txn_count": int(pr["txn_count"]),
            "volume": Decimal(pr["volume"]),
            "turnover": Decimal(pr["turnover"]),
            "unique_contracts": int(pr["unique_contracts"]),
            "unique_buyers": int(pr["unique_buyers"]),
            "unique_sellers": int(pr["unique_sellers"]),
            "first_rate": Decimal(pr["first_rate"]),
            "high": Decimal(pr["high"]),
            "low": Decimal(pr["low"]),
            "last_rate": Decimal(pr["last_rate"]),
        }
        got = {
            "txn_count": a["txn_count"], "volume": a["volume"],
            "turnover": a["turnover"], "unique_contracts": a["unique_contracts"],
            "unique_buyers": a["unique_buyers"], "unique_sellers": a["unique_sellers"],
            "first_rate": a["first_rate"], "high": a["high"],
            "low": a["low"], "last_rate": a["last_rate"],
        }
        for f in fields:
            gv, ev = got[f], exp[f]
            if gv is None:
                gv = Decimal(0) if f in ("volume", "turnover") else None
            if gv != ev:
                mismatches.append({"symbol": sym, "field": f,
                                   "raw": str(gv), "p213": str(ev)})
    return {"match": not mismatches, "symbol_count_raw": len(raw_syms),
            "symbol_count_p213": len(p213_syms),
            "transaction_rows": sum(a["txn_count"] for a in agg.values()),
            "share_volume": sum(a["volume"] for a in agg.values()),
            "mismatch_count": len(mismatches), "mismatches": mismatches[:50]}


def manifest_checks(rel: str, sha: str, nbytes: int, rows: int,
                    p267_row: dict, hist: dict, p131: dict):
    h = hist.get(rel, {})
    p = p131.get(rel, {})
    return {
        "p267_sha256_match": sha == p267_row.get("manifest_sha256", ""),
        "p267_bytes_match": nbytes == int(p267_row.get("manifest_bytes") or 0),
        "p267_rows_match": rows == int(p267_row.get("manifest_rows") or 0),
        "historical_manifest_sha256_match": sha == h.get("sha256", ""),
        "historical_manifest_bytes_match": nbytes == h.get("bytes", -1),
        "historical_manifest_rows_match": rows == h.get("row_count", -1),
        "p131_sha256_match": sha == p.get("sha256", ""),
        "p131_rows_match": rows == p.get("data_rows", -1),
        "p131_schema_ok": p.get("schema_ok", False),
    }


def verify_work_a(archive_root: Path, p267_rows, hist, p131):
    results = []
    for r in p267_rows:
        if r["disposition"] != "PARTIAL":
            continue
        day = r["trade_date"]
        rel = r["candidate_raw_path"]
        path = archive_root / rel
        parsed = parse_kaggle_floorsheet(path, day)
        checks = manifest_checks(rel, parsed.get("sha256", ""), parsed.get("bytes", 0),
                                 parsed.get("data_rows", 0), r, hist, p131)
        recon = reconcile_p213(parsed.get("aggregates", {}), day) if parsed.get("exists") else {"match": False}
        exceptions = parsed.get("exceptions", {})
        integrity_ok = (parsed.get("exists") and parsed.get("header_ok")
                        and all(v for k, v in checks.items() if k.endswith("match"))
                        and parsed.get("short_rows", 0) == 0
                        and parsed.get("row_date_mismatches", 0) == 0
                        and parsed.get("duplicate_contract_extra", 0) == 0)
        clean = integrity_ok and not exceptions and recon.get("match")
        if not parsed.get("exists"):
            disp, reason = "PARTIAL", "raw_file_missing_in_mounted_archive"
        elif not integrity_ok:
            disp, reason = "PARTIAL", "integrity_or_manifest_mismatch"
        elif exceptions:
            disp, reason = "PARTIAL", "known_contract_row_exceptions_preserved"
        elif not recon.get("match"):
            disp, reason = "PARTIAL", "p213_reconciliation_mismatch"
        else:
            disp, reason = "RECOVERED", "raw_bytes_schema_arithmetic_reconciliation_pass"
        results.append({
            "trade_date": day, "gap_category": r.get("gap_category", ""),
            "p267_disposition": r["disposition"], "p269_disposition": disp,
            "candidate_raw_path": rel, "resolved_path": str(path),
            "exists": parsed.get("exists", False),
            "sha256": parsed.get("sha256", ""), "bytes": parsed.get("bytes", 0),
            "row_count": parsed.get("data_rows", 0),
            "header_ok": parsed.get("header_ok", False),
            "manifest_checks": checks,
            "exception_counts": exceptions,
            "exception_details": parsed.get("exception_details", []),
            "duplicate_contract_extra": parsed.get("duplicate_contract_extra", 0),
            "hash_column": parsed.get("hash_column", {}),
            "symbol_count": len(parsed.get("symbols", [])),
            "share_volume": str(sum((a["volume"] for a in parsed.get("aggregates", {}).values()), Decimal(0))),
            "transaction_rows": sum(a["txn_count"] for a in parsed.get("aggregates", {}).values()),
            "p213_reconciliation": recon,
            "disposition_reason": reason,
            "admitted_records": 0,
        })
    return results


def iter_root_files(root: Path):
    if root.is_file():
        yield root
        return
    if not root.is_dir():
        raise FileNotFoundError(f"requested root unavailable: {root}")
    for p in root.rglob("*"):
        if p.is_file():
            yield p


def eligible_content_file(p: Path) -> bool:
    if p.suffix.lower() not in CONTENT_EXTS and not p.name.lower().endswith(".csv.gz"):
        return False
    try:
        return p.stat().st_size <= MAX_CONTENT_BYTES
    except OSError:
        return False


def file_bytes_for_search(p: Path):
    try:
        if p.name.lower().endswith(".gz"):
            with gzip.open(p, "rb") as f:
                return f.read(MAX_CONTENT_BYTES + 1)
        return p.read_bytes()
    except (OSError, EOFError) as exc:
        raise OSError(f"content read failed: {p}") from exc


def classify_candidate(path: Path, name: str):
    s = f"{path}|{name}".lower()
    has_nepse_data = any(part.lower() == "nepse_data" for part in path.parts)
    if "floorsheet" in s or has_nepse_data:
        return "FLOORSHEET_CSV"
    if path.suffix.lower() in {".csv", ".json", ".txt", ".tsv"}:
        return "TABULAR_NON_FLOORSHEET"
    return "OTHER"


def lineage_guess(path: Path, name: str):
    s = f"{path}|{name}".lower()
    for key, lin in [("kaggle", "merolagani_csv_candidate"),
                     ("nepse_data", "merolagani_csv_candidate"),
                     ("hf_floorsheet", "hf"), ("yonepse", "yonepse"),
                     ("mazinod13", "mazinod13"), ("samir", "samir"),
                     ("chukul", "chukul"), ("nepse_floorsheet_monthly", "socrateai_parquet_candidate"),
                     ("rajeevpaudel", "merolagani_csv_candidate")]:
        if key in s:
            return lin
    return "unresolved"


FLOORHEET_FIELDS = {"symbol", "buyer", "seller", "quantity", "rate", "amount"}
PROBE_MAX_BYTES = 8_000_000
PROBE_MAX_ROWS = 300_000
FIELD_ALIASES = {
    "stocksymbol": "symbol", "buyermemberid": "buyer",
    "sellermemberid": "seller", "contractquantity": "quantity",
    "contractrate": "rate", "contractamount": "amount",
    "transactionno": "contract", "transactno": "contract",
    "contractid": "contract", "contractno": "contract",
    "transactionid": "contract", "tradedate": "date",
    "businessdate": "date", "transactiondate": "date",
}


def normalize_header(value):
    key = re.sub(r"[^a-z0-9]", "", value.strip().lower())
    return FIELD_ALIASES.get(key, key)


def embedded_trade_date(row):
    """Use explicit unambiguous dates or the contract ID, never filenames."""
    value = row.get("date", "").strip()
    prefix = contract_prefix_date(row.get("contract", ""))
    def valid_date(text):
        try:
            return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
        except ValueError:
            return ""
    prefix = valid_date(prefix)
    if not value:
        return prefix
    if re.fullmatch(r"\d{4}[-/.]\d{2}[-/.]\d{2}(?:[ T].*)?", value):
        day = valid_date(re.sub(r"[/\.]", "-", value[:10]))
    elif re.fullmatch(r"\d{8}", value):
        day = valid_date(f"{value[:4]}-{value[4:6]}-{value[6:]}")
    else:
        # Ambiguous DMY/MDY dates require matching contract corroboration.
        parts = re.fullmatch(r"(\d{2})[-/.](\d{2})[-/.](\d{4})", value)
        if not parts:
            return ""
        a, b, y = parts.groups()
        options = {valid_date(f"{y}-{a}-{b}"), valid_date(f"{y}-{b}-{a}")} - {""}
        day = prefix if prefix in options else next(iter(options)) if len(options) == 1 else ""
    return day if day and (not prefix or prefix == day) else ""


def probe_candidate(path: Path, data: bytes = None):
    """Supplied data is already decompressed; count only complete parsed rows."""
    out = {"header": "", "data_rows": 0, "rows_truncated": False,
           "floorsheet_like": False, "candidate_role": "OTHER",
           "transaction_rows_by_date": {}, "unresolved_date_rows": 0}
    if data is None:
        opener = gzip.open if path.name.lower().endswith(".gz") else open
        with opener(path, "rb") as stream:
            data = stream.read(PROBE_MAX_BYTES + 1)
    if len(data) > PROBE_MAX_BYTES:
        out["rows_truncated"] = True
        data = data[:PROBE_MAX_BYTES]
        # Do not count a partially read trailing physical line.
        data = data.rsplit(b"\n", 1)[0] + b"\n" if b"\n" in data else b""
    if not data:
        return out
    try:
        rdr = csv.reader(io.StringIO(data.decode("utf-8-sig")), strict=True)
        header = next(rdr, [])
        hn = [normalize_header(h) for h in header]
        out["header"] = ",".join(h.strip() for h in header[:12])
        out["floorsheet_like"] = (FLOORHEET_FIELDS.issubset(hn) and
                                  ("contract" in hn or "floorsheet" in str(path).lower()))
        if out["floorsheet_like"] and len(set(hn)) != len(hn):
            raise ValueError(f"ambiguous normalized floorsheet header: {path}")
        counts = Counter()
        for values in rdr:
            if not any(values):
                continue
            if out["data_rows"] >= PROBE_MAX_ROWS:
                out["rows_truncated"] = True
                break
            out["data_rows"] += 1
            if out["floorsheet_like"]:
                row = dict(zip(hn, values)) if len(values) == len(hn) else {}
                day = embedded_trade_date(row)
                if day and all(row.get(key, "").strip() for key in FLOORHEET_FIELDS):
                    counts[day] += 1
                else:
                    out["unresolved_date_rows"] += 1
        out["transaction_rows_by_date"] = dict(counts)
        if out["floorsheet_like"]:
            out["candidate_role"] = ("FLOORSHEET_WITH_ROWS" if out["data_rows"]
                                     else "FLOORSHEET_HEADER_ONLY")
        elif {"open", "high", "low", "close"}.issubset(hn) or "sector" in hn:
            out["candidate_role"] = "OHLCV_OR_INDEX"
    except (UnicodeError, csv.Error) as exc:
        out["probe_error"] = str(exc)
        out["candidate_role"] = "UNPARSED_CANDIDATE"
        out["transaction_rows_by_date"] = {}
    return out


def load_calendar_status():
    status = {}
    if CALENDAR_EXT.is_file():
        for r in csv.DictReader(CALENDAR_EXT.open(newline="")):
            status[r["date"]] = {"calendar_status": r.get("calendar_status", ""),
                                 "extension_classification": r.get("extension_classification", ""),
                                 "hf_nepse_close": r.get("hf_nepse_close", ""),
                                 "source": "session_calendar_extension_2026-11-29.csv"}
    if CALENDAR_BASE.is_file():
        for r in csv.DictReader(CALENDAR_BASE.open(newline="")):
            status.setdefault(r["date"], {})
            status[r["date"]].update({
                "calendar_status_base": r.get("status", ""),
                "calendar_source_id": r.get("source_id", ""),
                "source": status[r["date"]].get("source", "") + "|pr469_baseline"})
    return status


def search_missing_dates(dates, roots, zips, content_roots):
    tokens = {d: [t.encode() for t in date_tokens(d)] for d in dates}
    file_hits = defaultdict(list)  # date -> list of dicts
    # filename search across all roots
    for root in roots:
        for p in iter_root_files(root):
            name = p.name.lower()
            for d in dates:
                if any(t.decode().lower() in name for t in tokens[d]):
                    file_hits[d].append({"path": p, "match": "filename", "bytes": None})
    # content search only on explicit content roots
    content_seen = set()
    for root in content_roots:
        for p in iter_root_files(root):
            if not eligible_content_file(p):
                continue
            data = file_bytes_for_search(p)
            if not data:
                continue
            for d in dates:
                if any(t in data for t in tokens[d]):
                    key = (str(p), d)
                    if key not in content_seen:
                        content_seen.add(key)
                        file_hits[d].append({"path": p, "match": "content", "bytes": data})
    # zip central directory search
    zip_hits = defaultdict(list)
    for zp in zips:
        zpath = Path(zp)
        if not zpath.is_file():
            raise FileNotFoundError(f"requested ZIP unavailable: {zpath}")
        try:
            with zipfile.ZipFile(zpath) as zf:
                for info in zf.infolist():
                    name = info.filename.lower()
                    for d in dates:
                        if any(t.decode().lower() in name for t in tokens[d]):
                            zip_hits[d].append({"zip": str(zpath), "entry": info.filename,
                                                "file_size": info.file_size,
                                                "compress_size": info.compress_size,
                                                "crc32": info.CRC})
        except zipfile.BadZipFile as exc:
            raise ValueError(f"invalid requested ZIP: {zpath}") from exc
    calendar = load_calendar_status()
    results = []
    for d in dates:
        cands = []
        seen = set()
        for h in file_hits.get(d, []):
            p = h["path"]
            key = str(p)
            if key in seen:
                continue
            seen.add(key)
            sha = sha256_file(p)
            probe = probe_candidate(p, h.get("bytes"))
            role = probe.get("candidate_role", "OTHER")
            cands.append({
                "candidate_path": str(p), "match": h["match"],
                "sha256": sha, "bytes": p.stat().st_size,
                "kind": role if role != "OTHER" else classify_candidate(p, p.name),
                "lineage": ("ohlcv_or_index_unverified" if role == "OHLCV_OR_INDEX"
                            else lineage_guess(p, p.name)),
                **probe,
            })
        for h in zip_hits.get(d, []):
            cands.append({
                "candidate_path": f"zip:{h['zip']}!{h['entry']}",
                "match": "zip_central_directory", "sha256": "",
                "bytes": h["file_size"], "kind": classify_candidate(Path(h["entry"]), h["entry"]),
                "lineage": lineage_guess(Path(h["zip"]), h["entry"]),
                "header": "", "data_rows": 0, "rows_truncated": False,
                "floorsheet_like": "floorsheet" in h["entry"].lower(),
                "candidate_role": "ZIP_ENTRY_UNVERIFIED",
                "zip": h["zip"], "entry": h["entry"],
                "compress_size": h["compress_size"], "crc32": h["crc32"],
            })
        floorsheet_rows = sum(c.get("transaction_rows_by_date", {}).get(d, 0) for c in cands
                              if c.get("floorsheet_like") and c.get("candidate_role") != "ZIP_ENTRY_UNVERIFIED")
        header_only = sum(1 for c in cands if c.get("candidate_role") == "FLOORSHEET_HEADER_ONLY")
        ohlcv_idx = sum(1 for c in cands if c.get("candidate_role") == "OHLCV_OR_INDEX")
        has_floorsheet_rows = any(c.get("candidate_role") in
                                  ("FLOORSHEET_WITH_ROWS", "ZIP_ENTRY_UNVERIFIED", "UNPARSED_CANDIDATE") for c in cands)
        cal = calendar.get(d, {})
        results.append({
            "trade_date": d, "gap_category": "FS_DATE_MISSING",
            "p267_disposition": "NOT_FOUND",
            "p269_disposition": ("CANDIDATE_FOUND_REVIEW" if (cands and (has_floorsheet_rows or header_only))
                                 else ("NOT_FOUND_IN_SEARCHED_SCOPE" if not cands
                                       else "NON_FLOORSHEET_CANDIDATES_ONLY")),
            "calendar_status": cal.get("calendar_status", ""),
            "calendar_status_base": cal.get("calendar_status_base", ""),
            "calendar_evidence": cal.get("source", ""),
            "candidate_count": len(cands),
            "floorsheet_transaction_rows_found": floorsheet_rows,
            "floorsheet_header_only_count": header_only,
            "ohlcv_or_index_candidate_count": ohlcv_idx,
            "candidates": cands,
            "disposition_reason": (
                "verified-open session; only header-only floorsheet placeholders and/or OHLCV/index files found — no transaction floorsheet rows recovered"
                if cands and floorsheet_rows == 0 and not has_floorsheet_rows else
                "candidate files require row-level review; not inferred from OHLCV"
                if cands else
                "no filename or content match in searched archive/mirrors/zips"),
            "admitted_records": 0,
        })
    return results


def workspace_id(archive_root: Path):
    raw = f"{archive_root}|{platform.node()}|{platform.platform()}".encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def run(archive_root: Path, roots, zips, content_roots, output_dir=None):
    if not archive_root.is_dir():
        raise FileNotFoundError(f"archive root unavailable: {archive_root}")
    if output_dir is None:
        raise ValueError("new --output-dir required; historical evidence is immutable")
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"output directory already exists: {output_dir}")
    p267_rows = load_p267()
    hist, p131 = load_manifest_maps()
    work_a = verify_work_a(archive_root, p267_rows, hist, p131)
    work_b = search_missing_dates(MISSING_DATES, roots, zips, content_roots)
    ledger = []
    sha_rows = []
    for r in work_a:
        ledger.append({
            "trade_date": r["trade_date"], "gap_category": r["gap_category"],
            "p267_disposition": r["p267_disposition"], "p269_disposition": r["p269_disposition"],
            "candidate_path": r["candidate_raw_path"], "sha256": r["sha256"],
            "bytes": r["bytes"], "row_count": r["row_count"],
            "symbol_count": r["symbol_count"], "share_volume": r["share_volume"],
            "transaction_rows": r["transaction_rows"],
            "checks_summary": "|".join(f"{k}={v}" for k, v in r["manifest_checks"].items()
                                       if not str(v).lower().startswith("false")),
            "exception_counts": json.dumps(r["exception_counts"], sort_keys=True),
            "p213_reconciliation_match": r["p213_reconciliation"].get("match"),
            "p213_mismatch_count": r["p213_reconciliation"].get("mismatch_count", 0),
            "disposition_reason": r["disposition_reason"],
            "admitted_records": 0,
        })
        sha_rows.append({"trade_date": r["trade_date"], "candidate_path": r["candidate_raw_path"],
                         "sha256": r["sha256"], "bytes": r["bytes"],
                         "manifest_sha256": next(x["manifest_sha256"] for x in p267_rows
                                                  if x["trade_date"] == r["trade_date"]),
                         "sha256_match": r["sha256"] == next(x["manifest_sha256"] for x in p267_rows
                                                             if x["trade_date"] == r["trade_date"]),
                         "admitted_records": 0})
    for r in work_b:
        ledger.append({
            "trade_date": r["trade_date"], "gap_category": r["gap_category"],
            "p267_disposition": r["p267_disposition"], "p269_disposition": r["p269_disposition"],
            "candidate_path": "|".join(c["candidate_path"] for c in r["candidates"]),
            "sha256": "|".join(c["sha256"] for c in r["candidates"]),
            "bytes": "|".join(str(c["bytes"]) for c in r["candidates"]),
            "row_count": "", "symbol_count": "", "share_volume": "", "transaction_rows": r["floorsheet_transaction_rows_found"],
            "checks_summary": (f"candidates={r['candidate_count']};"
                               f"floorsheet_rows={r['floorsheet_transaction_rows_found']};"
                               f"header_only={r['floorsheet_header_only_count']};"
                               f"ohlcv_index={r['ohlcv_or_index_candidate_count']};"
                               f"calendar={r.get('calendar_status','')}"),
            "exception_counts": "{}", "p213_reconciliation_match": "",
            "p213_mismatch_count": "", "disposition_reason": r["disposition_reason"],
            "admitted_records": 0,
        })
    ledger.sort(key=lambda r: r["trade_date"])
    cmd = " ".join(["python3", "tools/p269_raw_archive_verification.py"] + sys.argv[1:])
    report = {
        "artifact": "p269_raw_archive_verification_2015_2016",
        "generated_at": STAMP, "run_at": utcnow(),
        "command": cmd, "python_version": platform.python_version(),
        "platform": platform.platform(),
        "workspace": {"id": workspace_id(archive_root), "archive_root_exists": archive_root.is_dir()},
        "inputs": {
            "p267_csv_sha256": sha256_file(P267_CSV) if P267_CSV.is_file() else "",
            "p267_json_sha256": sha256_file(P267_JSON) if P267_JSON.is_file() else "",
            "p131_hash_manifest_sha256": sha256_file(P131_HASH) if P131_HASH.is_file() else "",
            "historical_manifest_sha256": sha256_file(HIST_MANIFEST) if HIST_MANIFEST.is_file() else "",
        },
        "search_scope": {
            "archive_root": str(archive_root),
            "filename_roots": [str(r) for r in roots],
            "content_scan_roots": [str(r) for r in content_roots],
            "zip_central_directories": [str(z) for z in zips],
            "date_patterns": {d: date_tokens(d) for d in MISSING_DATES},
        },
        "work_a": {"dates": work_a,
                   "totals": {"checked": len(work_a),
                              "recovered": sum(1 for r in work_a if r["p269_disposition"] == "RECOVERED"),
                              "partial": sum(1 for r in work_a if r["p269_disposition"] == "PARTIAL"),
                              "quarantine": sum(1 for r in work_a if r["p269_disposition"] == "QUARANTINE")}},
        "work_b": {"dates": work_b,
                   "totals": {"dates": len(work_b),
                              "candidate_found": sum(1 for r in work_b if r["candidate_count"]),
                              "not_found_in_scope": sum(1 for r in work_b if r["candidate_count"] == 0),
                              "floorsheet_transaction_rows": sum(r["floorsheet_transaction_rows_found"] for r in work_b),
                              "header_only_placeholders": sum(r["floorsheet_header_only_count"] for r in work_b),
                              "ohlcv_or_index_candidates": sum(r["ohlcv_or_index_candidate_count"] for r in work_b)}},
        "totals": {"dates_checked": len(work_a) + len(work_b),
                   "recovered": sum(1 for r in work_a if r["p269_disposition"] == "RECOVERED"),
                   "partial": sum(1 for r in work_a if r["p269_disposition"] == "PARTIAL"),
                   "not_found": sum(1 for r in work_b if r["candidate_count"] == 0),
                   "candidates_found": sum(r["candidate_count"] for r in work_b),
                   "floorsheet_transaction_rows_found": sum(r["floorsheet_transaction_rows_found"] for r in work_b),
                   "admitted_records": 0},
        "constraints": [
            "raw-byte integrity only; not exchange certification or session completeness",
            "P213 floorsheet-derived OHLCV agreement is same-source reconciliation, not independent corroboration",
            "missing files are not confirmed closed trading sessions",
            "no interpolation, synthetic rows, paid APIs, or canonical admission",
            "SAPDBL/SKDBL identity conflict remains unresolved",
        ],
        "admitted_records": 0, "production_activation": False,
    }
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / OUT_JSON.name).write_text(json.dumps(report, indent=1, default=str) + "\n")
    with (output_dir / LEDGER_CSV.name).open("x", newline="") as f:
        fields = ["trade_date", "gap_category", "p267_disposition", "p269_disposition",
                  "candidate_path", "sha256", "bytes", "row_count", "symbol_count",
                  "share_volume", "transaction_rows", "checks_summary", "exception_counts",
                  "p213_reconciliation_match", "p213_mismatch_count", "disposition_reason",
                  "admitted_records"]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader(); w.writerows(ledger)
    with (output_dir / SHA_CSV.name).open("x", newline="") as f:
        fields = ["trade_date", "candidate_path", "sha256", "bytes", "manifest_sha256",
                  "sha256_match", "admitted_records"]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader(); w.writerows(sha_rows)
    return report


def validate():
    d = json.loads(OUT_JSON.read_text())
    assert d["admitted_records"] == 0 and d["production_activation"] is False
    wa = d["work_a"]["dates"]
    wb = d["work_b"]["dates"]
    assert len(wa) == 6 and len(wb) == 7
    assert d["work_a"]["totals"]["checked"] == 6
    assert all(r["candidate_raw_path"] for r in wa)
    assert all(r["sha256"] and r["bytes"] > 0 for r in wa)
    assert all(r["p213_reconciliation"].get("match") for r in wa)
    assert len(wb) == 7
    assert all(r.get("calendar_status") == "VERIFIED_OPEN" for r in wb)
    assert all(r["floorsheet_transaction_rows_found"] == 0 for r in wb)
    assert d["totals"]["admitted_records"] == 0
    with LEDGER_CSV.open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 13 and {r["trade_date"] for r in rows} == set(MISSING_DATES) | {r["trade_date"] for r in wa}
    assert all(r["admitted_records"] == "0" for r in rows)
    return {"dates": 13, "work_a": len(wa), "work_b": len(wb),
            "recovered": d["work_a"]["totals"]["recovered"],
            "partial": d["work_a"]["totals"]["partial"],
            "not_found": d["work_b"]["totals"]["not_found_in_scope"],
            "floorsheet_transaction_rows_found": d["work_b"]["totals"]["floorsheet_transaction_rows"],
            "header_only_placeholders": d["work_b"]["totals"]["header_only_placeholders"],
            "admitted_records": 0}


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--archive-root", required=True)
    r.add_argument("--output-dir", required=True)
    r.add_argument("--root", action="append", default=[])
    r.add_argument("--zip", action="append", default=[])
    r.add_argument("--content-root", action="append", default=[])
    sub.add_parser("validate")
    args = ap.parse_args(argv)
    if args.cmd == "validate":
        print(json.dumps(validate(), sort_keys=True))
        return 0
    archive_root = Path(args.archive_root).expanduser().resolve()
    roots = [Path(x).expanduser().resolve() for x in args.root] or [archive_root / "data/staging"]
    content_roots = [Path(x).expanduser().resolve() for x in args.content_root]
    zips = [Path(x).expanduser().resolve() for x in args.zip]
    try:
        rep = run(archive_root, roots, zips, content_roots, args.output_dir)
    except (OSError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(rep["totals"], sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
