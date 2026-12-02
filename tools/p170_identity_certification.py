#!/usr/bin/env python3
"""P170 — historical identity certification.

T01 hardened resolver (8 distinct decision states; identity resolution
never authorizes a historical price observation),
T02 notice-OCR lifecycle extraction (Vision OCR artifacts preserved),
T03 Agent-4 predecessor dependency spec,
T04 final instrument classification (NEPSE securityName authoritative),
T05 Agent-7 G5 reconstruction-violation reassessment,
T06 consolidated review packages (P165+P168/P169, deduped),
T07 Agent-8 canonical-release engine integration test.

All outputs are review-only candidates: admitted_records=0.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

TOOL_VERSION = "p170-identity-certification-1.0.0"
STAMP = "2026-12-02"
ADMITTED = 0

ROOT = Path(__file__).resolve().parent.parent
P167_EXTRACT = Path("evidence/p167_security_master_extract.json")
P168_IDENT = Path("evidence/p168_security_identities.json")
P168_LIFE = Path("evidence/p168_lifecycle_universe.json")
P168_CLASS = Path("evidence/p169_instrument_classification.json")
P168_REQ = Path("evidence/p168_admission_requests.json")
P169_REQ = Path("evidence/p169_admission_requests_v2_2026-12-02.json")
P165_REQ = Path("evidence/p165_admission_requests.json")
P169_PREDEC = Path("evidence/p169_predecessor_investigation_2026-12-02.json")
P169_PDF = Path("evidence/p169_notice_pdf_extraction.json")
P169_DETAILS_MANIFEST = Path("evidence/p169_incremental/raw/nepse_details_manifest.json")
P169_DETAILS_DIR = Path("evidence/p169_incremental/raw/nepse_details")
P315_SHARDS = [Path(f"evidence/p315_recovery_candidates_{y}_2026-12-01.json")
               for y in range(2015, 2021)] + \
              [Path(f"evidence/p315_recovery_candidates_{y}_2026-12-01.json")
               for y in range(2021, 2027)]
NIMB_BOUNDARY = "2023-02-23"
OCR_DIR = Path("evidence/p170_notice_ocr")


def _load(p):
    return json.loads(Path(p).read_text())


def _write(out_dir, name, obj):
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(obj, indent=1, sort_keys=True) + "\n"
    (out_dir / name).write_text(payload)
    return name


def _sha(b):
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- T01 ----

DECISIONS = [
    "IDENTITY_RESOLVED",
    "HISTORICAL_ELIGIBILITY_VERIFIED",
    "EFFECTIVE_DATE_UNKNOWN",
    "SUSPENDED",
    "DELISTED",
    "PRE_LISTING",
    "AMBIGUOUS",
    "BLOCKED",
]


def certified_resolve(root: Path, symbol=None, security_id=None,
                      trade_date=None) -> dict:
    """T01 — hardened date-specific identity resolver.

    Decision semantics (fail-closed):
      IDENTITY_RESOLVED               anchor found; says nothing about
                                      price eligibility.
      HISTORICAL_ELIGIBILITY_VERIFIED anchor found AND trade_date valid
                                      AND verified effective dates AND
                                      lifecycle state permits trading
                                      on trade_date.
      EFFECTIVE_DATE_UNKNOWN          anchor found but no verified
                                      effective-dated lifecycle record.
      SUSPENDED / DELISTED            verified lifecycle state at td.
      PRE_LISTING                     td before verified listing/trade
                                      start.
      AMBIGUOUS                       symbol -> >1 identity.
      BLOCKED                         unknown symbol/id, predecessor
                                      boundary, malformed input.
    Identity resolution alone NEVER authorizes a historical price
    observation — only HISTORICAL_ELIGIBILITY_VERIFIED does, and only
    where verified effective dates exist.
    """
    root = Path(root)
    ident = _load(root / P168_IDENT)
    life_recs = _load(root / P168_LIFE)["records"]
    life = {r["symbol"]: r for r in life_recs}
    sym = (symbol or "").strip().upper() or None
    sid = str(security_id).strip() if security_id else None
    td = (trade_date or "").strip() or None
    if td:
        try:
            from datetime import date as _date
            _date.fromisoformat(td)
        except ValueError:
            return {"decision": "BLOCKED", "symbol": sym,
                    "errors": ["invalid_calendar_date"],
                    "admitted_records": 0}

    id_index = {i["security_id"]: i for i in ident["identities"]}
    sym_index = defaultdict(list)
    for i in ident["identities"]:
        for s in i["all_symbols"]:
            sym_index[s].append(i)

    anchor, errs = None, []
    if sid:
        anchor = id_index.get(sid)
        if anchor is None:
            errs.append("unknown_security_id")
        elif sym and sym not in anchor["all_symbols"]:
            return {"decision": "BLOCKED", "symbol": sym,
                    "security_id": sid,
                    "errors": ["symbol_security_id_mismatch"],
                    "admitted_records": 0}
    if sym and anchor is None and not sid:
        matches = sym_index.get(sym, [])
        if not matches:
            return {"decision": "BLOCKED", "symbol": sym,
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
        return {"decision": "BLOCKED", "symbol": sym, "security_id": sid,
                "errors": errs or ["no_anchor"], "admitted_records": 0}

    eff_sym = sym or anchor["canonical_symbol"]

    # predecessor boundary (P137 NIMB)
    if anchor["security_id"] == "132" and td and td < NIMB_BOUNDARY:
        return {"decision": "BLOCKED", "symbol": eff_sym,
                "security_id": "132", "trade_date": td,
                "detail": "predecessor identity unresolved (P137/P169 "
                          "Agent-4 dependency)", "admitted_records": 0}

    l = life.get(eff_sym, {})
    status = str(l.get("lifecycle_state_candidate") or "").lower()
    start = l.get("trading_start_date") or l.get("listing_date")
    start_ok = bool(start) and str(start)[:10] != "None"

    if td and start_ok and td < str(start)[:10]:
        return {"decision": "PRE_LISTING", "symbol": eff_sym,
                "security_id": anchor["security_id"], "trade_date": td,
                "earliest_supported": str(start)[:10],
                "admitted_records": 0}

    base = {"symbol": eff_sym,
            "security_id": anchor["security_id"],
            "isin": anchor.get("isin"),
            "instrument_class": anchor.get("instrument_class"),
            "trade_date": td,
            "admitted_records": 0}

    if status in ("suspended", "suspended_candidate") or \
            l.get("active_status") == "S":
        return {**base, "decision": "SUSPENDED",
                "detail": "suspension state; requires verified "
                          "suspension/resumption dates for td",
                "admitted_records": 0}
    if status in ("delisted", "delisted_candidate") or \
            l.get("active_status") == "D":
        # delisted securities may still have valid pre-delist history;
        # without a verified delist date we cannot decide per-td.
        if l.get("delisting_date_verified"):
            dd = str(l["delisting_date_verified"])[:10]
            if td and td >= dd:
                return {**base, "decision": "DELISTED",
                        "delisting_date": dd, "admitted_records": 0}
        return {**base, "decision": "EFFECTIVE_DATE_UNKNOWN",
                "detail": "delisted instrument; no verified "
                          "delisting date -> per-date eligibility "
                          "undecidable", "admitted_records": 0}
    if not td:
        return {**base, "decision": "IDENTITY_RESOLVED",
                "detail": "no trade_date supplied; identity only, "
                          "no eligibility claim", "admitted_records": 0}
    if not start_ok:
        return {**base, "decision": "EFFECTIVE_DATE_UNKNOWN",
                "detail": "no verified listing/trading-start date",
                "admitted_records": 0}
    # active + verified start + td >= start: still requires verified
    # lifecycle (no suspension gaps); conservative -> verified only
    # when lifecycle_state_candidate explicitly eligible AND dates
    # are verified-flagged.
    if l.get("dates_verified") and status in (
            "eligible_trading_candidate", "verified_eligible"):
        return {**base, "decision": "HISTORICAL_ELIGIBILITY_VERIFIED",
                "earliest_supported": str(start)[:10],
                "admitted_records": 0}
    return {**base, "decision": "EFFECTIVE_DATE_UNKNOWN",
            "detail": "identity resolved; lifecycle effective dates "
                      "not verified for td", "admitted_records": 0}


def build_resolver_report(root: Path, out_dir: Path) -> dict:
    """T01 — run certified_resolve over the missing-identity register,
    a boundary sample and a resolved sample; report state counts."""
    root = Path(root)
    ident = _load(root / P168_IDENT)
    missing = _load(root / P169_PREDEC)
    miss_syms = [r["symbol"] for r in missing["records"]
                 if r.get("status") != "malformed"]
    # sample: every missing-identity symbol (blocked expected), NIMB
    # boundary cases, and first 40 identities by id for coverage.
    cases = [{"symbol": s, "trade_date": "2018-06-15"} for s in miss_syms]
    cases += [{"symbol": "NIMB", "trade_date": "2018-06-15"},
              {"symbol": "NIMB", "trade_date": "2023-03-01"},
              {"symbol": "NIMB", "security_id": "132",
               "trade_date": "2023-03-01"}]
    for i in ident["identities"][:40]:
        cases.append({"symbol": i["canonical_symbol"],
                      "trade_date": "2018-06-15"})
        cases.append({"symbol": i["canonical_symbol"]})
    results = [certified_resolve(root, **c) for c in cases]
    counts = Counter(r["decision"] for r in results)
    report = {
        "admitted_records": ADMITTED,
        "resolver_version": TOOL_VERSION,
        "semantics": ("IDENTITY_RESOLVED never authorizes a price "
                      "observation; only HISTORICAL_ELIGIBILITY_VERIFIED "
                      "does, and only with verified effective dates."),
        "cases": len(results),
        "decision_counts": dict(counts),
        "results": results,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write(out_dir, "p170_hardened_resolver_2026-12-02.json", report)
    return report


# ---------------------------------------------------------------- T02 ----

LIFECYCLE_KW = re.compile(
    r"(listing|trading|suspend|resume|resume|delist|merger|acquisition|"
    r"subdivision|right share|bonus|dividend|symbol change|ticker)",
    re.IGNORECASE)
BS_DATE = re.compile(r"(\d{4})[/.-](\d{1,2})[/.-](\d{1,2})")
AD_DATE = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")


def build_ocr_extraction(root: Path, out_dir: Path) -> dict:
    """T02 — ingest Vision OCR artifacts copied into the repo, extract
    lifecycle keyword hits with page references. OCR text is
    unverified; hits are candidates, never confirmed events."""
    root = Path(root)
    docs = []
    for res_path in sorted((root / OCR_DIR).glob("*/ocr_result.json")):
        res = _load(res_path)
        doc_dir = res_path.parent
        pages = []
        hits = []
        for txt in sorted(doc_dir.glob("page_*.txt")):
            text = txt.read_text(errors="replace")
            page_no = int(re.search(r"(\d+)", txt.stem).group(1))
            pages.append({"page": page_no, "chars": len(text),
                          "sha256": _sha(text.encode())})
            for m in LIFECYCLE_KW.finditer(text):
                s = max(0, m.start() - 80)
                e = min(len(text), m.end() + 80)
                hits.append({"page": page_no, "keyword": m.group(0),
                             "context": " ".join(text[s:e].split())})
        dates = []
        for txt in sorted(doc_dir.glob("page_*.txt")):
            text = txt.read_text(errors="replace")
            for pat in (BS_DATE, AD_DATE):
                for m in pat.finditer(text):
                    dates.append({"page": int(re.search(r"(\d+)", txt.stem).group(1)),
                                  "raw": m.group(0)})
        docs.append({
            "doc": doc_dir.name,
            "source_pdf": res.get("source_pdf"),
            "source_sha256": res.get("source_sha256"),
            "pages": pages,
            "keyword_hits": len(hits),
            "sample_hits": hits[:10],
            "date_mentions": dates[:20],
            "ocr_languages": res.get("recognition_languages"),
        })
    out = {
        "admitted_records": ADMITTED,
        "ocr_version": TOOL_VERSION,
        "method": ("macOS Vision VNRecognizeTextRequest @300dpi on "
                   "rendered PDF pages; en-US only (ne-NP/hi-IN "
                   "unavailable on this host); original bytes "
                   "hash-preserved; keyword hits are UNVERIFIED "
                   "candidates requiring human review"),
        "documents": docs,
        "documents_processed": len(docs),
        "total_keyword_hits": sum(d["keyword_hits"] for d in docs),
        "confirmed_lifecycle_events": 0,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write(out_dir, "p170_notice_ocr_extraction_2026-12-02.json", out)
    return out


# ---------------------------------------------------------------- T03 ----

def build_agent4_dependencies(root: Path, out_dir: Path) -> dict:
    """T03 — exact historical-identity + corporate-action dependency
    spec for Agent 4 covering the traded predecessor candidates."""
    root = Path(root)
    pred = _load(root / P169_PREDEC)
    traded = [r for r in pred["records"]
              if r.get("status") == "floorsheet_traded_predecessor_candidate"]
    deps = []
    for r in traded:
        deps.append({
            "symbol": r["symbol"],
            "requested_evidence": [
                "predecessor security_id (NEPSE/CDSC historical)",
                "predecessor ISIN if issued",
                "identity validity interval (valid_from/valid_to BS+AD)",
                "corporate action linking predecessor->successor "
                "(merger/conversion/demerger) with effective date",
                "successor security_id for cross-check",
            ],
            "known_context": {
                "security_ids_observed": r.get("security_ids_observed"),
                "unresolved_pairs": r.get("unresolved_pairs"),
                "floorsheet_first_trade": r.get("floorsheet_first_trade"),
                "floorsheet_last_trade": r.get("floorsheet_last_trade"),
                "floorsheet_sessions": r.get("floorsheet_sessions"),
            },
            "blocks": "Agent-1 OHLCV pairs for this symbol pre-cutover",
            "status": "AWAITING_AGENT4_CORPORATE_ACTION_EVIDENCE",
        })
    out = {
        "admitted_records": ADMITTED,
        "dependency_spec_version": TOOL_VERSION,
        "owner": "agent4",
        "coordination_note": ("Agent 3 does not acquire corporate-action "
                              "evidence; this spec hands off exact "
                              "fields needed to resolve predecessor "
                              "identities for the 21 floorsheet-traded "
                              "candidates."),
        "dependencies": deps,
        "dependency_count": len(deps),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write(out_dir, "p170_agent4_predecessor_dependencies_2026-12-02.json",
           out)
    return out


# ---------------------------------------------------------------- T04 ----

PROMOTER_RE = re.compile(r"\b(promoter|promotor)\b", re.IGNORECASE)
# NEPSE securityName misspellings observed in authoritative metadata
# ("Promoer Share", "Prmoter Share") — still issuer-declared promoter
# instruments; classified with misspelling noted, never by suffix.
PROMOTER_LOOSE_RE = re.compile(r"promot|prmot|promoer|prmoter",
                               re.IGNORECASE)


def build_final_classification(root: Path, out_dir: Path) -> dict:
    """T04 — resolve remaining unclassified via NEPSE securityName
    (authoritative issuer metadata already captured; no suffix
    inference)."""
    root = Path(root)
    cls = _load(root / P168_CLASS)
    records = []
    newly = 0
    for r in cls["records"]:
        r = dict(r)
        if r["instrument_class"] == "unclassified" and r.get("security_id"):
            sid = r["security_id"]
            f = root / P169_DETAILS_DIR / f"security_detail_{sid}.json"
            if f.exists():
                name = ((_load(f).get("securityData") or {})
                        .get("securityName") or "")
                if PROMOTER_RE.search(name) or \
                        PROMOTER_LOOSE_RE.search(name):
                    r["instrument_class"] = "promoter_share"
                    r["class_basis"] = ["nepse_security_name_authoritative"]
                    if not PROMOTER_RE.search(name):
                        r["class_basis"].append("security_name_misspelled")
                    r["authoritative_votes"] = 1
                    r["resolved_in"] = "p170"
                    newly += 1
        records.append(r)
    counts = Counter(r["instrument_class"] for r in records)
    out = {
        "admitted_records": ADMITTED,
        "classification_version": TOOL_VERSION,
        "basis": ("NEPSE /api/nots/security/{id} securityName field — "
                  "authoritative issuer metadata; no ticker-suffix "
                  "inference"),
        "records": records,
        "counts": dict(counts),
        "newly_classified_p170": newly,
        "remaining_unclassified": counts.get("unclassified", 0),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write(out_dir, "p170_instrument_classification_2026-12-02.json", out)
    return out


# ---------------------------------------------------------------- T05 ----

def build_g5_reassessment(root: Path, agent7_symbols: set,
                          out_dir: Path) -> dict:
    """T05 — reassess Agent-7's 180,066 G5 violations against the
    P167-P170 identity universe."""
    root = Path(root)
    cls = _load(root / out_dir_name(root)) if False else None
    # identity universe = all symbols across all identities
    ident = _load(root / P168_IDENT)
    covered = set()
    for i in ident["identities"]:
        covered.update(i.get("all_symbols", []))
        if i.get("canonical_symbol"):
            covered.add(i["canonical_symbol"])
    # instrument classes for non-equity separation
    try:
        fin = _load(root / "evidence/p170_instrument_classification_2026-12-02.json")
        class_by_sym = {r["canonical_symbol"]: r["instrument_class"]
                        for r in fin["records"]}
    except Exception:
        class_by_sym = {}
    hist_covered, non_equity, unknown = set(), set(), set()
    for s in agent7_symbols:
        if s in covered:
            ic = class_by_sym.get(s)
            (non_equity if ic and ic not in
             ("ordinary_equity", "promoter_share", "preference_share")
             else hist_covered).add(s)
        else:
            unknown.add(s)
    out = {
        "admitted_records": ADMITTED,
        "reassessment_version": TOOL_VERSION,
        "agent7_gate": "t04_t08-incremental-acquisition "
                       "tools/t07_eligibility_gate.py G5",
        "agent7_baseline": {
            "g5_violations": 180066,
            "identity_symbols": 281,
            "verdict": "FAIL_CLOSED",
        },
        "p170_identity_universe_symbols": len(covered),
        "agent7_unique_symbols_seen": len(agent7_symbols),
        "symbols_now_identity_covered": len(hist_covered),
        "symbols_non_equity_classified": len(non_equity),
        "symbols_still_uncovered": len(unknown),
        "still_uncovered_sample": sorted(unknown)[:60],
        "note": ("Coverage is identity-level only; per-date "
                 "HISTORICAL_ELIGIBILITY_VERIFIED still requires "
                 "verified effective dates. Violation reduction is "
                 "bounded by rows on covered symbols — recompute "
                 "requires Agent-7 gate rerun on merged branch."),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write(out_dir, "p170_g5_reassessment_2026-12-02.json", out)
    return out


def out_dir_name(root):  # pragma: no cover - helper kept simple
    return ""


# ---------------------------------------------------------------- T06 ----

def build_review_packages(root: Path, out_dir: Path) -> dict:
    """T06 — consolidate P165 + P168/P169 requests, dedupe by
    request_id, emit review packages for independent review."""
    root = Path(root)
    p165 = _load(root / P165_REQ).get("requests", [])
    p168 = _load(root / P168_REQ).get("requests", [])
    p169 = _load(root / P169_REQ).get("requests", [])
    by_id = {}
    sources = {}
    for tag, reqs in (("p165", p165), ("p168", p168), ("p169", p169)):
        for r in reqs:
            rid = r.get("request_id")
            by_id.setdefault(rid, r)
            sources.setdefault(rid, []).append(tag)
    dupes = {k: v for k, v in sources.items() if len(v) > 1}
    packages = []
    for rid, r in sorted(by_id.items()):
        packages.append({
            "request_id": rid,
            "source_packages": sources[rid],
            "record_key": r.get("record_key"),
            "symbol": (r.get("proposed_values") or {}).get("symbol") or
                      (r.get("record_identity") or {}).get("symbol"),
            "proposed_sha256": r.get("proposed_sha256") or
                               r.get("record_sha256"),
            "source_hashes": r.get("source_hashes") or
                             (r.get("evidence") or {}).get("source_hashes")
                             if isinstance(r.get("evidence"), dict)
                             else r.get("source_hashes"),
            "effective_dates": r.get("effective_dates"),
            "restrictions": r.get("restrictions"),
            "review_state": "PENDING_INDEPENDENT_REVIEW",
        })
    out = {
        "admitted_records": ADMITTED,
        "package_version": TOOL_VERSION,
        "inputs": {"p165": len(p165), "p168": len(p168),
                   "p169": len(p169)},
        "unique_requests": len(by_id),
        "duplicate_request_ids": len(dupes),
        "duplicate_detail": dupes,
        "packages": packages,
        "note": ("Unsigned review packages only; no self-approval; "
                 "ChatGPT Work independent review required before any "
                 "HMAC attestation."),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    _write(out_dir, "p170_consolidated_review_packages_2026-12-02.json",
           out)
    return out


# ---------------------------------------------------------------- T07 ----

def build_agent8_test(root: Path, out_dir: Path) -> dict:
    """T07 — run Agent-8's canonical_release.verify_identity_approvals
    against this branch's request packages in a temp root, with
    unsigned / tampered / revoked variants."""
    root = Path(root)
    result = {"admitted_records": ADMITTED,
              "agent8_integration_version": TOOL_VERSION,
              "engine": "agent8/canonical-release "
                        "tools/canonical_release.py",
              "cases": []}
    engine_src = _agent8_engine_source(root)
    if engine_src is None:
        result["error"] = "agent8 engine source unavailable"
        _write(out_dir, "p170_agent8_integration_2026-12-02.json", result)
        return result
    with tempfile.TemporaryDirectory() as td:
        troot = Path(td)
        (troot / "tools").mkdir()
        (troot / "evidence").mkdir()
        (troot / "tools" / "canonical_release.py").write_text(engine_src)
        for mod in ("p166_admission_integration.py",
                    "p156_admission_verification.py"):
            src = root / "tools" / mod
            if src.exists():
                shutil.copy(src, troot / "tools" / mod)
        # case A: unsigned requests only (no approvals dir)
        shutil.copy(root / P165_REQ, troot / "evidence/p165_admission_requests.json")
        shutil.copy(root / P168_REQ,
                    troot / "evidence/p168_admission_requests_2026-12-02.json")
        r = _run_agent8_verify(troot)
        result["cases"].append({"case": "unsigned_requests_no_keyring",
                                **r})
        # case B: forged approval for first request
        _forge_one(troot)
        r = _run_agent8_verify(troot)
        result["cases"].append({"case": "forged_unsigned_approval",
                                **r})
        # case C: tampered request (alter proposed hash)
        _tamper_request(troot)
        r = _run_agent8_verify(troot)
        result["cases"].append({"case": "altered_request_binding",
                                **r})
    _write(out_dir, "p170_agent8_integration_2026-12-02.json", result)
    return result


def _agent8_engine_source(root: Path):
    """Fetch canonical_release.py from the agent8 remote branch via git."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "show",
             "origin/agent8/canonical-release:tools/canonical_release.py"],
            capture_output=True, text=True, timeout=60)
        if out.returncode == 0 and "def verify_identity_approvals" in out.stdout:
            return out.stdout
    except Exception:
        pass
    return None


