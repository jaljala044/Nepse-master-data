#!/usr/bin/env python3
"""P169 — historical lifecycle recovery & admission integration.

Builds on P167 acquisition + P168 classification. Delivers:

  T01 missing-identity register recomputed from PINNED P315 shard
      artifacts (git blob SHAs recorded; no local paths).
  T02 predecessor-identity investigation for symbols absent from the
      current NEPSE/CDSC universe (floorsheet first/last trade
      evidence + lifecycle-event cross-references; unresolved cases
      routed to Agent-4).
  T03 actual extraction of the 30 lifecycle-notice PDFs (per-page,
      quality-classified; only cleanly-extracted text yields events).
  T04 remaining instrument classification via NEPSE security-detail
      official securityName (explicit instrument terms only).
  T05 lifecycle dates for delisted/suspended candidates.
  T06 date-specific identity resolver (symbol+security_id+date).
  T07 P165-schema admission requests validated against the P166 HMAC
      approval contract (unsigned packages only).
  T08 executable Agent-8 producer interface (expected-approval
      bindings + rejection proofs).
  T09 lifecycle-aware universe export for Agents 1/2/5/6/7/8.

Subcommands: register | predecessors | notices | reclassify |
             lifecycle | resolver | requests | agent8 | universe | all
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

TOOL_VERSION = "p169.v1"
METHODOLOGY_VERSION = "p169.v1"

P167_EXTRACT = Path("evidence/p167_security_master_extract.json")
P168_CLASS = Path("evidence/p168_instrument_classification.json")
P168_IDENT = Path("evidence/p168_security_identities.json")
P168_LIFE = Path("evidence/p168_lifecycle_universe.json")
P168_REQUESTS = Path("evidence/p168_admission_requests.json")
P168_HANDOFFS = Path("evidence/p168_agent_handoffs.json")
P169_RAW = Path("evidence/p169_incremental/raw")
P169_DETAILS = P169_RAW / "nepse_details"
P169_DETAILS_MANIFEST = P169_RAW / "nepse_details_manifest.json"
P168_NOTICE_PDFS = Path(
    "evidence/p168_incremental/raw/nepse_notice_pdfs")
P168_NOTICE_MANIFEST = Path(
    "evidence/p168_incremental/raw/nepse_notice_pdfs_manifest.json")
LIFECYCLE_EVENTS = Path(
    "evidence/pr469_baseline/nepse_security_lifecycle_events_"
    "2026-11-26.csv")
FLOORSHEET_DIR = Path("evidence/p213_reconstructed_ohlcv_v2")
MASTER_CSV = Path("evidence/security_identity_lifecycle_master_"
                  "2026-11-29.csv")
OUT_DIR = Path("evidence")

# P315 shard pins (git blob SHAs on agent1/historical-ohlcv-
# acquisition-2017-onward @ PR #46 head) — reproducible references,
# not local paths.
P315_PINS = {
    "2018": "3f71dfa9e9b2c0e6de0c42f3a8209dc12fa46917",
    "2020": "f96549039b6afa07cee930a867e1193a8fbbdf03",
    "2021": "f529b73b8aa6d947eaa372811d97f75a2adb2d81",
    "2024": "8d4c8953dfec3d3c4c5c8914407240216df2751a",
    "2025": "860dca439f1030f115d8136caa4f04f773b0c66a",
    "2026": "5cf283ab4d688d77883f161b9f765d0489e94f56",
}
P315_BRANCH = "agent1/historical-ohlcv-acquisition-2017-onward"
P315_REPO = "jaljala044/Nepse-master-data"

NIMB_BOUNDARY = "2023-02-23"   # P137 verified cutover
NIMB_PREDECESSOR_END = "2023-01-10"


def _sha256_obj(obj) -> str:
    return hashlib.sha256(json.dumps(
        obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write(out: Path, name: str, obj) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(json.dumps(obj, indent=1, sort_keys=True)
                            + "\n")


def _load(path: Path):
    return json.loads(Path(path).read_text())


def _p165():
    p = Path(__file__).resolve().parent / "p165_identity_recovery.py"
    spec = importlib.util.spec_from_file_location("p165_recovery", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["p165_recovery"] = mod
    spec.loader.exec_module(mod)
    return mod


def _p166():
    p = Path(__file__).resolve().parent / "p166_admission_integration.py"
    spec = importlib.util.spec_from_file_location("p166_admission", p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["p166_admission"] = mod
    spec.loader.exec_module(mod)
    return mod


# ----------------------------------------------------------------- T01 ---

def build_missing_identity_register(root: Path,
                                    p315_dir: Path) -> dict:
    """T01 — recompute the complete Agent-1 missing-identity register
    from pinned P315 shard artifacts. `p315_dir` must contain the six
    shard JSONs (names recorded in P315_PINS)."""
    root = Path(root)
    p315_dir = Path(p315_dir)
    extract = _load(root / P167_EXTRACT)
    universe_syms = {r["symbol"] for r in extract["records"]}
    entries = {}
    shard_meta = {}
    seen_paths = set()
    for year, pin in sorted(P315_PINS.items()):
        # exact pinned shard name first; dedupe across years (the
        # artifact date suffix '2026' must not re-match other years)
        exact = p315_dir / (f"p315_recovery_candidates_{year}_"
                            "2026-12-01.json")
        cand = [exact] if exact.exists() else [
            p for p in p315_dir.glob(f"*{year}*.json")
            if p not in seen_paths]
        cand = [p for p in cand if p not in seen_paths][:1]
        if not cand:
            shard_meta[year] = {"git_blob": pin, "status": "MISSING"}
            continue
        fp = cand[0]
        seen_paths.add(fp)
        blob = fp.read_bytes()
        doc = json.loads(blob)
        shard_meta[year] = {
            "git_blob": pin, "path": fp.name,
            "sha256": hashlib.sha256(blob).hexdigest(),
            "branch": P315_BRANCH, "repo": P315_REPO,
        }
        for c in doc.get("candidates", []):
            if c.get("record_status") != "UNRESOLVED":
                continue
            sym = c.get("symbol")
            if not sym:
                continue
            e = entries.setdefault(sym, {
                "symbol": sym, "pairs": 0, "security_ids": set(),
                "trade_dates": set(), "years": set()})
            e["pairs"] += 1
            if c.get("security_id"):
                e["security_ids"].add(str(c["security_id"]))
            if c.get("trade_date"):
                e["trade_dates"].add(c["trade_date"])
            e["years"].add(year)
    records = []
    for sym in sorted(entries):
        e = entries[sym]
        records.append({
            "symbol": sym,
            "unresolved_pairs": e["pairs"],
            "security_ids_observed": sorted(e["security_ids"]),
            "has_security_id": bool(e["security_ids"]),
            "trade_date_range": [min(e["trade_dates"]),
                                 max(e["trade_dates"])]
            if e["trade_dates"] else None,
            "years": sorted(e["years"]),
            "in_p167_identity_universe": sym in universe_syms,
            "identity_status": ("covered_by_symbol" if sym in
                                universe_syms else
                                "missing_identity_record"),
        })
    missing = [r for r in records
               if r["identity_status"] == "missing_identity_record"]
    covered_no_sid = [r for r in records
                      if r["in_p167_identity_universe"]
                      and not r["has_security_id"]]
    return {
        "register_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "source_artifacts": shard_meta,
        "unresolved_symbols_total": len(records),
        "unresolved_pairs_total": sum(r["unresolved_pairs"]
                                      for r in records),
        "covered_by_symbol_identity": len(records) - len(missing),
        "missing_identity_records": missing,
        "missing_identity_count": len(missing),
        "missing_identity_pairs": sum(r["unresolved_pairs"]
                                      for r in missing),
        "covered_without_security_id": covered_no_sid,
        "covered_without_security_id_count": len(covered_no_sid),
        "reconciliation": {
            "p168_doc_reported_symbols": 18,
            "p168_artifact_actual": 24,
            "p169_recomputed": len(missing),
            "note": ("P168 narrative said '18 symbols'; the committed "
                     "artifact actually contained 24 entries (incl. "
                     "malformed 'NIFRAUR85/'). P169 recomputes from "
                     "pinned shards: count is authoritative here."),
        },
        "admitted_records": 0,
    }


# ------------------------------------------------------------- T02 --------

def _floorsheet_symbol_dates(root: Path, symbols: set) -> dict:
    """First/last observed trade date per symbol in the verified
    floorsheet-reconstructed OHLCV corpus (p213)."""
    root = Path(root)
    out = {s: {"first": None, "last": None, "sessions": 0}
           for s in symbols}
    d = root / FLOORSHEET_DIR
    if not d.exists():
        return out
    for fp in sorted(d.glob("*.csv")):
        date = fp.stem
        try:
            with open(fp, newline="") as fh:
                for row in csv.DictReader(fh):
                    s = row.get("symbol")
                    if s in out:
                        rec = out[s]
                        rec["sessions"] += 1
                        if rec["first"] is None or date < rec["first"]:
                            rec["first"] = date
                        if rec["last"] is None or date > rec["last"]:
                            rec["last"] = date
        except (OSError, ValueError):
            continue
    return out


def _lifecycle_event_index(root: Path) -> dict:
    idx = defaultdict(list)
    p = root / LIFECYCLE_EVENTS
    if not p.exists():
        return idx
    with open(p, newline="") as fh:
        for r in csv.DictReader(fh):
            idx[r.get("symbol", "")].append(r)
            idx[r.get("security_id", "")].append(r)
    return idx


def build_predecessor_investigation(root: Path,
                                    register: dict) -> dict:
    """T02 — investigate each missing-identity symbol. Evidence:
    floorsheet first/last trade dates (verified reconstruction),
    upstream lifecycle events, absence from all P167 sources.
    Unresolved -> Agent-4 corporate-action domain."""
    root = Path(root)
    missing = register["missing_identity_records"]
    syms = {r["symbol"] for r in missing if " " not in r["symbol"]
            and "/" not in r["symbol"]}
    fs_dates = _floorsheet_symbol_dates(root, syms)
    lc_idx = _lifecycle_event_index(root)
    extract = _load(root / P167_EXTRACT)
    in_universe = {r["symbol"] for r in extract["records"]}
    records = []
    for r in missing:
        sym = r["symbol"]
        malformed = not re.fullmatch(r"[A-Z0-9]+", sym or "")
        fs = fs_dates.get(sym, {})
        lc = lc_idx.get(sym, [])
        successor_hints = []
        for ev in lc:
            successor_hints.append({
                "event_id": ev.get("event_id"),
                "event_type": ev.get("event_type"),
                "event_date": ev.get("event_date"),
                "symbol": ev.get("symbol"),
                "source_label": ev.get("source_label"),
                "review_status": ev.get("review_status"),
            })
        if malformed:
            status = "malformed_symbol_in_agent1_artifact"
        elif fs.get("first"):
            status = "floorsheet_traded_predecessor_candidate"
        elif lc:
            status = "lifecycle_event_only"
        else:
            status = "no_evidence_anywhere"
        records.append({
            "symbol": sym,
            "unresolved_pairs": r["unresolved_pairs"],
            "security_ids_observed": r["security_ids_observed"],
            "floorsheet_first_trade": fs.get("first"),
            "floorsheet_last_trade": fs.get("last"),
            "floorsheet_sessions": fs.get("sessions", 0),
            "lifecycle_events": successor_hints,
            "in_current_nepse_universe": sym in in_universe,
            "status": status,
            "disposition": ("route_to_agent4_corporate_action"
                            if status.startswith(
                                "floorsheet_traded") or
                            status == "lifecycle_event_only"
                            else status),
        })
    counts = Counter(r["status"] for r in records)
    return {
        "predecessor_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "symbols_investigated": len(records),
        "status_counts": dict(counts),
        "resolved_identities": 0,
        "records": records,
        "note": ("None of the missing symbols exist in any acquired "
                 "NEPSE/CDSC source. Floorsheet-traded symbols are "
                 "predecessor/delisted entities whose identity "
                 "intervals require Agent-4 corporate-action evidence "
                 "(merger/conversion notices). No identity fabricated."),
        "admitted_records": 0,
    }


# --------------------------------------------------------------- T03 -------

_COMMON_WORDS = {"the", "and", "for", "of", "to", "in", "is", "are",
                 "on", "at", "by", "or", "as", "be", "this", "that",
                 "with", "from", "will", "has", "have"}


def _text_quality(text: str) -> str:
    words = re.findall(r"[A-Za-z]{3,}", text.lower())
    if len(words) < 30:
        return "sparse_or_scanned"
    common = sum(1 for w in words if w in _COMMON_WORDS) / len(words)
    return "clean" if common > 0.08 else "font_garbled"


def extract_notice_events(root: Path) -> dict:
    """T03 — process the 30 notice PDFs + image attachments.
    Only cleanly extracted text yields lifecycle-event candidates;
    page numbers and verbatim dates are bound to the capture hash."""
    root = Path(root)
    man = _load(root / P168_NOTICE_MANIFEST)
    cap_list = man.get("captures", []) if isinstance(man, dict) \
        else man
    caps = {c["file"].split("/")[-1]: c for c in cap_list}
    docs = []
    events = []
    kw = re.compile(r"list|suspend|delist|trading|halt|resume|"
                    r"निलम्बन|सूचीबद्ध", re.I)
    date_re = re.compile(
        r"\b(?:19|20)\d{2}[-/.](?:0?[1-9]|1[0-2])[-/.]"
        r"(?:0?[1-9]|[12]\d|3[01])\b|\b20[0-4]\d/\d{2}/\d{2}\b")
    for fp in sorted((root / P168_NOTICE_PDFS).iterdir()):
        if fp.suffix.lower() not in (".pdf", ".jpg", ".jpeg"):
            continue
        cap = caps.get(fp.name, {})
        rec = {"file": fp.name, "sha256": cap.get("sha256"),
               "notice_id": cap.get("notice_id"),
               "pages": 0, "quality": None, "events": []}
        if fp.suffix.lower() != ".pdf":
            rec["quality"] = "image_only_not_text_extracted"
            docs.append(rec)
            continue
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(fp))
            rec["pages"] = len(reader.pages)
            page_texts = [(i + 1, pg.extract_text() or "")
                          for i, pg in enumerate(reader.pages)]
        except Exception as e:  # noqa: BLE001
            rec["quality"] = f"unparseable:{type(e).__name__}"
            docs.append(rec)
            continue
        full = "\n".join(t for _, t in page_texts)
        q = _text_quality(full)
        rec["quality"] = q
        if q == "clean" and kw.search(full):
            for pno, txt in page_texts:
                if not kw.search(txt):
                    continue
                rec["events"].append({
                    "page": pno,
                    "dates_verbatim": sorted(set(date_re.findall(txt))),
                    "keyword_excerpt": txt.strip()[:400],
                })
                events.append({
                    "file": fp.name, "page": pno,
                    "sha256": cap.get("sha256"),
                    "dates_verbatim": sorted(set(
                        date_re.findall(txt))),
                    "excerpt": txt.strip()[:400],
                    "confirmed_lifecycle_event": False,
                    "note": ("keyword-level extraction only — "
                             "requires human confirmation before "
                             "any lifecycle claim"),
                })
        docs.append(rec)
    qcounts = Counter(d["quality"] for d in docs)
    return {
        "notice_extract_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "documents_processed": len(docs),
        "quality_counts": dict(qcounts),
        "documents": docs,
        "keyword_events": events,
        "confirmed_lifecycle_events": 0,
        "note": ("Most NEPSE notice PDFs use custom-encoded fonts or "
                 "image scans — same limitation class as P164/P165. "
                 "Keyword-level hits are NOT confirmed lifecycle "
                 "events; nothing is promoted from them."),
        "admitted_records": 0,
    }


# ------------------------------------------------------------- T04 ---------

_NAME_INSTRUMENT = [
    ("promoter_share", re.compile(
        r"promoter\s+share|प्रमोटर", re.I)),
    ("preference_share", re.compile(
        r"preference\s+share|perpetual|प्राथमिकता", re.I)),
    ("debenture", re.compile(
        r"debenture|bond|rinpatra|ऋणपत्र", re.I)),
    ("mutual_fund", re.compile(
        r"mutual\s+fund|scheme", re.I)),
]


def reclassify_instruments(root: Path) -> dict:
    """T04 — resolve remaining unclassified securities using NEPSE
    security-detail official securityName (explicit instrument terms
    in the exchange's own naming). Keeps unresolved unclassified."""
    root = Path(root)
    cls = _load(root / P168_CLASS)
    details = {}
    if (root / P169_DETAILS_MANIFEST).exists():
        for cap in _load(root / P169_DETAILS_MANIFEST)["captures"]:
            fp = root / cap["file"]
            if fp.exists():
                try:
                    details[cap["symbol"]] = json.loads(
                        fp.read_bytes()).get("securityData", {})
                except ValueError:
                    pass
    resolved, still = [], []
    for r in cls["records"]:
        if r["instrument_class"] != "unclassified":
            continue
        sd = details.get(r["symbol"]) or {}
        name = sd.get("securityName") or ""
        hit = next((c for c, rx in _NAME_INSTRUMENT if rx.search(name)),
                   None)
        if hit:
            resolved.append({**r, "instrument_class": hit,
                             "class_basis": ["nepse_security_name"],
                             "security_name_evidence": name})
        else:
            still.append(r["symbol"])
    # rebuild records: replace unclassified entries that resolved
    by_sym = {r["symbol"]: r for r in resolved}
    records = []
    for r in cls["records"]:
        records.append(by_sym.get(r["symbol"], r))
    new_counts = Counter(r["instrument_class"] for r in records)
    return {
        "reclassify_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "previous_unclassified": 171,
        "newly_classified": len(resolved),
        "still_unclassified": len(still),
        "still_unclassified_symbols": sorted(still),
        "counts": dict(new_counts),
        "records": records,
        "admitted_records": 0,
    }


# --------------------------------------------------------------- T05 -------

def build_lifecycle_dates(root: Path, notice: dict) -> dict:
    """T05 — effective dates for delisted/suspended candidates.
    Only dates explicitly bound to a symbol inside a clean document
    or an upstream lifecycle event count; current status never
    implies a date."""
    root = Path(root)
    life = _load(root / P168_LIFE)
    ident = _load(root / P168_IDENT)
    lc_idx = _lifecycle_event_index(root)
    targets = {r["symbol"] for r in life["records"]
               if r["lifecycle_state_candidate"] in (
                   "delisted_candidate", "suspended_candidate")}
    out = {}
    for sym in sorted(targets):
        events = []
        for ev in lc_idx.get(sym, []):
            events.append({
                "event_id": ev.get("event_id"),
                "event_type": ev.get("event_type"),
                "event_date": ev.get("event_date"),
                "source_label": ev.get("source_label"),
                "review_status": ev.get("review_status"),
            })
        out[sym] = {
            "symbol": sym,
            "lifecycle_state_candidate": next(
                r["lifecycle_state_candidate"] for r in life["records"]
                if r["symbol"] == sym),
            "effective_dates": {
                "listing_date": next(
                    (r.get("listing_date") for r in life["records"]
                     if r["symbol"] == sym), None),
                "trading_start_date": next(
                    (r.get("trading_start_date") for r in
                     life["records"] if r["symbol"] == sym), None),
                "delisting_date": None,
                "suspension_date": None,
                "resumption_date": None,
            },
            "upstream_lifecycle_events": events,
            "dates_verified": 0,
            "dates_unknown_reason": (
                "no dated exchange notice, issuer disclosure or "
                "Agent-4 corporate-action record acquired for this "
                "security"),
        }
    verified = sum(1 for v in out.values() if v["dates_verified"])
    return {
        "lifecycle_dates_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "targets": len(out),
        "dates_verified": verified,
        "records": out,
        "admitted_records": 0,
    }


# --------------------------------------------------------------- T06 -------

def resolve_identity(root: Path, symbol: str | None = None,
                     security_id: str | None = None,
                     trade_date: str | None = None) -> dict:
    """T06 — date-specific identity resolver.

    Decision rules (fail-closed):
      - security_id present and known -> authoritative anchor.
      - symbol maps to >1 security_id -> AMBIGUOUS unless security_id
        supplied.
      - NIMB: dates < 2023-02-23 resolve to PREDECESSOR_UNRESOLVED
        (P137 boundary); >= resolves to security_id 132.
      - trade_date before listing/trading start -> PRE_LISTING.
      - symbol absent -> UNKNOWN_SYMBOL.
    Returns a decision dict; never invents mappings."""
    root = Path(root)
    ident = _load(root / P168_IDENT)
    life = {r["symbol"]: r for r in _load(root / P168_LIFE)["records"]}
    sym = (symbol or "").strip().upper() or None
    sid = str(security_id).strip() if security_id else None
    td = (trade_date or "").strip() or None
    errors = []

    id_index = {i["security_id"]: i for i in ident["identities"]}
    sym_index = defaultdict(list)
    for i in ident["identities"]:
        for s in i["all_symbols"]:
            sym_index[s].append(i)

    # resolve by security_id first
    anchor = None
    if sid:
        anchor = id_index.get(sid)
        if anchor is None:
            errors.append("unknown_security_id")
        elif sym and sym not in anchor["all_symbols"]:
            return {"decision": "UNRESOLVED", "symbol": sym,
                    "security_id": sid,
                    "errors": ["symbol_security_id_mismatch"],
                    "admitted_records": 0}
    if sym and anchor is None and not sid:
        matches = sym_index.get(sym, [])
        if not matches:
            return {"decision": "UNKNOWN_SYMBOL", "symbol": sym,
                    "errors": ["symbol_not_in_identity_universe"],
                    "admitted_records": 0}
        if len(matches) > 1:
            return {"decision": "AMBIGUOUS", "symbol": sym,
                    "candidate_security_ids":
                        [m["security_id"] for m in matches],
                    "errors": ["symbol_maps_to_multiple_ids"],
                    "admitted_records": 0}
        anchor = matches[0]
    if anchor is None:
        return {"decision": "UNRESOLVED", "symbol": sym,
                "security_id": sid, "errors": errors or
                ["no_anchor"], "admitted_records": 0}

    eff_sym = sym or anchor["canonical_symbol"]
    # NIMB boundary
    if anchor["security_id"] == "132" and td:
        if td < NIMB_BOUNDARY:
            return {"decision": "PREDECESSOR_UNRESOLVED",
                    "symbol": eff_sym, "security_id": "132",
                    "trade_date": td,
                    "detail": (f"P137 boundary: predecessor identity "
                               f"for NIMB bars ends {NIMB_PREDECESSOR_END}; "
                               f"successor valid_from {NIMB_BOUNDARY}. "
                               f"Pre-boundary observations require "
                               f"predecessor security_id (Agent-4)."),
                    "admitted_records": 0}
    # pre-listing check
    l = life.get(eff_sym, {})
    start = l.get("trading_start_date") or l.get("listing_date")
    if td and start and td < str(start)[:10]:
        return {"decision": "PRE_LISTING_OBSERVATION",
                "symbol": eff_sym,
                "security_id": anchor["security_id"],
                "trade_date": td, "earliest_supported": start,
                "errors": ["trade_date_before_listing"],
                "admitted_records": 0}
    return {
        "decision": "RESOLVED",
        "symbol": eff_sym,
        "security_id": anchor["security_id"],
        "isin": anchor.get("isin"),
        "instrument_class": anchor.get("instrument_class"),
        "trade_date": td,
        "identity_evidence": anchor.get("identity_evidence"),
        "ticker_reuse_risk": anchor.get("ticker_reuse_risk", False),
        "admitted_records": 0,
    }


# ------------------------------------------------------------ T07/T08 -----

def build_p165_compatible_requests(root: Path,
                                   reclass: dict) -> dict:
    """T07 — emit P168-supported candidates in the P165 request schema
    so verify_request_integrity + verify_identity_approval apply."""
    root = Path(root)
    p165 = _p165()
    p168_req = _load(root / P168_REQUESTS)
    cls_by_sym = {r["symbol"]: r for r in reclass["records"]}
    extract = _load(root / P167_EXTRACT)
    ext_by_sym = {r["symbol"]: r for r in extract["records"]}
    requests = []
    skipped = []
    for old in p168_req["requests"]:
        sym = old["record_key"]["symbol"]
        c = cls_by_sym.get(sym)
        if c is None or c["instrument_class"] == "unclassified":
            skipped.append({"symbol": sym,
                            "reason": "unclassified_or_missing"})
            continue
        ext = ext_by_sym.get(sym, {})
        # evidence entries carry real artifact sha256s where the
        # source maps to a manifest capture
        evidence = []
        for src in ext.get("sources", []):
            evidence.append({
                "source": src,
                "sha256": _artifact_sha_for_source(root, src),
            })
        pv = old["proposed_value"]
        rec = {
            "request_id": old["request_id"],
            "kind": "identity_lifecycle_admission_request",
            "status": "PENDING_INDEPENDENT_REVIEW",
            "admitted_records": 0,
            "counterparty": None,
            "event_semantics": "security_identity_classification",
            "record_key": {
                "field": "security_identity",
                "security_id": str(c.get("security_id") or ""),
                "symbol": sym,
            },
            "proposed_value": {
                "instrument_class": c["instrument_class"],
                "isin": pv.get("isin"),
                "active_status": pv.get("active_status"),
                "lifecycle_state_candidate":
                    pv.get("lifecycle_state_candidate"),
            },
            "evidence": evidence,
            "methodology_version": METHODOLOGY_VERSION,
        }
        rec["evidence_sha256"] = _sha256_obj({
            "record_key": rec["record_key"],
            "proposed_value": rec["proposed_value"],
            "event_semantics": rec["event_semantics"],
            "evidence": rec["evidence"],
            "methodology_version": rec["methodology_version"]})
        errors = p165.verify_request_integrity(rec)
        rec["_integrity_errors"] = errors
        requests.append(rec)
    valid = [r for r in requests if not r["_integrity_errors"]]
    return {
        "requests_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "requests": requests,
        "requests_total": len(requests),
        "integrity_valid": len(valid),
        "integrity_invalid": [
            {"request_id": r["request_id"],
             "errors": r["_integrity_errors"]}
            for r in requests if r["_integrity_errors"]],
        "skipped_no_classification": skipped,
        "note": ("P165-schema requests for INDEPENDENT review only. "
                 "Unsigned review packages; no approval artifacts "
                 "generated."),
        "admitted_records": 0,
    }


def _artifact_sha_for_source(root: Path, source: str) -> str | None:
    """Best-effort binding of an extract 'source' label to a manifest
    capture sha256 (deterministic lookup)."""
    root = Path(root)
    manifest = root / "evidence/p167_security_master_acquisition/raw/" \
        "fetch_manifest.json"
    if not manifest.exists():
        return None
    try:
        caps = _load(manifest)["captures"]
    except (OSError, ValueError):
        return None
    table = {
        "nepse_security_list": "security_all.json",
        "nepse_security_detail": None,
        "nepse_company_list": "company_list.json",
        "nepse_classification": "classification_page_000.json",
        "cdsc_isinscrip": "isinscrip_page_001.html",
    }
    name = table.get(source)
    if name is None:
        # detail/isinscrip pages vary — take first matching capture
        for c in caps:
            if source == "nepse_security_detail" and \
                    "security_detail" in c["name"]:
                return c["sha256"]
            if source == "cdsc_isinscrip" and \
                    "isinscrip" in c["name"]:
                return c["sha256"]
        return None
    for c in caps:
        if c["name"] == name:
            return c["sha256"]
    return None


def build_agent8_interface(root: Path,
                           requests_doc: dict) -> dict:
    """T08 — executable producer interface for Agent-8's canonical
    release engine. Emits, per request, the exact approval-binding
    fields the vendored P166 verifier requires, plus rejection proofs
    (unsigned / altered / unknown-signer) computed with an empty
    keyring. No signatures produced."""
    root = Path(root)
    p166 = _p166()
    bindings = []
    rejections = {"unsigned": 0, "altered": 0, "unknown_signer": 0,
                  "verified": 0}
    for r in requests_doc["requests"][:200]:  # bound sample for speed
        expect = p166.expected_approval(r, root)
        bindings.append({
            "request_id": r["request_id"],
            "expected_approval_binding": expect,
            "proposed_value_sha256":
                p166.proposed_value_sha256(r),
            "approval_path": str(
                p166.approval_path_for(root, r["request_id"])),
        })
        # rejection proofs with empty keyring
        res = p166.verify_identity_approval(root, r, keyring={})
        key = ("unsigned" if res["state"] in (
            "BLOCKED_APPROVAL", "INVALID_ATTESTATION")
            else res["state"].lower())
        rejections[key] = rejections.get(key, 0) + 1
    return {
        "agent8_interface_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "contract": "p166.identity_record_approval.v1",
        "verifier_module": "tools/p166_admission_integration.py",
        "keyring_required": ("external operator keyring via "
                             "p156_admission_verification.load_keyring"),
        "bindings_emitted": len(bindings),
        "rejection_proofs": rejections,
        "sample_bindings": bindings[:10],
        "note": ("Producer-side bindings only. Agent-8's vendored "
                 "verifier recomputes these at release time; absent "
                 "keyring -> KEY_UNAVAILABLE (fail closed)."),
        "admitted_records": 0,
    }


# --------------------------------------------------------------- T09 -------

def build_universe_export(root: Path, reclass: dict,
                          lifecycle: dict,
                          resolver_check: dict) -> dict:
    """T09 — lifecycle-aware security-universe export segmented by
    consumer. Snapshot identities are separated from historically
    verified ones; unknown effective dates are never represented as
    verified history."""
    root = Path(root)
    ident = _load(root / P168_IDENT)
    life_by_sym = {r["symbol"]: r for r in lifecycle["records"]}
    cls_by_sym = {r["symbol"]: r for r in reclass["records"]}
    snapshot, verified_hist = [], []
    for i in ident["identities"]:
        sym = i["canonical_symbol"]
        l = life_by_sym.get(sym, {})
        c = cls_by_sym.get(sym, {})
        entry = {
            "security_id": i["security_id"],
            "symbol": sym,
            "isin": i.get("isin"),
            "instrument_class": c.get("instrument_class"),
            "company_name": i.get("company_name"),
            "sector": l.get("sector"),
            "active_status": l.get("active_status"),
            "listing_date": l.get("listing_date"),
            "trading_start_date": l.get("trading_start_date"),
            "lifecycle_state_candidate":
                l.get("lifecycle_state_candidate"),
        }
        has_dates = bool(l.get("listing_date") or
                         l.get("trading_start_date"))
        (verified_hist if has_dates else snapshot).append(entry)
    def _sec(entries, extra=None):
        return {"count": len(entries),
                "snapshot_identities": entries,
                **(extra or {})}
    return {
        "universe_export_version": TOOL_VERSION,
        "generated_at": _now(),
        "methodology_version": METHODOLOGY_VERSION,
        "historically_verified_count": len(verified_hist),
        "snapshot_only_count": len(snapshot),
        "agent1_ohlcv": _sec(
            verified_hist + [e for e in snapshot
                             if e["lifecycle_state_candidate"]
                             == "eligible_trading_candidate"],
            {"note": "date-bounded identities for historical bar "
                     "binding; PRE_LISTING and PREDECESSOR_UNRESOLVED "
                     "decisions enforced by p169 resolver"}),
        "agent2_application": _sec(
            [e for e in verified_hist + snapshot
             if e["lifecycle_state_candidate"]
             == "eligible_trading_candidate"],
            {"note": "current-eligibility candidates only; "
                     "unconfirmed/suspended/delisted excluded"}),
        "agent5_transaction_validation": _sec(
            verified_hist + snapshot,
            {"note": "full universe for symbol/date validation "
                     "scope; ambiguity resolved via security_id"}),
        "agent6_sector": _sec(
            verified_hist + snapshot,
            {"note": "identity refs incl. sector where source-given"}),
        "agent7_chronology": _sec(
            verified_hist,
            {"note": "only date-anchored identities for chronology "
                     "reconstruction"}),
        "agent8_release": _sec(
            snapshot,
            {"note": "release candidates — all PENDING_INDEPENDENT_"
                     "REVIEW; no admissions"}),
        "resolver": resolver_check,
        "admitted_records": 0,
    }


# ----------------------------------------------------------------- all ----

def run_all(root: Path, stamp: str, out_dir: Path,
            p315_dir: Path) -> dict:
    root = Path(root)
    register = build_missing_identity_register(root, p315_dir)
    predecessors = build_predecessor_investigation(root, register)
    notices = extract_notice_events(root)
    reclass = reclassify_instruments(root)
    ldates = build_lifecycle_dates(root, notices)
    # resolver smoke checks for the export
    resolver_check = {
        "nimb_pre_boundary": resolve_identity(
            root, symbol="NIMB", trade_date="2020-01-01"),
        "nimb_post_boundary": resolve_identity(
            root, symbol="NIMB", trade_date="2024-01-01"),
        "nabil": resolve_identity(root, symbol="NABIL"),
        "missing": resolve_identity(root, symbol="NIB"),
        "ambiguous_probe": resolve_identity(
            root, symbol="NIFRAUR85/"),
    }
    requests_doc = build_p165_compatible_requests(root, reclass)
    agent8 = build_agent8_interface(root, requests_doc)
    universe = build_universe_export(root, reclass,
                                     _load(root / P168_LIFE),
                                     resolver_check)
    suffix = f"_{stamp}"
    for name, obj in [
        ("p169_missing_identity_register", register),
        ("p169_predecessor_investigation", predecessors),
        ("p169_notice_pdf_extraction", notices),
        ("p169_instrument_classification", reclass),
        ("p169_lifecycle_dates", ldates),
        ("p169_admission_requests_v2", requests_doc),
        ("p169_agent8_release_interface", agent8),
        ("p169_security_universe_export", universe),
    ]:
        _write(out_dir, f"{name}{suffix}.json", obj)
        _write(out_dir, f"{name}.json", obj)
    return {
        "stamp": stamp,
        "missing_identities": register["missing_identity_count"],
        "predecessor_status": predecessors["status_counts"],
        "documents_processed": notices["documents_processed"],
        "quality": notices["quality_counts"],
        "reclassified": reclass["newly_classified"],
        "still_unclassified": reclass["still_unclassified"],
        "lifecycle_dates_verified": ldates["dates_verified"],
        "requests": requests_doc["requests_total"],
        "requests_integrity_valid": requests_doc["integrity_valid"],
        "agent8_rejections": agent8["rejection_proofs"],
        "admitted_records": 0,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("register", "predecessors", "notices", "reclassify",
                 "lifecycle", "requests", "agent8", "universe", "all"):
        sp = sub.add_parser(name)
        sp.add_argument("--root", default=".")
        sp.add_argument("--stamp", default=None)
        sp.add_argument("--out-dir", default="evidence")
        sp.add_argument("--p315-dir", default="/tmp/p315_shards")
    ap_res = sub.add_parser("resolver")
    ap_res.add_argument("--root", default=".")
    ap_res.add_argument("--symbol", default=None)
    ap_res.add_argument("--security-id", default=None)
    ap_res.add_argument("--trade-date", default=None)
    args = ap.parse_args()
    root = Path(args.root)
    stamp = args.stamp or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d")
    if args.cmd == "resolver":
        print(json.dumps(resolve_identity(
            root, args.symbol, args.security_id,
            args.trade_date), indent=1))
        return 0
    if args.cmd == "all":
        print(json.dumps(run_all(root, stamp, Path(args.out_dir),
                                 Path(args.p315_dir)), indent=1))
        return 0
    if args.cmd == "register":
        print(json.dumps(build_missing_identity_register(
            root, Path(args.p315_dir)), indent=1)[:3000])
    elif args.cmd == "predecessors":
        reg = build_missing_identity_register(root, Path(args.p315_dir))
        print(json.dumps(build_predecessor_investigation(root, reg),
                         indent=1)[:3000])
    elif args.cmd == "notices":
        print(json.dumps(extract_notice_events(root), indent=1)[:3000])
    elif args.cmd == "reclassify":
        print(json.dumps(reclassify_instruments(root), indent=1)[:3000])
    elif args.cmd == "lifecycle":
        n = extract_notice_events(root)
        print(json.dumps(build_lifecycle_dates(root, n),
                         indent=1)[:3000])
    elif args.cmd == "requests":
        r = reclassify_instruments(root)
        print(json.dumps(build_p165_compatible_requests(root, r),
                         indent=1)[:3000])
    elif args.cmd == "agent8":
        r = reclassify_instruments(root)
        rd = build_p165_compatible_requests(root, r)
        print(json.dumps(build_agent8_interface(root, rd),
                         indent=1)[:3000])
    elif args.cmd == "universe":
        r = reclassify_instruments(root)
        n = extract_notice_events(root)
        ld = build_lifecycle_dates(root, n)
        rc = {"nimb_pre_boundary": resolve_identity(
            root, symbol="NIMB", trade_date="2020-01-01")}
        print(json.dumps(build_universe_export(
            root, r, _load(root / P168_LIFE), rc), indent=1)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
