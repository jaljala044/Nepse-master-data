#!/usr/bin/env python3
"""P167 — security-master coverage acquisition.

Acquires permitted public security-identity reference data and
measures coverage against the 281-record canonical master. Read-only
over existing evidence; writes only new P167 artifacts. No canonical
admission, no lifecycle promotion, `admitted_records=0`.

Sources (all public, no credentials, no auth bypass):
  NEPSE  /api/nots/security            full security list (incl. D/S/I)
  NEPSE  /api/nots/security/{id}       per-security detail (non-A only)
  NEPSE  /api/nots/company/list        company registry (A/D/S status)
  NEPSE  /api/nots/security/classification  paginated classification
  CDSC   /isinscrip?page=N             ISIN & scrip registry (paginated)
  CDSC   /registeredcompany            registered-company table

Raw bytes, URLs, timestamps and SHA-256 are preserved for every fetch.
Extraction is deterministic; conflicts between sources are recorded,
never resolved by guessing.

Subcommands: fetch | extract | coverage | all
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

TOOL_VERSION = "p167.v1"
METHODOLOGY_VERSION = "p167.v1"

RAW_DIR = "evidence/p167_security_master_acquisition/raw"
MASTER_CSV = "evidence/security_identity_lifecycle_master_2026-11-29.csv"
CLASSIFICATION_JSON = ("evidence/pr469_baseline/"
                       "nepse_security_classification_parsed-"
                       "classification.json")

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"
NEPSE_BASE = "https://nepalstock.com.np"
CDSC_BASE = "https://cdsc.com.np"


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(Path(path).read_bytes())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ----------------------------------------------------------------- fetch -

def _nepse_client():
    from nepse_client import NepseClient
    return NepseClient(timeout=60.0)


def _nepse_raw_get(client, path: str):
    """Raw-byte GET through the nepse-client session (anonymous token
    flow handled internally). Returns (status, body_bytes)."""
    headers = client.getAuthorizationHeaders()
    url = client.get_full_url(api_url=path)
    resp = client.client.get(url, headers=headers)
    return resp.status_code, resp.content


def _curl_get(url: str):
    import subprocess
    out = subprocess.run(
        ["curl", "-sS", "-m", "30", "-A", USER_AGENT, url],
        capture_output=True)
    return out.returncode, out.stdout


def _save_raw(root: Path, source: str, name: str, url: str,
              status: int, body: bytes, manifest: list,
              extra: dict | None = None) -> dict:
    rel = f"{RAW_DIR}/{source}/{name}"
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    entry = {
        "source": source, "name": name, "url": url,
        "retrieved_at": _now(), "http_status": status,
        "bytes": len(body), "sha256": _sha256_bytes(body),
        "path": rel,
    }
    if extra:
        entry.update(extra)
    manifest.append(entry)
    return entry


def cmd_fetch(root: Path, delay: float = 0.4,
              details: bool = True) -> dict:
    root = Path(root)
    manifest_path = root / RAW_DIR / "fetch_manifest.json"
    manifest = []
    errors = []
    client = _nepse_client()

    # --- NEPSE endpoints ---
    nepse_gets = [
        ("security_all", "/api/nots/security"),
        ("security_non_delisted", "/api/nots/security?nonDelisted=true"),
        ("company_list", "/api/nots/company/list"),
    ]
    security_rows = []
    for name, path in nepse_gets:
        try:
            status, body = _nepse_raw_get(client, path)
            _save_raw(root, "nepse", f"{name}.json", NEPSE_BASE + path,
                      status, body, manifest,
                      {"endpoint": path})
            if status == 200:
                try:
                    data = json.loads(body)
                    if name.startswith("security"):
                        security_rows = data if isinstance(
                            data, list) else []
                except ValueError:
                    errors.append(f"{name}:unparseable_json")
            else:
                errors.append(f"{name}:http_{status}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}:fetch_error:{type(e).__name__}")
        time.sleep(delay)

    # paginated classification (size=100 if accepted, else 20)
    page = 0
    total_pages = None
    while True:
        path = (f"/api/nots/security/classification?page={page}"
                f"&size=100")
        try:
            status, body = _nepse_raw_get(client, path)
            _save_raw(root, "nepse",
                      f"classification_page_{page:03d}.json",
                      NEPSE_BASE + path, status, body, manifest,
                      {"endpoint": path, "page": page})
            if status != 200:
                errors.append(f"classification_p{page}:http_{status}")
                break
            try:
                data = json.loads(body)
            except ValueError:
                errors.append(f"classification_p{page}:unparseable")
                break
            rows = data.get("content") if isinstance(data, dict) \
                else data
            tp = data.get("totalPages") if isinstance(data, dict) \
                else None
            if tp is not None:
                total_pages = tp
            if not isinstance(rows, list) or not rows:
                break
            page += 1
            if total_pages and page >= total_pages:
                break
            if page > 60:
                errors.append("classification_pagination_runaway")
                break
        except Exception as e:  # noqa: BLE001
            errors.append(f"classification_p{page}:"
                          f"fetch_error:{type(e).__name__}")
            break
        time.sleep(delay)

    # per-security detail for non-active statuses only
    if details and security_rows:
        non_active = [r for r in security_rows
                      if str(r.get("activeStatus", "")).upper()
                      not in ("A", "")]
        for i, r in enumerate(non_active):
            sid = r.get("id")
            if sid is None:
                continue
            path = f"/api/nots/security/{sid}"
            try:
                status, body = _nepse_raw_get(client, path)
                _save_raw(root, "nepse",
                          f"security_detail_{sid}.json",
                          NEPSE_BASE + path, status, body, manifest,
                          {"endpoint": path, "security_id": sid,
                           "symbol": r.get("symbol"),
                           "active_status": r.get("activeStatus")})
                if status != 200:
                    errors.append(f"detail_{sid}:http_{status}")
            except Exception as e:  # noqa: BLE001
                errors.append(f"detail_{sid}:"
                              f"fetch_error:{type(e).__name__}")
            if (i + 1) % 25 == 0:
                print(f"  details {i+1}/{len(non_active)}",
                      file=sys.stderr)
            time.sleep(delay)

    # --- CDSC endpoints ---
    # discover page count from page 1 pagination links
    try:
        rc, body = _curl_get(f"{CDSC_BASE}/isinscrip")
        _save_raw(root, "cdsc", "isinscrip_page_001.html",
                  f"{CDSC_BASE}/isinscrip", 200 if rc == 0 else -1,
                  body, manifest, {"endpoint": "/isinscrip",
                                   "page": 1})
        pages = {int(m) for m in re.findall(
            r"isinscrip\?page=(\d+)", body.decode("utf-8", "replace"))}
        max_page = max(pages) if pages else 1
    except Exception as e:  # noqa: BLE001
        errors.append(f"isinscrip_discover:{type(e).__name__}")
        max_page = 1
    for p in range(2, max_page + 1):
        url = f"{CDSC_BASE}/isinscrip?page={p}"
        rc, body = _curl_get(url)
        _save_raw(root, "cdsc", f"isinscrip_page_{p:03d}.html",
                  url, 200 if rc == 0 else -1, body, manifest,
                  {"endpoint": "/isinscrip", "page": p})
        time.sleep(delay)
    rc, body = _curl_get(f"{CDSC_BASE}/registeredcompany")
    _save_raw(root, "cdsc", "registeredcompany.html",
              f"{CDSC_BASE}/registeredcompany",
              200 if rc == 0 else -1, body, manifest,
              {"endpoint": "/registeredcompany"})

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps({
        "artifact": "p167_fetch_manifest",
        "generated_at": _now(),
        "tool_version": TOOL_VERSION,
        "delay_seconds": delay,
        "captures": manifest,
        "errors": errors,
        "captures_total": len(manifest),
        "admitted_records": 0,
    }, indent=1, sort_keys=True) + "\n")
    return {"captures": len(manifest), "errors": errors,
            "manifest": str(manifest_path)}


# ---------------------------------------------------------------- extract -

class _TableParser(HTMLParser):
    """Extract rows of cells from the first <table> in an HTML page."""

    def __init__(self):
        super().__init__()
        self.in_table = False
        self.table_depth = 0
        self.rows = []
        self.cur_row = None
        self.cur_cell = None
        self.done = False

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        if tag == "table" and not self.in_table:
            self.in_table = True
            self.table_depth = 1
            return
        if self.in_table:
            if tag == "table":
                self.table_depth += 1
            elif tag == "tr":
                self.cur_row = []
            elif tag in ("td", "th") and self.cur_row is not None:
                self.cur_cell = []

    def handle_endtag(self, tag):
        if self.done or not self.in_table:
            return
        if tag == "table":
            self.table_depth -= 1
            if self.table_depth == 0:
                self.in_table = False
                self.done = True
        elif tag == "tr" and self.cur_row is not None:
            self.rows.append(self.cur_row)
            self.cur_row = None
        elif tag in ("td", "th") and self.cur_cell is not None:
            self.cur_row.append("".join(self.cur_cell).strip())
            self.cur_cell = None

    def handle_data(self, data):
        if self.cur_cell is not None:
            self.cur_cell.append(data)


def _cdsc_isinscrip_rows(html_path: Path):
    p = _TableParser()
    p.feed(html_path.read_text(errors="replace"))
    out = []
    for row in p.rows:
        if len(row) >= 4 and row[0].strip().isdigit():
            out.append({
                "s_n": int(row[0]),
                "description": row[1],
                "scrip": row[2],
                "isin": row[3],
                "isin_type": row[4] if len(row) > 4 else "",
                "issued_capital": row[5] if len(row) > 5 else "",
                "listed_capital": row[6] if len(row) > 6 else "",
                "rta_name": row[7] if len(row) > 7 else "",
            })
    return out


def _iter_raw(root: Path, source: str, pattern: str):
    d = root / RAW_DIR / source
    if not d.exists():
        return
    for p in sorted(d.glob(pattern)):
        yield p


def _load_json_bytes(path: Path):
    return json.loads(path.read_bytes())


def build_extract(root: Path) -> dict:
    root = Path(root)
    records = {}   # symbol -> merged candidate
    conflicts = []
    sources_seen = set()

    def _rec(symbol):
        symbol = (symbol or "").strip().upper()
        if not symbol:
            return None
        return records.setdefault(symbol, {
            "symbol": symbol, "sources": {}, "fields": {},
            "conflicts": []})

    def _set(rec, field, value, source):
        if value in (None, ""):
            return
        prev = rec["fields"].get(field)
        src = rec["fields"].get(field + "__src")
        if prev is not None and prev != value:
            rec["conflicts"].append(
                {"field": field, "values": [prev, value],
                 "sources": [src, source]})
            conflicts.append({"symbol": rec["symbol"], "field": field,
                              "a": prev, "b": value})
            return  # keep first; conflict recorded
        rec["fields"][field] = value
        rec["fields"][field + "__src"] = source

    # NEPSE security list (all statuses)
    for p in _iter_raw(root, "nepse", "security_all.json"):
        sources_seen.add("nepse_security_list")
        for r in _load_json_bytes(p):
            rec = _rec(r.get("symbol"))
            if not rec:
                continue
            rec["sources"]["nepse_security_list"] = True
            _set(rec, "security_id", r.get("id"), "nepse_security_list")
            _set(rec, "security_name", r.get("securityName"),
                 "nepse_security_list")
            _set(rec, "active_status", r.get("activeStatus"),
                 "nepse_security_list")
            _set(rec, "name", r.get("name"), "nepse_security_list")

    # NEPSE security details (non-active)
    for p in _iter_raw(root, "nepse", "security_detail_*.json"):
        sources_seen.add("nepse_security_detail")
        try:
            d = _load_json_bytes(p)
        except ValueError:
            continue
        sd = d.get("securityData") or {}
        rec = _rec(sd.get("symbol"))
        if not rec:
            continue
        rec["sources"]["nepse_security_detail"] = True
        _set(rec, "sector", sd.get("sector"), "nepse_security_detail")
        _set(rec, "permitted_to_trade", sd.get("permittedToTrade"),
             "nepse_security_detail")
        _set(rec, "email", sd.get("email"), "nepse_security_detail")

    # NEPSE company list
    for p in _iter_raw(root, "nepse", "company_list.json"):
        sources_seen.add("nepse_company_list")
        for r in _load_json_bytes(p):
            rec = _rec(r.get("symbol"))
            if not rec:
                continue
            rec["sources"]["nepse_company_list"] = True
            _set(rec, "company_name", r.get("companyName"),
                 "nepse_company_list")
            _set(rec, "company_status", r.get("status"),
                 "nepse_company_list")
            _set(rec, "sector_name", r.get("sectorName"),
                 "nepse_company_list")
            _set(rec, "regulatory_body", r.get("regulatoryBody"),
                 "nepse_company_list")

    # NEPSE classification pages (rich fields for active securities)
    for p in _iter_raw(root, "nepse", "classification_page_*.json"):
        sources_seen.add("nepse_classification")
        try:
            d = _load_json_bytes(p)
        except ValueError:
            continue
        rows = d.get("content") if isinstance(d, dict) else d
        if not isinstance(rows, list):
            continue
        for r in rows:
            rec = _rec(r.get("symbol"))
            if not rec:
                continue
            rec["sources"]["nepse_classification"] = True
            _set(rec, "isin", r.get("isin"), "nepse_classification")
            _set(rec, "listing_date", r.get("listingDate"),
                 "nepse_classification")
            _set(rec, "trading_start_date",
                 str(r.get("tradingStartDate") or "")[:10],
                 "nepse_classification")
            _set(rec, "instrument_type",
                 (r.get("instrumentType") or {}).get("code")
                 if isinstance(r.get("instrumentType"), dict)
                 else r.get("instrumentType"), "nepse_classification")
            _set(rec, "permitted_to_trade", r.get("permittedToTrade"),
                 "nepse_classification")
            _set(rec, "security_id", r.get("id"), "nepse_classification")

    # CDSC ISIN & scrip registry
    for p in _iter_raw(root, "cdsc", "isinscrip_page_*.html"):
        sources_seen.add("cdsc_isinscrip")
        for row in _cdsc_isinscrip_rows(p):
            rec = _rec(row["scrip"])
            if not rec:
                continue
            rec["sources"]["cdsc_isinscrip"] = True
            _set(rec, "isin", row["isin"], "cdsc_isinscrip")
            _set(rec, "isin_type", row["isin_type"], "cdsc_isinscrip")
            _set(rec, "rta_name", row["rta_name"], "cdsc_isinscrip")
            _set(rec, "cdsc_description", row["description"],
                 "cdsc_isinscrip")

    # canonical master for cross-check
    master = {}
    import csv
    with open(root / MASTER_CSV, newline="") as fh:
        for r in csv.DictReader(fh):
            master[r["symbol"]] = r

    out_records = []
    for sym, rec in sorted(records.items()):
        f = {k: v for k, v in rec["fields"].items()
             if not k.endswith("__src")}
        m = master.get(sym)
        out_records.append({
            "symbol": sym,
            "in_canonical_master": bool(m),
            "master_isin": (m or {}).get("isin", ""),
            "master_active_status": (m or {}).get("active_status", ""),
            "fields": f,
            "field_sources": {k[:-5]: v for k, v in
                              rec["fields"].items()
                              if k.endswith("__src")},
            "sources": sorted(rec["sources"]),
            "conflicts": rec["conflicts"],
        })

    isin_mismatches = []
    for r in out_records:
        m_isin = r["master_isin"]
        if not m_isin:
            continue
        if r["fields"].get("isin") and \
                r["fields"]["isin"] != m_isin:
            isin_mismatches.append(r)
            continue
        for c in r["conflicts"]:
            if c["field"] == "isin" and m_isin not in c["values"]:
                isin_mismatches.append(r)
                break
            if c["field"] == "isin" and \
                    any(v != m_isin for v in c["values"]):
                isin_mismatches.append(r)
                break

    return {
        "extract_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "sources_seen": sorted(sources_seen),
        "symbols_total": len(out_records),
        "symbols_in_master": sum(1 for r in out_records
                                 if r["in_canonical_master"]),
        "symbols_new_vs_master": sum(1 for r in out_records
                                     if not r["in_canonical_master"]),
        "isin_conflicts_vs_master": isin_mismatches,
        "field_conflicts": conflicts,
        "records": out_records,
        "admitted_records": 0,
    }


# --------------------------------------------------------------- coverage -

def build_coverage(root: Path, extract: dict) -> dict:
    root = Path(root)
    import csv
    master_rows = list(csv.DictReader(open(root / MASTER_CSV)))
    master_syms = {r["symbol"] for r in master_rows}
    cls = _load_json(root / CLASSIFICATION_JSON) \
        if (root / CLASSIFICATION_JSON).exists() else []
    cls_syms = {r["symbol"] for r in cls}

    by_status = {}
    for r in extract["records"]:
        st = r["fields"].get("active_status") or "UNKNOWN"
        by_status.setdefault(st, {"total": 0, "in_master": 0,
                                  "with_isin": 0})
        by_status[st]["total"] += 1
        by_status[st]["in_master"] += int(r["in_canonical_master"])
        by_status[st]["with_isin"] += int(bool(r["fields"].get("isin")))

    new_records = [r for r in extract["records"]
                   if not r["in_canonical_master"]]
    new_with_isin = [r for r in new_records if r["fields"].get("isin")]
    observed_only = [r["symbol"] for r in extract["records"]
                     if r["symbol"] not in master_syms
                     and r["symbol"] not in cls_syms]

    return {
        "coverage_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "canonical_master_records": len(master_rows),
        "classification_records": len(cls),
        "acquired_universe_records": extract["symbols_total"],
        "new_records_vs_master": len(new_records),
        "new_records_with_isin": len(new_with_isin),
        "observed_symbols_not_in_master_or_classification":
            observed_only,
        "by_active_status": by_status,
        "isin_coverage": {
            "master_isin_records": sum(1 for r in master_rows
                                       if r.get("isin")),
            "acquired_records_with_isin": sum(
                1 for r in extract["records"]
                if r["fields"].get("isin")),
            "cdsc_isinscrip_symbols": sum(
                1 for r in extract["records"]
                if "cdsc_isinscrip" in r["sources"]),
        },
        "field_conflicts": len(extract["field_conflicts"]),
        "isin_conflicts_vs_master":
            len(extract["isin_conflicts_vs_master"]),
        "notes": [
            "NEPSE security list includes D(delisted)/S(suspended)/I "
            "statuses absent from the 281 active-equity master.",
            "CDSC ISIN registry may cover delisted scrips; symbol->ISIN "
            "conflicts are recorded, not resolved.",
            "No listing/trading dates exist for non-active securities "
            "in acquired sources — effective dates remain unknown.",
            "Historical symbol continuity requires Agent-4 corporate-"
            "action evidence; not inferred here.",
        ],
        "admitted_records": 0,
    }


# ---------------------------------------------------------------- handoffs -

def build_handoffs(root: Path, extract: dict,
                   coverage: dict) -> dict:
    """Machine-readable security-reference handoffs (T09/T10).

    Agent 1: eligible stock identity references for historical OHLCV
             acquisition — active listed equities with verified ISIN.
    Agent 6: eligible identity references for sector classification.
    Agent 8: versioned security-master release CANDIDATES — new
             symbols are candidates only, never admissions.
    Unsupported historical mappings stay restricted.
    """
    records = extract["records"]
    elig_ohlcv, elig_sector, candidates8 = [], [], []
    for r in records:
        f = r["fields"]
        isin = f.get("isin") or ""
        status = f.get("active_status") or ""
        itype = f.get("instrument_type") or ""
        base = {
            "symbol": r["symbol"],
            "isin": isin or None,
            "active_status": status or None,
            "instrument_type": itype or None,
            "sources": r["sources"],
            "in_canonical_master": r["in_canonical_master"],
            "listing_date": f.get("listing_date"),
            "trading_start_date": f.get("trading_start_date"),
        }
        # equity-only heuristic: classification instrumentType EQ or
        # company list Equity; ISIN required for OHLCV identity binding
        is_equity = itype in ("EQ", "Equity", "equity", "") or \
            "EQUITY" in str(f.get("cdsc_description", "")).upper() or \
            "SHARE" in str(f.get("cdsc_description", "")).upper()
        if status == "A" and isin and is_equity:
            elig_ohlcv.append({**base, "eligibility":
                               "active_equity_with_isin"})
            elig_sector.append({**base, "sector":
                                f.get("sector_name") or
                                f.get("sector"),
                                "eligibility": "active_with_identity"})
        if not r["in_canonical_master"] and isin:
            candidates8.append({
                **base,
                "candidate_status": "PENDING_INDEPENDENT_REVIEW",
                "restrictions": [
                    "no_historical_isin_continuity_claim",
                    "no_retrospective_identity_assignment",
                    "effective_date_unknown",
                    "candidate_only_not_admitted"],
            })
    return {
        "handoffs_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "agent1_ohlcv_identity_refs": {
            "count": len(elig_ohlcv), "records": elig_ohlcv,
            "note": "Active equities with ISIN only; delisted/suspended "
                    "excluded pending lifecycle evidence."},
        "agent6_sector_identity_refs": {
            "count": len(elig_sector), "records": elig_sector,
            "note": "Active securities with identity fields; sector "
                    "name where source-provided."},
        "agent8_release_candidates": {
            "count": len(candidates8), "records": candidates8,
            "note": "Versioned candidates bound to raw-capture SHA-256s "
                    "in fetch_manifest.json; PENDING_INDEPENDENT_REVIEW; "
                    "no signatures, no admission."},
        "coverage_summary": {
            "universe": coverage["acquired_universe_records"],
            "new_vs_master": coverage["new_records_vs_master"],
            "by_active_status": coverage["by_active_status"],
        },
        "admitted_records": 0,
    }


def _load_json(path: Path):
    return json.loads(Path(path).read_text())


def _write(out: Path, name: str, obj) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(json.dumps(obj, indent=1, sort_keys=True)
                            + "\n")


def run_all(root: Path, stamp: str, out_dir: Path,
            fetch: bool = True, delay: float = 0.4) -> dict:
    root = Path(root)
    if fetch:
        f = cmd_fetch(root, delay=delay)
    else:
        f = {"captures": "skipped", "errors": []}
    extract = build_extract(root)
    coverage = build_coverage(root, extract)
    handoffs = build_handoffs(root, extract, coverage)
    suffix = f"_{stamp}"
    _write(out_dir, f"p167_security_reference_handoffs{suffix}.json",
           handoffs)
    _write(out_dir, "p167_security_reference_handoffs.json", handoffs)
    _write(out_dir, f"p167_security_master_extract{suffix}.json",
           extract)
    _write(out_dir, "p167_security_master_extract.json", extract)
    _write(out_dir, f"p167_security_master_coverage{suffix}.json",
           coverage)
    _write(out_dir, "p167_security_master_coverage.json", coverage)
    # CSV of new-vs-master candidates for downstream consumers
    import csv
    rows = [r for r in extract["records"]
            if not r["in_canonical_master"]]
    fields = sorted({k for r in rows for k in r["fields"]})
    with open(out_dir / f"p167_new_security_candidates{suffix}.csv",
              "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["symbol"] + fields +
                           ["sources", "conflicts"])
        w.writeheader()
        for r in rows:
            w.writerow({"symbol": r["symbol"],
                        **{k: r["fields"].get(k, "") for k in fields},
                        "sources": ";".join(r["sources"]),
                        "conflicts": json.dumps(r["conflicts"])})
    return {"stamp": stamp, "fetch": f,
            "symbols_total": extract["symbols_total"],
            "new_vs_master": extract["symbols_new_vs_master"],
            "new_with_isin": coverage["new_records_with_isin"],
            "admitted_records": 0}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("fetch", "extract", "coverage", "all"):
        sp = sub.add_parser(name)
        sp.add_argument("--root", default=".")
        sp.add_argument("--stamp", default=None)
        sp.add_argument("--out-dir", default="evidence")
        sp.add_argument("--delay", type=float, default=0.4)
        sp.add_argument("--no-details", action="store_true")
        sp.add_argument("--no-fetch", action="store_true")
    args = ap.parse_args()
    root = Path(args.root)
    stamp = args.stamp or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d")
    if args.cmd == "fetch":
        print(json.dumps(cmd_fetch(root, delay=args.delay,
                                   details=not args.no_details),
                         indent=1)[:3000])
        return 0
    if args.cmd == "all":
        print(json.dumps(run_all(root, stamp, Path(args.out_dir),
                                 fetch=not args.no_fetch,
                                 delay=args.delay), indent=1))
        return 0
    if args.cmd == "extract":
        obj = build_extract(root)
        name = "p167_security_master_extract"
    else:
        e = build_extract(root)
        obj = build_coverage(root, e)
        name = "p167_security_master_coverage"
    _write(Path(args.out_dir), f"{name}_{stamp}.json", obj)
    print(json.dumps({"written": f"{name}_{stamp}.json",
                      "admitted_records": 0}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