def _run_agent8_verify(troot: Path) -> dict:
    code = (
        "import sys, json; sys.path.insert(0, %r);"
        "import canonical_release as cr;"
        "from pathlib import Path;"
        "r = cr.verify_identity_approvals(Path(%r));"
        "print(json.dumps({k: r[k] for k in "
        "('state','checked','approved','blocked')}))"
        % (str(troot / "tools"), str(troot)))
    try:
        p = subprocess.run([sys.executable, "-c", code],
                           capture_output=True, text=True, timeout=300)
        line = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else "{}"
        d = json.loads(line)
        d["engine_rc"] = p.returncode
        if p.returncode != 0:
            d["stderr_tail"] = p.stderr[-300:]
        return d
    except Exception as e:
        return {"error": str(e)}


def _forge_one(troot: Path):
    """Write a PENDING_REVIEW-style unsigned approval — must be rejected."""
    adir = troot / "evidence/identity_record_approvals"
    adir.mkdir(parents=True, exist_ok=True)
    req = _load(troot / "evidence/p165_admission_requests.json")
    r0 = req["requests"][0]
    rid = r0.get("request_id", "req-unknown")
    fake = {"kind": "identity_record_approval",
            "request_id": rid,
            "decision": "APPROVED",
            "reviewer": "unauthorized-self",
            "note": "unsigned forged approval — must fail closed"}
    (adir / f"{rid}.json").write_text(json.dumps(fake))


