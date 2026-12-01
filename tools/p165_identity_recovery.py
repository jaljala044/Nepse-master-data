#!/usr/bin/env python3
"""P165 — security identity recovery & admission readiness.

Converts P164 document-review findings plus NEPSE security-master
(classification) evidence into staged, hash-bound admission
candidates. Read-only over all upstream artifacts; writes only new
P165 evidence outputs. No admissions, no lifecycle promotions,
`admitted_records=0`.

Subcommands (or `all`):
  facts      recovered listing/trading/successor events (T01/T02/T03)
  isin       ISIN format + ISO-6166 check-digit validation (T04)
  ocr        unreadable-document recovery attempt record (T05)
  stage      security-master-schema staged corrections (T06)
  requests   hash-bound independent review requests (T07)
  readiness  eligible-record scoping + Agent-2 note (T08)

Calendar conversion uses `nepali-datetime` (deterministic
calendar-table driven — NOT an estimate). Each conversion records the
library version, supported range check, and independent corroboration
where available (NEPSE classification AD dates, fixed anchors).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

TOOL_VERSION = "p165.v1"
METHODOLOGY_VERSION = "p165.v1"

MASTER_CSV = "evidence/security_identity_lifecycle_master_2026-11-29.csv"
CLASSIFICATION_JSON = ("evidence/pr469_baseline/"
                       "nepse_security_classification_parsed-"
                       "classification.json")
BASELINE_MANIFEST = "evidence/pr469_baseline_manifest.json"
P164_REVIEW = "evidence/p164_listing_isin_review.json"
P164_INDEX = "evidence/p164_listing_isin_evidence_index.csv"

MASTER_FIELDS = [
    "security_id", "symbol", "isin", "instrument_type",
    "permitted_to_trade", "active_status",
    "classification_trading_start_date", "lifecycle_valid_from",
    "lifecycle_valid_to", "lifecycle_evidence_status",
    "lifecycle_evidence_uri", "first_executed_trade_date",
    "lifecycle_event_count",
]

# Symbols whose listing/commencement dates P164 left unresolved.
UNRESOLVED_LISTING = ["BPCL", "CBBL", "MNBBL", "SADBL"]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_obj(obj) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":"))
        .encode()).hexdigest()


def _load(path: Path):
    return json.loads(Path(path).read_text())


# ---------------------------------------------------------------- ISIN --

def isin_valid(isin: str) -> bool:
    """ISO 6166 format + Luhn check digit. Letters expand A=10..Z=35;
    digits at even positions counting from the right (rightmost = 1)
    are doubled. Validated against US0378331005 / GB00B03MLX29."""
    if not isin or len(isin) != 12:
        return False
    s = "".join(str(ord(c) - 55) if c.isalpha() else c
                for c in isin.upper())
    if not s.isdigit():
        return False
    digs = [int(c) for c in s]
    n = len(digs)
    total = 0
    for i, d in enumerate(digs):
        pos = n - i
        if pos % 2 == 0:
            d *= 2
            if d > 9:
                d = (d // 10) + (d % 10)
        total += d
    return total % 10 == 0


# ------------------------------------------------------- BS -> AD ------

def bs_to_ad(bs: str):
    """Convert 'YYYY/MM/DD' or 'YYYY-MM-DD' BS date to AD ISO date.

    Returns dict {bs, ad, method, verified} or {error}. The converter
    is deterministic calendar-table data (nepali-datetime), range-
    checked — never an estimate. `verified` is set only when an
    independent corroborating AD date exists (NEPSE classification
    tradingStartDate/listingDate or fixed anchors)."""
    m = re.fullmatch(r"(\d{4})[/\-](\d{1,2})[/\-](\d{1,2})", bs.strip())
    if not m:
        return {"bs": bs, "error": "unparseable_bs_date"}
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        import nepali_datetime as nd
    except ImportError:
        return {"bs": bs, "error": "nepali_datetime_not_installed"}
    try:
        ver = importlib.metadata.version("nepali-datetime")
    except importlib.metadata.PackageNotFoundError:
        ver = "unknown"
    try:
        ad = nd.date(y, mo, d).to_datetime_date().isoformat()
    except Exception as exc:
        return {"bs": bs, "error": f"conversion_failed:{type(exc).__name__}"}
    # fixed anchors: 2000-01-01 BS == 1943-04-14 AD is a universally
    # documented epoch; sanity-range gate rejects out-of-calendar input
    anchor_ok = nd.date(2000, 1, 1).to_datetime_date().isoformat() \
        == "1943-04-14"
    if not anchor_ok:
        return {"bs": bs, "error": "converter_anchor_validation_failed"}
    return {"bs": bs, "ad": ad, "method": "nepali-datetime",
            "library_version": ver, "anchor_validated": True,
            "verified": False}  # caller sets verified on corroboration


# ------------------------------------------------------------- facts ---

def _p164_docs(review: dict, symbol: str, cls: str) -> list[dict]:
    return [d for d in review["documents"]
            if d["symbol"] == symbol and d["classification"] == cls]


def _event_from_docs(symbol: str, kind: str, docs: list[dict],
                     pattern_bs: str, semantics: str) -> dict | None:
    """Extract a dated event verbatim from P164 DIRECT docs."""
    seen = {}
    rx = re.compile(pattern_bs)
    for d in docs:
        for h in d["evidence"]:
            m = rx.search(h["excerpt"])
            if m:
                seen.setdefault(m.group(1), {
                    "bs_date": m.group(1),
                    "reference_id": d["reference_id"],
                    "document_sha256": d["document_sha256"],
                    "page": h["page"], "excerpt": h["excerpt"],
                    "document_date": d["document_date"],
                    "semantics": semantics})
    evs = list(seen.values())
    return {"symbol": symbol, "event_kind": kind,
            "occurrences": evs, "distinct_bs_dates":
            sorted({e["bs_date"] for e in evs})} if evs else None


def build_facts(root: Path, review_path: Path) -> dict:
    review = _load(review_path)
    cls_rows = {r["symbol"]: r for r in _load(root / CLASSIFICATION_JSON)}
    master = {r["symbol"]: r
              for r in csv.DictReader(open(root / MASTER_CSV))}

    events = []
    # ALICL: listing date and trading commencement are SEPARATE events
    alicl_docs = _p164_docs(review, "ALICL", "DIRECT_PRIMARY_EVIDENCE")
    listing = _event_from_docs(
        "ALICL", "listing_on_nepse", alicl_docs,
        r"listed on Nepal Stock Exchange on date\s*(\d{4}/\d{1,2}/\d{1,2})",
        "exchange_listing_effective_date")
    trading = _event_from_docs(
        "ALICL", "share_trading_commencement", alicl_docs,
        r"trading\s+on date\s*(\d{4}/\d{1,2}/\d{1,2})",
        "first_share_trading_commencement")
    for kind, ev in (("listing_on_nepse", listing),
                     ("share_trading_commencement", trading)):
        if ev:
            for e in ev["occurrences"]:
                conv = bs_to_ad(e["bs_date"])
                e["ad_conversion"] = conv
            events.append(ev)
    # HBL: successor-share listing (Civil Bank merger) — distinct from
    # HBL's own 1988 listing / 2007 trading start. Corporate-action
    # semantics; Agent-4 owns CA evidence — staged as fact only.
    hbl_docs = _p164_docs(review, "HBL", "DIRECT_PRIMARY_EVIDENCE")
    hbl = _event_from_docs(
        "HBL", "successor_share_listing", hbl_docs,
        r"were listed on\s*(\d{4}/\d{1,2}/\d{1,2})",
        "merger_successor_shares_listed_on_nepse")
    if hbl:
        for e in hbl["occurrences"]:
            e["ad_conversion"] = bs_to_ad(e["bs_date"])
            e["counterparty"] = "erstwhile Civil Bank Limited"
        events.append(hbl)

    # NEPSE classification listing/trading dates for the four symbols
    # P164 could not resolve from filings — authenticated upstream
    # capture (SHA256-indexed), staged as candidates pending circular.
    classification_facts = []
    for sym in UNRESOLVED_LISTING + ["ALICL", "HBL"]:
        row = cls_rows.get(sym)
        if not row:
            continue
        mrow = master.get(sym, {})
        classification_facts.append({
            "symbol": sym,
            "nepse_listing_date": row.get("listingDate"),
            "nepse_trading_start_date":
                str(row.get("tradingStartDate") or "")[:10],
            "master_classification_trading_start_date":
                mrow.get("classification_trading_start_date", ""),
            "p164_filing_direct_evidence":
                sym in {"ALICL", "HBL"},
            "status": "candidate_requires_dedicated_circular"
            if sym in UNRESOLVED_LISTING else "cross_checked",
        })

    # cross-check conversions vs NEPSE AD dates
    cross = []
    for ev in events:
        sym = ev["symbol"]
        crow = cls_rows.get(sym, {})
        for e in ev["occurrences"]:
            ad = e["ad_conversion"].get("ad")
            for fld, val in (("listingDate", crow.get("listingDate")),
                             ("tradingStartDate",
                              str(crow.get("tradingStartDate")
                                  or "")[:10])):
                if ad and val:
                    cross.append({
                        "symbol": sym, "event_kind": ev["event_kind"],
                        "bs_date": e["bs_date"], "ad_converted": ad,
                        "nepse_field": fld, "nepse_ad": val,
                        "agreement": ad == val})
    for c in cross:
        # verified only when conversion reproduces an independent AD
        for ev in events:
            for e in ev["occurrences"]:
                if e["bs_date"] == c["bs_date"] and \
                        ev["symbol"] == c["symbol"]:
                    e["ad_conversion"]["verified"] = c["agreement"]

    return {
        "facts_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "p164_review_source": str(review_path),
        "events": events,
        "classification_facts": classification_facts,
        "conversion_cross_checks": cross,
        "admitted_records": 0,
    }


# ---------------------------------------------------------------- ISIN --

def build_isin(root: Path, review_path: Path) -> dict:
    review = _load(review_path)
    unresolved = sorted({u["symbol"] for u in
                         review["unresolved_facts"]
                         if u["fact"] == "isin_assignment_or_value"})
    manifest = _load(root / BASELINE_MANIFEST)
    cls_art = manifest["artifacts"]["classification_parsed"]
    cls_rows = {r["symbol"]: r
                for r in _load(root / CLASSIFICATION_JSON)}
    master = {r["symbol"]: r
              for r in csv.DictReader(open(root / MASTER_CSV))}

    rows = []
    conflicts = []
    for sym in unresolved:
        m = master.get(sym, {})
        c = cls_rows.get(sym, {})
        isin = m.get("isin", "")
        cisin = c.get("isin", "")
        row = {
            "symbol": sym,
            "security_id": m.get("security_id", ""),
            "isin_master": isin,
            "isin_classification": cisin,
            "master_matches_classification": isin == cisin,
            "isin_format_12char": bool(re.fullmatch(
                r"[A-Z]{2}[A-Z0-9]{9}[0-9]", isin or "")),
            "iso6166_check_digit_valid": isin_valid(isin),
            "instrument_type": m.get("instrument_type", ""),
            "active_status": m.get("active_status", ""),
            "permitted_to_trade": m.get("permitted_to_trade", ""),
            "isin_effective_date": None,
            "isin_effective_date_status":
                "not_present_in_sources",
            "provenance": {
                "master_csv": MASTER_CSV,
                "classification_source": cls_art["source_path"],
                "classification_sha256": cls_art["sha256"],
                "upstream_commit": cls_art["commit"],
            },
            "status": "validated_candidate_pending_review",
        }
        rows.append(row)
        if isin != cisin:
            conflicts.append({"symbol": sym, "master_isin": isin,
                              "classification_isin": cisin})
    return {
        "isin_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "symbols_expected": len(unresolved),
        "symbols_validated": sum(
            1 for r in rows if r["master_matches_classification"]
            and r["iso6166_check_digit_valid"]),
        "conflicts": conflicts,
        "rows": rows,
        "note": ("ISINs originate from the pinned NEPSE security-"
                 "classification capture (SHA256-indexed). They are "
                 "format/check-digit validated and master-consistent, "
                 "but carry no assignment effective date in source — "
                 "historical identity continuity remains unproven."),
        "admitted_records": 0,
    }


# ----------------------------------------------------------------- OCR --

def build_ocr(root: Path, review_path: Path) -> dict:
    review = _load(review_path)
    docs = [d for d in review["documents"]
            if d["classification"] == "UNREADABLE_OR_INCOMPLETE"]
    return {
        "ocr_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "method": ("macOS Vision OCR via tools/cdsc_pdf_ocr.swift at "
                   "200 and 300 dpi on the original payloads; original "
                   "SHA-256 preserved (payloads untouched)."),
        "attempts": [{
            "symbol": d["symbol"],
            "reference_id": d["reference_id"],
            "document_sha256": d["document_sha256"],
            "result": "still_unreadable",
            "detail": ("scanned Nepali-language interim financial "
                       "statements; Vision OCR output remained "
                       "encoding-garbled at 200/300 dpi — no ISIN or "
                       "listing fact could be verified against source "
                       "pages"),
        } for d in docs],
        "documents": len(docs),
        "recovered_facts": 0,
        "admitted_records": 0,
    }


# ---------------------------------------------------------------- stage -

def build_stage(root: Path, facts: dict, isin: dict) -> dict:
    """Proposed master rows in the existing schema. Canonical CSV is
    NOT modified — this is a staged candidate artifact."""
    master = {r["symbol"]: r
              for r in csv.DictReader(open(root / MASTER_CSV))}
    staged = []
    # identity evidence upgrades for ISIN-validated symbols
    for row in isin["rows"]:
        sym = row["symbol"]
        base = dict(master.get(sym, {}))
        if not base:
            continue
        base["lifecycle_evidence_status"] = "staged_candidate_unverified"
        base["lifecycle_evidence_uri"] = (
            "evidence/p165_isin_validation_2026-12-01.json")
        staged.append({"symbol": sym, "change": "isin_evidence_binding",
                       "row": base})
    # listing/trading date candidates from NEPSE classification for the
    # four unresolved symbols (dedicated circular still required)
    for cf in facts["classification_facts"]:
        sym = cf["symbol"]
        if sym not in UNRESOLVED_LISTING:
            continue
        base = dict(master.get(sym, {}))
        if not base:
            continue
        base["classification_trading_start_date"] = \
            cf["nepse_trading_start_date"] or \
            base.get("classification_trading_start_date", "")
        base["lifecycle_evidence_status"] = "staged_candidate_unverified"
        base["lifecycle_evidence_uri"] = (
            "evidence/p165_recovered_identity_facts_2026-12-01.json")
        staged.append({"symbol": sym,
                       "change": "listing_trading_date_candidate",
                       "row": base})
    # ALICL direct-evidence dates (doc-stated BS + converted AD)
    for ev in facts["events"]:
        if ev["symbol"] != "ALICL":
            continue
        base = dict(master.get("ALICL", {}))
        if not base:
            continue
        ad = ev["occurrences"][0]["ad_conversion"].get("ad", "")
        if ev["event_kind"] == "listing_on_nepse" and ad:
            base["classification_trading_start_date"] = ad
        base["lifecycle_evidence_status"] = "staged_candidate_unverified"
        base["lifecycle_evidence_uri"] = (
            "evidence/p165_recovered_identity_facts_2026-12-01.json")
        staged.append({"symbol": "ALICL",
                       "change": f"{ev['event_kind']}_candidate",
                       "row": base})
    return {
        "stage_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "canonical_master_modified": False,
        "staged_rows": staged,
        "admitted_records": 0,
    }


# ------------------------------------------------------------ requests -

def _request_id(symbol: str, field: str, value: str) -> str:
    return "p165-" + _sha256_obj(
        {"s": symbol, "f": field, "v": value})[:16]


def build_requests(facts: dict, isin: dict, stage: dict) -> dict:
    sid_by_symbol = {s["symbol"]: (s["row"].get("security_id") or "")
                     for s in stage["staged_rows"]}
    requests = []
    for ev in facts["events"]:
        for e in ev["occurrences"]:
            conv = e["ad_conversion"]
            rec = {
                "request_id": _request_id(
                    ev["symbol"], ev["event_kind"], e["bs_date"]),
                "kind": "identity_lifecycle_admission_request",
                "status": "PENDING_INDEPENDENT_REVIEW",
                "record_key": {
                    "symbol": ev["symbol"],
                    "field": ev["event_kind"],
                    "security_id": sid_by_symbol.get(ev["symbol"], ""),
                },
                "event_semantics": e["semantics"],
                "proposed_value": {
                    "bs_date_verbatim": e["bs_date"],
                    "ad_date": conv.get("ad"),
                    "conversion_verified": conv.get("verified", False),
                    "conversion_method": conv.get("method"),
                },
                "counterparty": e.get("counterparty"),
                "evidence": [{
                    "p164_reference_id": e["reference_id"],
                    "document_sha256": e["document_sha256"],
                    "page": e["page"],
                    "excerpt": e["excerpt"],
                    "document_date": e["document_date"],
                }],
                "methodology_version": METHODOLOGY_VERSION,
                "admitted_records": 0,
            }
            rec["evidence_sha256"] = _sha256_obj(
                {"record_key": rec["record_key"],
                 "proposed_value": rec["proposed_value"],
                 "event_semantics": rec["event_semantics"],
                 "evidence": rec["evidence"],
                 "methodology_version": rec["methodology_version"]})
            requests.append(rec)
    # ISIN validation requests (evidence binding, not new values)
    for row in isin["rows"]:
        rec = {
            "request_id": _request_id(row["symbol"], "isin", row["isin_master"]),
            "kind": "identity_lifecycle_admission_request",
            "status": "PENDING_INDEPENDENT_REVIEW",
            "record_key": {"symbol": row["symbol"],
                           "field": "isin",
                           "security_id": row["security_id"]},
            "event_semantics": "isin_assignment_evidence_binding",
            "proposed_value": {
                "isin": row["isin_master"],
                "iso6166_check_digit_valid":
                    row["iso6166_check_digit_valid"],
                "isin_effective_date": None,
            },
            "evidence": [{
                "source": row["provenance"]["classification_source"],
                "sha256": row["provenance"]["classification_sha256"],
                "upstream_commit":
                    row["provenance"]["upstream_commit"],
            }],
            "methodology_version": METHODOLOGY_VERSION,
            "admitted_records": 0,
        }
        rec["evidence_sha256"] = _sha256_obj(
            {"record_key": rec["record_key"],
             "proposed_value": rec["proposed_value"],
             "event_semantics": rec["event_semantics"],
             "evidence": rec["evidence"],
             "methodology_version": rec["methodology_version"]})
        requests.append(rec)
    return {
        "requests_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "requests": requests,
        "note": ("Requests bind exact proposed values, original "
                 "records, evidence hashes, event semantics and "
                 "methodology version for INDEPENDENT human review. "
                 "No self-approval; nothing is admitted by this "
                 "artifact."),
        "admitted_records": 0,
    }


def verify_request_integrity(request: dict) -> list[str]:
    """Recompute the evidence binding; any tampering -> errors."""
    errors = []
    if not request.get("evidence"):
        errors.append("missing_provenance")
    if not request.get("methodology_version"):
        errors.append("missing_methodology_version")
    expect = _sha256_obj(
        {"record_key": request.get("record_key"),
         "proposed_value": request.get("proposed_value"),
         "event_semantics": request.get("event_semantics"),
         "evidence": request.get("evidence"),
         "methodology_version": request.get("methodology_version")})
    if request.get("evidence_sha256") != expect:
        errors.append("evidence_sha256_mismatch")
    pv = request.get("proposed_value") or {}
    if "isin" in pv and not isin_valid(pv["isin"]):
        errors.append("isin_check_digit_invalid")
    return errors


# ------------------------------------------------------------ readiness -

def build_readiness(requests: dict, facts: dict, isin: dict) -> dict:
    eligible = [r for r in requests["requests"]
                if verify_request_integrity(r) == []]
    blocked = [r["request_id"] for r in requests["requests"]
               if verify_request_integrity(r)]
    return {
        "readiness_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "eligible_for_independent_review": len(eligible),
        "requests_failing_integrity": blocked,
        "scoping": {
            "unresolved_isin_symbols": isin["symbols_expected"],
            "unresolved_listing_symbols": UNRESOLVED_LISTING,
            "unreadable_documents": 3,
            "policy": ("Unresolved identities restrict ONLY the "
                       "affected securities/records; unrelated "
                       "validated datasets (OHLCV tiers, floorsheet, "
                       "calendar) are unaffected."),
        },
        "agent2_coordination": (
            "Application consumers should treat all P165 staged "
            "values as PENDING_INDEPENDENT_REVIEW — no ISIN, listing "
            "date or lifecycle field may be consumed until a human "
            "approval artifact exists. ALICL has doc-stated listing "
            "(2067/01/03 BS) and trading-commencement (2067/01/29 BS) "
            "events that must remain semantically separate; HBL "
            "successor-share listing is a corporate-action fact owned "
            "by Agent-4 evidence, not an HBL lifecycle change."),
        "admitted_records": 0,
    }


# ------------------------------------------------------------------ CLI --

def _write(out: Path, name: str, obj) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(json.dumps(obj, indent=1, sort_keys=True)
                            + "\n")


def run_all(root: Path, stamp: str, out_dir: Path) -> dict:
    review_path = root / P164_REVIEW
    facts = build_facts(root, review_path)
    isin = build_isin(root, review_path)
    ocr = build_ocr(root, review_path)
    stage = build_stage(root, facts, isin)
    requests = build_requests(facts, isin, stage)
    readiness = build_readiness(requests, facts, isin)
    suffix = f"_{stamp}"
    _write(out_dir, f"p165_recovered_identity_facts{suffix}.json", facts)
    _write(out_dir, f"p165_isin_validation{suffix}.json", isin)
    _write(out_dir, f"p165_ocr_recovery{suffix}.json", ocr)
    _write(out_dir, f"p165_staged_identity_corrections{suffix}.json",
           stage)
    _write(out_dir, f"p165_admission_requests{suffix}.json", requests)
    _write(out_dir, f"p165_release_readiness{suffix}.json", readiness)
    # canonical (latest) copies
    for name in ("p165_recovered_identity_facts",
                 "p165_isin_validation", "p165_ocr_recovery",
                 "p165_staged_identity_corrections",
                 "p165_admission_requests", "p165_release_readiness"):
        src = out_dir / f"{name}{suffix}.json"
        (out_dir / f"{name}.json").write_bytes(src.read_bytes())
    return {"stamp": stamp,
            "events": sum(len(e["occurrences"]) for e in facts["events"]),
            "isin_validated": isin["symbols_validated"],
            "requests": len(requests["requests"]),
            "eligible": readiness["eligible_for_independent_review"],
            "admitted_records": 0}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("facts", "isin", "ocr", "stage", "requests",
                 "readiness", "all"):
        sp = sub.add_parser(name)
        sp.add_argument("--root", default=".")
        sp.add_argument("--stamp", default=None)
        sp.add_argument("--out-dir", default="evidence")
        sp.set_defaults(fn=name)
    args = ap.parse_args()
    root = Path(args.root)
    stamp = args.stamp or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d")
    if args.cmd == "all":
        print(json.dumps(run_all(root, stamp, Path(args.out_dir)),
                         indent=1))
        return 0
    review_path = root / P164_REVIEW
    if args.cmd == "facts":
        obj = build_facts(root, review_path)
    elif args.cmd == "isin":
        obj = build_isin(root, review_path)
    elif args.cmd == "ocr":
        obj = build_ocr(root, review_path)
    elif args.cmd == "requests":
        f = build_facts(root, review_path)
        i = build_isin(root, review_path)
        s = build_stage(root, f, i)
        obj = build_requests(f, i, s)
    elif args.cmd == "readiness":
        f = build_facts(root, review_path)
        i = build_isin(root, review_path)
        s = build_stage(root, f, i)
        r = build_requests(f, i, s)
        obj = build_readiness(r, f, i)
    else:  # stage
        f = build_facts(root, review_path)
        i = build_isin(root, review_path)
        obj = build_stage(root, f, i)
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = {"facts": "p165_recovered_identity_facts",
            "isin": "p165_isin_validation",
            "ocr": "p165_ocr_recovery",
            "stage": "p165_staged_identity_corrections",
            "requests": "p165_admission_requests",
            "readiness": "p165_release_readiness"}[args.cmd]
    _write(out, f"{name}_{stamp}.json", obj)
    print(json.dumps({"written": f"{name}_{stamp}.json",
                      "admitted_records": 0}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
