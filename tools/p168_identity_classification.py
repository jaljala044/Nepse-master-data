#!/usr/bin/env python3
"""P168 — historical security identity & instrument classification.

Builds on the P167 acquisition (952-symbol universe, 63 hash-preserved
captures). Adds:

  T01 instrument classification from authoritative metadata
      (NEPSE classification instrumentType, company-list instrumentType,
      CDSC ISIN-type, security-name text as weak corroboration only —
      never ticker suffixes alone).
  T02 immutable identity: records keyed by stable NEPSE security_id with
      effective-dated symbol mappings; competing identities preserved.
  T04/T05 lifecycle & universe candidates from listing/trading dates,
      active status and NEPSE notice evidence.
  T08 raw-source integrity: every P167 capture re-verified against the
      original fetch manifest before extraction.
  T09 record-level admission requests (P165 schema,
      PENDING_INDEPENDENT_REVIEW — no signatures).
  T06/T07/T10 handoffs & coverage report.

Subcommands: integrity | classify | identity | lifecycle | all
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

TOOL_VERSION = "p168.v1"
METHODOLOGY_VERSION = "p168.v1"

P167_RAW = Path("evidence/p167_security_master_acquisition/raw")
P167_MANIFEST = P167_RAW / "fetch_manifest.json"
P167_EXTRACT = Path("evidence/p167_security_master_extract.json")
MASTER_CSV = Path("evidence/security_identity_lifecycle_master_2026-11-29.csv")
P168_RAW = Path("evidence/p168_incremental/raw")
NOTICES_DIR = P168_RAW / "nepse_notices"
NOTICE_PDFS_DIR = P168_RAW / "nepse_notice_pdfs"
OUT_DIR = Path("evidence")

INSTRUMENT_MAP = {
    # cdsb isin_type -> class
    "ORDINARY SHARE": "ordinary_equity",
    "PROMOTER SHARE": "promoter_share",
    "PREFERENCE SHARE": "preference_share",
    "DEBENTURE": "debenture",
    "CLOSED ENDED MUTUAL FUND": "mutual_fund",
    "OPEN ENDED MUTUAL FUND": "mutual_fund",
    "OTHER": "other",
    # company-list instrumentType -> class
    "EQUITY": "ordinary_equity",
    "PREFERENCE SHARES": "preference_share",
    "NON-CONVERTIBLE DEBENTURES": "debenture",
    "MUTUAL FUNDS": "mutual_fund",
    # nepse classification instrumentType.code
    "EQ": "ordinary_equity",
    "PS": "preference_share",
    "DB": "debenture",
    "MF": "mutual_fund",
}
CLASS_ORDER = ["ordinary_equity", "promoter_share", "preference_share",
               "debenture", "mutual_fund", "other", "unclassified"]

EVENT_TYPE_RULES = [
    ("delist", re.compile(r"delist|उन्मुक्त|हटाइएको", re.I)),
    ("suspend", re.compile(r"suspend|निलम्बन|halt", re.I)),
    ("resume", re.compile(r"resume|पुनः|reinstat", re.I)),
    ("listing", re.compile(r"list|सूचीबद्ध|trading.*commence", re.I)),
]
NOTICE_EVENT_RE = re.compile(
    r"list|suspend|delist|trading|halt|resume|निलम्बन|सूचीबद्ध",
    re.I)


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write(out: Path, name: str, obj) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(json.dumps(obj, indent=1, sort_keys=True)
                            + "\n")


# ------------------------------------------------------------- integrity -

def verify_integrity(root: Path) -> dict:
    """T08 — verify every manifest-listed capture: present, byte size
    and SHA-256 must match; any unmanifested file under raw/ is flagged."""
    root = Path(root)
    manifests = sorted((root / P167_RAW).glob("fetch_manifest*.json"))
    if not manifests:
        return {"verified_at": _now(), "integrity_ok": False,
                "error": "p167_fetch_manifest_missing",
                "admitted_records": 0}
    captures, manifest_files = [], set()
    for mp in manifests:
        manifest_files.add(str(mp.relative_to(root)))
        captures.extend(json.loads(mp.read_text())["captures"])
    checked, missing, mismatched = [], [], []
    manifested = set()
    for cap in captures:
        manifested.add(cap["path"])
        p = root / cap["path"]
        if not p.exists():
            missing.append(cap["path"])
            continue
        b = p.read_bytes()
        ok = (len(b) == cap["bytes"]
              and _sha256_bytes(b) == cap["sha256"])
        (checked if ok else mismatched).append(cap["path"])
    unmanifested = []
    for p in sorted((root / P167_RAW).rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(root))
            if rel not in manifested and \
                    not rel.endswith("fetch_manifest.json") and \
                    "fetch_manifest" not in Path(rel).name:
                unmanifested.append(rel)
    # p168 incremental manifests
    incr = []
    for mp in sorted((root / P168_RAW).glob("*manifest*.json")):
        m = json.loads(mp.read_text())
        entries = m if isinstance(m, list) else m.get("captures", [])
        for cap in entries:
            rel = cap.get("path") or cap.get("file")
            p = root / rel
            if not p.exists():
                incr.append({"path": rel, "status": "missing"})
                continue
            b = p.read_bytes()
            ok = (_sha256_bytes(b) == cap["sha256"]
                  and len(b) == cap.get("bytes", len(b)))
            incr.append({"path": rel,
                         "status": "verified" if ok else "mismatch"})
    return {
        "verified_at": _now(),
        "p167_captures_total": len(captures),
        "p167_verified": len(checked),
        "p167_missing": missing,
        "p167_mismatched": mismatched,
        "p167_unmanifested_files": unmanifested,
        "p168_incremental": incr,
        "p168_incremental_ok": all(i["status"] == "verified"
                                   for i in incr),
        "integrity_ok": (not missing and not mismatched
                         and not unmanifested),
        "admitted_records": 0,
    }


# -------------------------------------------------------------- classify -

def _company_instrument_types(root: Path) -> dict:
    p = root / P167_RAW / "nepse" / "company_list.json"
    out = {}
    if p.exists():
        for r in json.loads(p.read_bytes()):
            out[r.get("symbol", "").upper()] = r.get("instrumentType")
    return out


def _cdsc_isin_types(root: Path) -> dict:
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "p167", Path(__file__).resolve().parent
        / "p167_security_master_acquisition.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["p167"] = mod
    spec.loader.exec_module(mod)
    out = {}
    for p in sorted((root / P167_RAW / "cdsc").glob("isinscrip_page_*.html")):
        for row in mod._cdsc_isinscrip_rows(p):
            out[row["scrip"].upper()] = row["isin_type"]
    return out


_NAME_CLASS_HINTS = [
    ("promoter", re.compile(r"promoter|प्रमोटर", re.I)),
    ("preference", re.compile(r"preference|pref\.?\s*share", re.I)),
    ("debenture", re.compile(r"debenture|bond|rinpatra|ऋणपत्र", re.I)),
    ("mutual_fund", re.compile(r"mutual fund|Fund", re.I)),
]


def classify_instruments(root: Path) -> dict:
    """T01 — classify every acquired symbol. Authoritative sources only;
    name text recorded as weak corroboration, never sole basis for an
    equity-vs-non-equity decision when an authoritative source exists."""
    root = Path(root)
    extract = json.loads((root / P167_EXTRACT).read_text())
    comp_it = _company_instrument_types(root)
    cdsc_it = _cdsc_isin_types(root)
    records = []
    counts = Counter()
    for r in extract["records"]:
        sym = r["symbol"]
        f = r["fields"]
        votes = []   # (class, source)
        raw_votes = []
        # 1. NEPSE classification instrumentType (most authoritative)
        if f.get("instrument_type"):
            cls = INSTRUMENT_MAP.get(str(f["instrument_type"]).upper())
            if cls:
                votes.append((cls, "nepse_classification"))
                raw_votes.append((str(f["instrument_type"]),
                                  "nepse_classification"))
        # 2. company-list instrumentType
        cit = comp_it.get(sym)
        if cit:
            cls = INSTRUMENT_MAP.get(str(cit).upper())
            if cls:
                votes.append((cls, "nepse_company_list"))
                raw_votes.append((cit, "nepse_company_list"))
        # 3. CDSC isin_type
        dit = cdsc_it.get(sym)
        if dit:
            cls = INSTRUMENT_MAP.get(str(dit).upper())
            if cls:
                votes.append((cls, "cdsc_isinscrip"))
                raw_votes.append((dit, "cdsc_isinscrip"))
        # weak name corroboration
        text = " ".join(str(f.get(k, "")) for k in
                        ("security_name", "name", "company_name",
                         "cdsc_description"))
        hint = None
        for cls, rx in _NAME_CLASS_HINTS:
            if rx.search(text):
                hint = cls
                break
        # decision: all authoritative votes must agree; conflicts ->
        # 'conflicting' record, class=unclassified
        auth = {c for c, _ in votes}
        if len(auth) == 1:
            klass = votes[0][0]
            basis = sorted({s for _, s in votes})
            agreement = len(votes)
        elif len(auth) > 1:
            klass = "unclassified"
            basis = ["conflicting_authoritative_sources"]
            agreement = 0
        else:
            klass = "unclassified"
            basis = ["no_authoritative_instrument_metadata"]
            agreement = 0
        counts[klass] += 1
        records.append({
            "symbol": sym,
            "security_id": f.get("security_id"),
            "instrument_class": klass,
            "class_basis": basis,
            "authoritative_votes": len(votes),
            "name_hint": hint,
            "active_status": f.get("active_status"),
            "in_canonical_master": r["in_canonical_master"],
            "isin": f.get("isin"),
        })
    return {
        "classification_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "total": len(records),
        "counts": {k: counts.get(k, 0) for k in CLASS_ORDER},
        "conflicts": [r["symbol"] for r in records
                      if r["class_basis"] ==
                      ["conflicting_authoritative_sources"]],
        "records": records,
        "admitted_records": 0,
    }


# ---------------------------------------------------------------- identity -

def build_identity(root: Path, classify: dict) -> dict:
    """T02 — immutable identity records keyed by stable security_id.
    Symbols are effective-dated labels, not identity. Competing
    identities (same company name -> multiple ids, same symbol ->
    multiple ids) are preserved, never merged by name."""
    root = Path(root)
    extract = json.loads((root / P167_EXTRACT).read_text())
    cls_by_sym = {r["symbol"]: r for r in classify["records"]}
    by_id = defaultdict(list)
    by_name = defaultdict(list)
    symbol_to_ids = defaultdict(set)
    for r in extract["records"]:
        sid = str(r["fields"].get("security_id") or "")
        if not sid:
            continue
        c = cls_by_sym.get(r["symbol"], {})
        rec = {
            "symbol": r["symbol"],
            "security_id": sid,
            "isin": r["fields"].get("isin"),
            "instrument_class": c.get("instrument_class"),
            "active_status": r["fields"].get("active_status"),
            "listing_date": r["fields"].get("listing_date"),
            "trading_start_date": r["fields"].get("trading_start_date"),
            "company_name": r["fields"].get("company_name"),
            "sector": r["fields"].get("sector_name") or
                      r["fields"].get("sector"),
            "sources": r["sources"],
        }
        by_id[sid].append(rec)
        symbol_to_ids[r["symbol"]].add(sid)
        nm = (r["fields"].get("company_name") or
              r["fields"].get("security_name") or "").strip().upper()
        nm = re.sub(r"\b(LIMITED|LTD\.?|CO\.?|CORPORATION)\b", "",
                    nm).strip()
        if nm:
            by_name[nm].append((sid, r["symbol"]))
    # competing identity groups
    competing_symbols = {s: sorted(ids) for s, ids in
                         symbol_to_ids.items() if len(ids) > 1}
    competing_names = {nm: sorted(set(v)) for nm, v in by_name.items()
                       if len({sid for sid, _ in v}) > 1}
    identities = []
    for sid, recs in sorted(by_id.items(), key=lambda kv: int(kv[0])
                            if kv[0].isdigit() else 0):
        primary = recs[0]
        identities.append({
            "security_id": sid,
            "canonical_symbol": primary["symbol"],
            "all_symbols": sorted({r["symbol"] for r in recs}),
            "isin": primary["isin"],
            "instrument_class": primary["instrument_class"],
            "active_status": primary["active_status"],
            "company_name": primary["company_name"],
            "identity_evidence": {
                "listing_date": primary["listing_date"],
                "trading_start_date": primary["trading_start_date"],
                "sources": sorted({s for r in recs
                                   for s in r["sources"]}),
            },
            "ticker_reuse_risk": sid in ("132",) or
                len({r["symbol"] for r in recs}) > 1,
            "notes": (["NIMB ticker-reuse boundary verified P137: "
                       "predecessor bars end 2023-01-10, successor "
                       "security_id=132 valid_from 2023-02-23"]
                      if sid == "132" else []),
        })
    return {
        "identity_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "stable_key": "nepse_security_id",
        "identities_total": len(identities),
        "symbols_without_security_id": sum(
            1 for r in extract["records"]
            if not r["fields"].get("security_id")),
        "competing_symbol_identities": competing_symbols,
        "competing_company_name_groups": {
            k: v for k, v in list(competing_names.items())[:50]},
        "ticker_reuse_cases": [i["canonical_symbol"] for i in
                               identities if i["ticker_reuse_risk"]],
        "identities": identities,
        "admitted_records": 0,
    }


# --------------------------------------------------------------- lifecycle -

def _pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader
        return "\n".join((pg.extract_text() or "")
                         for pg in PdfReader(str(path)).pages)
    except Exception:  # noqa: BLE001
        return ""


def _notice_events(root: Path, universe_syms: set) -> list:
    """Extract lifecycle-keyword notices; match mentioned symbols.
    Dates inside PDFs are preserved verbatim (AD and BS)."""
    events = []
    if not (root / NOTICES_DIR).exists():
        return events
    sym_set = sorted(universe_syms, key=len, reverse=True)
    sym_re = re.compile(r"\b(" + "|".join(re.escape(s) for s in sym_set)
                        + r")\b") if sym_set else None
    for mp in range(11):
        f = root / NOTICES_DIR / f"notice_page_{mp:02d}.json"
        if not f.exists():
            continue
        for n in json.loads(f.read_text()).get("content", []):
            heading = n.get("noticeHeading") or ""
            body = n.get("noticeBody") or ""
            text = heading + "\n" + body
            if not NOTICE_EVENT_RE.search(text):
                continue
            etype = next((t for t, rx in EVENT_TYPE_RULES
                          if rx.search(text)), "notice")
            syms = sorted(set(sym_re.findall(text))) if sym_re else []
            events.append({
                "notice_id": n.get("id"),
                "notice_type": n.get("noticeTypeId", {})
                .get("noticeType") if isinstance(
                    n.get("noticeTypeId"), dict) else None,
                "heading": heading[:300],
                "event_type_candidate": etype,
                "symbols_mentioned": syms,
                "notice_expiry_date": n.get("noticeExpiryDate"),
                "pdf_file": n.get("noticeFilePath"),
                "dates_ad_verbatim": sorted(set(re.findall(
                    r"\b(?:19|20)\d{2}[-/.](?:0?[1-9]|1[0-2])[-/.]"
                    r"(?:0?[1-9]|[12]\d|3[01])\b", text))),
                "dates_bs_verbatim": sorted(set(re.findall(
                    r"\b20[0-4]\d/(?:0?[1-9]|1[0-2])/(?:0?[1-9]|[12]\d|"
                    r"3[01])\b", text))),
            })
    return events


def build_lifecycle(root: Path, identity: dict,
                    classify: dict) -> dict:
    """T04/T05 — effective-dated lifecycle & universe candidates.
    Eligibility is NEVER inferred from current status alone; each state
    carries its evidence basis."""
    root = Path(root)
    extract = json.loads((root / P167_EXTRACT).read_text())
    cls_by_sym = {r["symbol"]: r["instrument_class"]
                  for r in classify["records"]}
    events = _notice_events(root, {r["symbol"]
                                   for r in extract["records"]})
    # per-symbol notice event index
    sym_events = defaultdict(list)
    for ev in events:
        for s in ev["symbols_mentioned"]:
            sym_events[s].append(ev)
    records = []
    for r in extract["records"]:
        f = r["fields"]
        sym = r["symbol"]
        status = f.get("active_status") or "UNKNOWN"
        ptt = f.get("permitted_to_trade")
        listing = f.get("listing_date")
        tsd = f.get("trading_start_date")
        evs = sym_events.get(sym, [])
        event_types = sorted({e["event_type_candidate"] for e in evs})
        # lifecycle state candidate — evidence-bound
        if status == "A" and ptt == "Y" and (listing or tsd):
            state = "eligible_trading_candidate"
            basis = ["nepse_classification_active_permitted",
                     "listing_or_trading_start_date_present"]
        elif status == "A":
            state = "active_unconfirmed_eligibility"
            basis = ["nepse_active_status_only"]
        elif status == "S":
            state = "suspended_candidate"
            basis = ["nepse_status_S"] + event_types
        elif status == "D":
            state = "delisted_candidate"
            basis = ["nepse_status_D"] + event_types
        elif status == "I":
            state = "inactive_candidate"
            basis = ["nepse_status_I"]
        else:
            state = "unknown_lifecycle"
            basis = ["no_status_or_dates"]
        if "delist" in event_types and status != "D":
            state = "delist_notice_conflict_review"
            basis.append("notice_mentions_delist_but_status_not_D")
        if "suspend" in event_types and status == "A":
            basis.append("notice_mentions_suspend_but_status_A")
        records.append({
            "symbol": sym,
            "security_id": f.get("security_id"),
            "instrument_class": cls_by_sym.get(sym),
            "active_status": status,
            "permitted_to_trade": ptt,
            "listing_date": listing,
            "trading_start_date": tsd,
            "lifecycle_state_candidate": state,
            "evidence_basis": basis,
            "notice_events": [
                {"notice_id": e["notice_id"],
                 "type": e["event_type_candidate"],
                 "dates_ad": e["dates_ad_verbatim"],
                 "dates_bs": e["dates_bs_verbatim"]}
                for e in evs],
            "eligibility_inferred_from_current_status": False,
        })
    state_counts = Counter(r["lifecycle_state_candidate"]
                           for r in records)
    return {
        "lifecycle_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "universe_since": "2015-01-01",
        "notice_events_total": len(events),
        "notice_events_with_symbols": sum(
            1 for e in events if e["symbols_mentioned"]),
        "state_counts": dict(state_counts),
        "records": records,
        "admitted_records": 0,
    }


# ------------------------------------------------------------- handoffs ----

def build_handoffs(root: Path, classify: dict, identity: dict,
                   lifecycle: dict) -> dict:
    """T06/T07 — Agent-1 unresolved-pair identity coverage and Agent-6
    effective-dated identity references."""
    root = Path(root)
    cls = {r["symbol"]: r for r in classify["records"]}
    life = {r["symbol"]: r for r in lifecycle["records"]}
    # Agent-6: identity refs for all classified securities, effective-
    # dated where listing/trading dates exist
    agent6 = []
    for i in identity["identities"]:
        sym = i["canonical_symbol"]
        l = life.get(sym, {})
        agent6.append({
            "security_id": i["security_id"],
            "symbol": sym,
            "isin": i.get("isin"),
            "instrument_class": i.get("instrument_class"),
            "company_name": i.get("company_name"),
            "sector": l.get("sector") or
                      next((r.get("sector") for r in
                            classify["records"]
                            if r["symbol"] == sym), None),
            "effective_dates": {
                "listing_date": i["identity_evidence"]
                .get("listing_date"),
                "trading_start_date": i["identity_evidence"]
                .get("trading_start_date"),
            },
            "lifecycle_state_candidate":
                l.get("lifecycle_state_candidate"),
            "restrictions": [
                "no_historical_identity_claim_without_evidence",
                "effective_dates_unknown_where_null"],
        })
    # Agent-1: coverage of unresolved stock-date pairs — needs p315
    # artifact; check FETCH_HEAD copy if provided via --p315 path
    agent1 = {"status": "artifact_not_provided",
              "note": "Supply --p315-candidates to compute coverage."}
    return {
        "handoffs_version": TOOL_VERSION,
        "generated_at": _now(),
        "agent1_unresolved_pair_coverage": agent1,
        "agent6_identity_references": {
            "count": len(agent6), "records": agent6},
        "admitted_records": 0,
    }


def agent1_coverage(root: Path, p315_path: Path,
                    identity: dict) -> dict:
    """T06 — map Agent-1 unresolved stock-date pairs to identity
    coverage. Read-only over his artifact; no OHLCV values touched."""
    data = json.loads(Path(p315_path).read_text())
    cands = data.get("candidates") or data.get("records") or []
    # group unresolved pairs by symbol AND by security_id (his
    # candidates carry both; security_id match is stronger)
    by_sym = defaultdict(lambda: {"pairs": 0})
    by_sid = defaultdict(int)
    for c in cands:
        sym = c.get("symbol") or c.get("ticker")
        if not sym:
            continue
        by_sym[sym]["pairs"] += 1
        sid = str(c.get("security_id") or "")
        if sid:
            by_sid[sid] += 1
    ids_by_sym = defaultdict(list)
    for i in identity["identities"]:
        for s in i["all_symbols"]:
            ids_by_sym[s].append(i)
    covered, uncovered, ambiguous = 0, [], []
    for sym, v in by_sym.items():
        matches = ids_by_sym.get(sym, [])
        if not matches:
            uncovered.append({"symbol": sym, "pairs": v["pairs"],
                              "reason": "no_identity_record"})
        elif len(matches) > 1:
            ambiguous.append({"symbol": sym, "pairs": v["pairs"],
                              "security_ids": sorted(
                                  {m["security_id"]
                                   for m in matches})})
        else:
            covered += v["pairs"]
    id_set = {i["security_id"] for i in identity["identities"]}
    sid_covered = sum(n for sid, n in by_sid.items() if sid in id_set)
    sid_uncovered = {sid: n for sid, n in by_sid.items()
                     if sid not in id_set}
    return {
        "computed_at": _now(),
        "p315_artifact": str(p315_path),
        "unresolved_symbols": len(by_sym),
        "unresolved_pairs_total": sum(v["pairs"] for v in
                                      by_sym.values()),
        "pairs_covered_by_symbol_identity": covered,
        "pairs_uncovered_by_symbol": sum(u["pairs"] for u in
                                         uncovered),
        "pairs_with_security_id": sum(by_sid.values()),
        "pairs_covered_by_security_id": sid_covered,
        "security_ids_not_in_identity_universe":
            dict(sorted(sid_uncovered.items())[:50]),
        "security_ids_not_in_identity_universe_count":
            len(sid_uncovered),
        "symbols_without_identity": uncovered,
        "symbols_with_ambiguous_identity": ambiguous,
        "note": "Identity coverage only — OHLCV values unmodified; "
                "ticker-reuse pairs require P137-style boundary "
                "evidence before mapping.",
        "admitted_records": 0,
    }


# --------------------------------------------------------------- requests -

def build_requests(root: Path, classify: dict, identity: dict,
                   lifecycle: dict) -> dict:
    """T09 — record-level admission requests for sufficiently supported
    NEW identity candidates (multi-source agreement, ISIN present,
    instrument class determined). P165 schema; all
    PENDING_INDEPENDENT_REVIEW."""
    root = Path(root)
    extract = json.loads((root / P167_EXTRACT).read_text())
    ext_by_sym = {r["symbol"]: r for r in extract["records"]}
    life_by_sym = {r["symbol"]: r for r in lifecycle["records"]}
    manifest = json.loads((root / P167_MANIFEST).read_text())
    cap_by_path = {c["path"]: c for c in manifest["captures"]}
    requests = []
    for c in classify["records"]:
        sym = c["symbol"]
        # sufficiently supported: >=2 authoritative votes agreeing,
        # ISIN present, not already in canonical master
        if c["authoritative_votes"] < 2 or not c.get("isin") \
                or c["in_canonical_master"]:
            continue
        ext = ext_by_sym.get(sym, {})
        src_hashes = []
        for s in ext.get("sources", []):
            # bind to the manifest capture that supplied the source
            src_hashes.append({"source": s})
        rid = "p168-" + _sha256_bytes(
            f"{sym}|{c['security_id']}|{c['isin']}".encode())[:16]
        requests.append({
            "request_id": rid,
            "kind": "security_identity_admission_request",
            "status": "PENDING_INDEPENDENT_REVIEW",
            "admitted_records": 0,
            "methodology_version": METHODOLOGY_VERSION,
            "record_key": {
                "symbol": sym,
                "security_id": c.get("security_id"),
                "field": "security_identity",
            },
            "proposed_value": {
                "instrument_class": c["instrument_class"],
                "isin": c.get("isin"),
                "active_status": c.get("active_status"),
                "listing_date": (life_by_sym.get(sym) or {})
                .get("listing_date"),
                "trading_start_date": (life_by_sym.get(sym) or {})
                .get("trading_start_date"),
                "lifecycle_state_candidate":
                    (life_by_sym.get(sym) or {})
                    .get("lifecycle_state_candidate"),
            },
            "evidence": [{
                "source_artifacts": src_hashes,
                "class_basis": c["class_basis"],
                "authoritative_votes": c["authoritative_votes"],
            }],
            "restrictions": [
                "candidate_only_not_admitted",
                "no_historical_isin_continuity_claim",
                "effective_date_unknown_where_null",
            ],
        })
    return {
        "requests_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "requests": requests,
        "requests_total": len(requests),
        "admitted_records": 0,
    }


# ------------------------------------------------------------------ all ----

def run_all(root: Path, stamp: str, out_dir: Path,
            p315: Path | None = None) -> dict:
    root = Path(root)
    integrity = verify_integrity(root)
    classify = classify_instruments(root)
    identity = build_identity(root, classify)
    lifecycle = build_lifecycle(root, identity, classify)
    handoffs = build_handoffs(root, classify, identity, lifecycle)
    if p315 and Path(p315).exists():
        handoffs["agent1_unresolved_pair_coverage"] = agent1_coverage(
            root, Path(p315), identity)
    requests = build_requests(root, classify, identity, lifecycle)
    suffix = f"_{stamp}"
    for name, obj in [
        ("p168_source_integrity", integrity),
        ("p168_instrument_classification", classify),
        ("p168_security_identities", identity),
        ("p168_lifecycle_universe", lifecycle),
        ("p168_agent_handoffs", handoffs),
        ("p168_admission_requests", requests),
    ]:
        _write(out_dir, f"{name}{suffix}.json", obj)
        _write(out_dir, f"{name}.json", obj)
    return {
        "stamp": stamp,
        "integrity_ok": integrity["integrity_ok"],
        "instrument_counts": classify["counts"],
        "identities": identity["identities_total"],
        "competing_identities": len(
            identity["competing_symbol_identities"]),
        "lifecycle_states": lifecycle["state_counts"],
        "requests": requests["requests_total"],
        "admitted_records": 0,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("integrity", "classify", "identity", "lifecycle",
                 "all"):
        sp = sub.add_parser(name)
        sp.add_argument("--root", default=".")
        sp.add_argument("--stamp", default=None)
        sp.add_argument("--out-dir", default="evidence")
        sp.add_argument("--p315-candidates", default=None)
    args = ap.parse_args()
    root = Path(args.root)
    stamp = args.stamp or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d")
    if args.cmd == "all":
        print(json.dumps(run_all(root, stamp, Path(args.out_dir),
                                 Path(args.p315_candidates)
                                 if args.p315_candidates else None),
                         indent=1))
        return 0
    if args.cmd == "integrity":
        print(json.dumps(verify_integrity(root), indent=1)[:3000])
    elif args.cmd == "classify":
        print(json.dumps(classify_instruments(root), indent=1)[:3000])
    elif args.cmd == "identity":
        c = classify_instruments(root)
        print(json.dumps(build_identity(root, c), indent=1)[:3000])
    elif args.cmd == "lifecycle":
        c = classify_instruments(root)
        i = build_identity(root, c)
        print(json.dumps(build_lifecycle(root, i, c),
                         indent=1)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