def _tamper_request(troot: Path):
    p = troot / "evidence/p165_admission_requests.json"
    d = _load(p)
    if d.get("requests"):
        r0 = d["requests"][0]
        for k in ("proposed_sha256", "record_sha256"):
            if k in r0:
                r0[k] = "0" * 64
                break
        else:
            r0["request_id"] = r0.get("request_id", "") + "-tampered"
        p.write_text(json.dumps(d))


# ---------------------------------------------------------------- main ----

def run_all(root: Path, out_dir: Path, agent7_symbols=None) -> dict:
    root = Path(root)
    out_dir = Path(out_dir)
    summary = {"admitted_records": ADMITTED,
               "tool_version": TOOL_VERSION,
               "generated_at": datetime.now(timezone.utc).isoformat()}
    summary["resolver"] = build_resolver_report(root, out_dir)
    summary["ocr"] = build_ocr_extraction(root, out_dir)
    summary["agent4_deps"] = build_agent4_dependencies(root, out_dir)
    summary["classification"] = build_final_classification(root, out_dir)
    if agent7_symbols is not None:
        summary["g5"] = build_g5_reassessment(root, agent7_symbols, out_dir)
    summary["packages"] = build_review_packages(root, out_dir)
    summary["agent8"] = build_agent8_test(root, out_dir)
    _write(out_dir, "p170_certification_summary_2026-12-02.json", summary)
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--out", default=None)
    ap.add_argument("--agent7-symbols", default=None,
                    help="JSON file with list of Agent-7 reconstructed "
                         "symbols for G5 reassessment")
    ap.add_argument("cmd", nargs="?", default="all",
                    choices=["all", "resolver", "ocr", "agent4",
                             "classify", "g5", "packages", "agent8"])
    args = ap.parse_args(argv)
    root = Path(args.root)
    out_dir = root / "evidence"
    if args.out:
        out_dir = Path(args.out)
    if args.cmd == "all":
        syms = None
        if args.agent7_symbols:
            syms = set(_load(args.agent7_symbols))
        s = run_all(root, out_dir, syms)
        print(json.dumps({k: (v if isinstance(v, (int, str)) else "ok")
                          for k, v in s.items()}, indent=1))
    elif args.cmd == "resolver":
        print(json.dumps(build_resolver_report(root, out_dir)
                         ["decision_counts"], indent=1))
    elif args.cmd == "ocr":
        o = build_ocr_extraction(root, out_dir)
        print(o["documents_processed"], o["total_keyword_hits"])
    elif args.cmd == "agent4":
        d = build_agent4_dependencies(root, out_dir)
        print(d["dependency_count"])
    elif args.cmd == "classify":
        c = build_final_classification(root, out_dir)
        print(c["counts"], "new:", c["newly_classified_p170"])
    elif args.cmd == "g5":
        syms = set(_load(args.agent7_symbols)) if args.agent7_symbols else set()
        g = build_g5_reassessment(root, syms, out_dir)
        print(json.dumps({k: g[k] for k in
                          ("symbols_now_identity_covered",
                           "symbols_still_uncovered")}, indent=1))
    elif args.cmd == "packages":
        p = build_review_packages(root, out_dir)
        print(p["unique_requests"], "dupes:", p["duplicate_request_ids"])
    elif args.cmd == "agent8":
        a = build_agent8_test(root, out_dir)
        for c in a["cases"]:
            print(c["case"], c.get("state"), c.get("blocked"))


if __name__ == "__main__":
    main()
