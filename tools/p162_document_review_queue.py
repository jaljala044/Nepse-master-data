#!/usr/bin/env python3
"""P162 — P158 evidence intake readiness & document review queue.

Read-only over the P158 acquisition output. Three deterministic passes:

  reconcile  inventory refs vs acquisition ledger vs fragments vs payloads
  access     per-payload existence + SHA-256 verification manifest
  queue      per-document review queue (metadata + optional PDF-verified
             classification) for every accessible document

Safety: no lifecycle inference, no admission decisions, no writes to
P154-P161 verification or release-gate artifacts. admitted_records=0.
PDF text classification is evidence-excerpt based; a document mentioning
a company never proves listing dates, identity continuity or lifecycle.

Usage:
  python3 tools/p162_document_review_queue.py all \
      --inventory evidence/p158_document_reference_inventory.json \
      --ledger evidence/p158_acquisition_ledger.json \
      --acquisition-dir evidence/captures/p158_nepse_filing_2026-12-01/acquisition \
      --out-dir evidence
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

TOOL_VERSION = "p162.v1"

# Preliminary (metadata) categories keyed off endpoint + report_type +
# news_headline + file_path — NEVER presented as PDF-verified.
META_CATEGORIES = {
    "agm_dividend": ("dividend", "agm", "annual general"),
    "financial_report": ("report", "quarterly", "annual", "audit"),
    "corporate_action": ("bonus", "rights", "corporate", "scheme",
                         "merger", "acquisition", "dissolution",
                         "name change", "symbol"),
}

# PDF-verified keyword categories -> (category, weight). Ordered; first
# strong match wins for the primary category, all hits recorded.
PDF_KEYWORDS = [
    ("listing_commencement",
     ("commencement of trading", "trading commenced", "listed on",
      "listing of", "floor sheet", "securities listed")),
    ("symbol_name_change",
     ("change of name", "name change", "symbol change",
      "changed its name", "new symbol")),
    ("isin_identity",
     ("isin", "international securities identification",
      "securities id", "security identification")),
    ("merger_acquisition",
     ("merger", "amalgamation", "acquisition", "takeover",
      "scheme of arrangement")),
    ("bonus_rights",
     ("bonus share", "bonus issue", "rights share", "rights issue",
      "right share")),
    ("corporate_action",
     ("corporate action", "share transfer", "transfer of shares",
      "demerger", "demerger", "buyback", "delisting")),
    ("agm_dividend",
     ("annual general meeting", "agm", "dividend", "dividend declaration")),
    ("financial_report",
     ("quarterly report", "annual report", "financial report",
      "unaudited financial", "audited financial", "profit and loss",
      "balance sheet")),
]

# Deterministic review priority: higher = review sooner.
CATEGORY_PRIORITY = {
    "listing_commencement": 90,
    "symbol_name_change": 85,
    "isin_identity": 85,
    "merger_acquisition": 80,
    "bonus_rights": 70,
    "corporate_action": 65,
    "agm_dividend": 50,
    "financial_report": 40,
    "other": 20,
    "unclassified": 10,
}

MAX_PDF_PAGES = 3
EXCERPT_LEN = 200


def _payload_relpath(sha: str | None, raw_path: str | None) -> str | None:
    """Payload paths are content-addressed; ledger raw_path may be null
    (e.g. skipped_existing) — derive deterministically from sha256."""
    if raw_path:
        return raw_path
    if sha:
        return f"payloads/content-{sha[:24]}.bin"
    return None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load(path: Path):
    return json.loads(Path(path).read_text())


def _meta_category(ref: dict) -> str:
    text = " ".join(str(ref.get(k) or "") for k in
                    ("endpoint", "news_type", "report_type",
                     "news_headline", "file_path_observed")).lower()
    for cat, keys in META_CATEGORIES.items():
        if any(k in text for k in keys):
            return cat
    return "other"


def _meta_confidence(ref: dict, cat: str) -> str:
    """Metadata-only confidence — deliberately conservative."""
    if cat == "other":
        return "low"
    hits = sum(1 for k in META_CATEGORIES[cat]
               if k in " ".join(str(ref.get(x) or "")
                               for x in ("endpoint", "news_type",
                                         "report_type",
                                         "news_headline",
                                         "file_path_observed")).lower())
    return "medium" if hits >= 2 else "low"


def _extract_pdf_text(path: Path, max_pages: int = MAX_PDF_PAGES):
    """Return list of (page_no, text) for first max_pages, or None."""
    try:
        from pypdf import PdfReader  # noqa: PLC0415
        import io
        reader = PdfReader(io.BytesIO(Path(path).read_bytes()))
        pages = []
        for i, page in enumerate(reader.pages[:max_pages]):
            try:
                pages.append((i + 1, page.extract_text() or ""))
            except Exception:
                pages.append((i + 1, ""))
        return pages
    except Exception:
        return None


def _pdf_classify(path: Path):
    """PDF-verified classification. Returns dict with category,
    confidence, evidence (page + excerpt) or an error marker."""
    pages = _extract_pdf_text(path)
    if pages is None:
        return {"category": "unclassified", "confidence": "none",
                "basis": "pdf_error", "evidence": []}
    hits = []
    full = "\n".join(t for _, t in pages).lower()
    for cat, keys in PDF_KEYWORDS:
        for pg, text in pages:
            low = text.lower()
            for k in keys:
                idx = low.find(k)
                if idx >= 0:
                    snippet = text[max(0, idx - 40):idx + EXCERPT_LEN]
                    snippet = " ".join(snippet.split())
                    hits.append({"category": cat, "page": pg,
                                 "keyword": k, "excerpt": snippet[:EXCERPT_LEN]})
                    break
            else:
                continue
            break
    if not hits:
        return {"category": "unclassified", "confidence": "low",
                "basis": "pdf_verified_no_keywords", "evidence": []}
    # primary = category of first hit in page order; confidence scales
    # with distinct categories and total hits.
    primary = hits[0]["category"]
    distinct = {h["category"] for h in hits}
    conf = "high" if len(hits) >= 3 and len(distinct) >= 2 else \
        ("medium" if len(hits) >= 2 else "low")
    return {"category": primary, "confidence": conf,
            "basis": "pdf_verified", "categories_seen": sorted(distinct),
            "evidence": hits[:5]}


def reconcile(inventory_path: Path, ledger_path: Path,
              acquisition_dir: Path) -> dict:
    inv = _load(inventory_path)
    led = _load(ledger_path)
    inv_refs = inv.get("references", [])
    led_refs = led.get("references", [])
    inv_by_id = {r["reference_id"]: r for r in inv_refs}
    led_by_id = {r["reference_id"]: r for r in led_refs}

    frag_dir = acquisition_dir / "fragments"
    payload_dir = acquisition_dir / "payloads"

    outcome_counts = Counter(r.get("outcome") for r in led_refs)
    pending = sorted(set(inv_by_id) - set(led_by_id))

    # cross-check every ledger entry that claims a fragment/payload
    frag_mismatches = []
    missing_fragments = []
    missing_payloads = []
    payload_refs = {}
    for lr in led_refs:
        rid = lr.get("reference_id")
        cid = lr.get("capture_id")
        outcome = lr.get("outcome")
        has_payload = outcome in ("downloaded", "duplicate_content",
                                  "skipped_existing")
        if has_payload:
            payload_refs.setdefault(lr.get("content_sha256"),
                                    {"path": _payload_relpath(
                                        lr.get("content_sha256"),
                                        lr.get("raw_path")),
                                     "refs": []})
            payload_refs[lr["content_sha256"]]["refs"].append(rid)
        fp = frag_dir / f"{cid}.fetch.json" if cid else None
        expects_fragment = outcome in ("downloaded", "duplicate_content",
                                       "skipped_existing")
        if not expects_fragment:
            continue
        if fp is None or not fp.is_file():
            missing_fragments.append({"reference_id": rid,
                                      "capture_id": cid,
                                      "outcome": outcome})
            continue
        try:
            frag = _load(fp)
        except Exception as e:
            frag_mismatches.append({"reference_id": rid,
                                    "problem": f"fragment_unreadable:{e}"})
            continue
        pb = frag.get("p158") or {}
        problems = []
        if pb.get("reference_id") != rid:
            problems.append("reference_id_mismatch")
        if frag.get("capture_id") != cid:
            problems.append("capture_id_mismatch")
        # ledger fields that are null assert nothing (e.g. skipped_existing
        # entries inherit payload identity from the pre-existing fragment)
        for field, frag_val in (("sha256", frag.get("sha256")),
                                ("byte_size", frag.get("byte_size")),
                                ("raw_path", frag.get("raw_path"))):
            lv = lr.get("content_sha256" if field == "sha256"
                        else field)
            if lv is not None and lv != frag_val:
                problems.append(f"{field}_mismatch")
        if problems:
            frag_mismatches.append({"reference_id": rid,
                                    "capture_id": cid,
                                    "problems": problems})
        if has_payload:
            # payload path: ledger assertion wins, else fragment's
            rp = _payload_relpath(lr.get("content_sha256"),
                                  lr.get("raw_path") or frag.get("raw_path"))
            pp = acquisition_dir / (rp or "")
            if not rp or not pp.is_file():
                missing_payloads.append({"reference_id": rid,
                                         "capture_id": cid,
                                         "raw_path": rp})
    return {
        "reconcile_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "inventory": str(inventory_path),
        "ledger": str(ledger_path),
        "ledger_generated_at": led.get("generated_at"),
        "references_in_inventory": len(inv_refs),
        "references_in_ledger": len(led_refs),
        "outcome_counts": dict(sorted(outcome_counts.items())),
        "references_pending_in_ledger": len(pending),
        "pending_reference_ids": pending,
        "ledger_refs_not_in_inventory":
            sorted(set(led_by_id) - set(inv_by_id)),
        "missing_fragments": missing_fragments,
        "fragment_mismatches": frag_mismatches,
        "missing_payloads": missing_payloads,
        "unique_payloads_referenced": len(payload_refs),
        "admitted_records": 0,
    }


def access_manifest(acquisition_dir: Path,
                    ledger_path: Path) -> dict:
    """Per-payload existence + SHA-256 verification. Deterministic."""
    led = _load(ledger_path)
    payloads = {}
    for lr in led.get("references", []):
        if lr.get("outcome") not in ("downloaded", "duplicate_content",
                                     "skipped_existing"):
            continue
        sha = lr.get("content_sha256")
        rp = _payload_relpath(sha, lr.get("raw_path"))
        if not sha or not rp:
            continue
        entry = payloads.setdefault(sha, {
            "content_sha256": sha, "raw_path": rp,
            "byte_size": lr.get("byte_size"),
            "referenced_by": 0, "exists": False,
            "hash_verified": False, "size_verified": None,
            "actual_size": None})
        entry["referenced_by"] += 1
    results = []
    for sha in sorted(payloads):
        e = payloads[sha]
        p = acquisition_dir / e["raw_path"]
        e["exists"] = p.is_file()
        if e["exists"]:
            e["actual_size"] = p.stat().st_size
            try:
                e["hash_verified"] = _sha256_file(p) == sha
            except OSError:
                e["hash_verified"] = False
            # byte_size is verified whenever the ledger records it;
            # null (e.g. skipped_existing) asserts nothing.
            if e["byte_size"] is not None:
                e["size_verified"] = \
                    e["actual_size"] == e["byte_size"]
        results.append(e)
    def _ok(r):
        return (r["exists"] and r["hash_verified"]
                and r["size_verified"] is not False)
    return {
        "access_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "acquisition_dir": str(acquisition_dir),
        "ledger_generated_at": led.get("generated_at"),
        "payloads_total": len(results),
        "payloads_present": sum(1 for r in results if r["exists"]),
        "payloads_hash_verified": sum(1 for r in results
                                      if r["hash_verified"]),
        "payloads_size_verified": sum(
            1 for r in results if r["size_verified"]),
        "payloads_missing": [r["content_sha256"] for r in results
                             if not r["exists"]],
        "payloads_hash_mismatch": [r["content_sha256"] for r in results
                                   if r["exists"] and not r["hash_verified"]],
        "payloads_size_mismatch": [
            r["content_sha256"] for r in results
            if r["size_verified"] is False],
        "payloads": results,
        # Fail closed: a missing payload, SHA-256 mismatch or recorded
        # byte-size mismatch blocks raw-artifact access.
        "blocked_raw_artifact_access": any(not _ok(r) for r in results),
        "admitted_records": 0,
    }


def build_queue(inventory_path: Path, ledger_path: Path,
                acquisition_dir: Path, verify_hashes: bool = False,
                pdf_classify: bool = True, access: dict | None = None
                ) -> dict:
    inv = _load(inventory_path)
    led = _load(ledger_path)
    inv_by_id = {r["reference_id"]: r for r in inv.get("references", [])}
    frag_dir = acquisition_dir / "fragments"
    # Payload accessibility is ALWAYS hash-verified, regardless of
    # verify_hashes: a corrupted or missing payload must never be
    # classified accessible or PDF-verified. verify_hashes only controls
    # whether a precomputed access manifest is reused to avoid a second
    # hashing pass; `access` supplies that manifest when already run.
    payload_state = {}
    if verify_hashes:
        am = access if access is not None else access_manifest(
            acquisition_dir, ledger_path)
        payload_state = {p["content_sha256"]:
                         (p["exists"], p["hash_verified"],
                          p["size_verified"] is not False)
                         for p in am["payloads"]}

    entries = []
    for lr in led.get("references", []):
        outcome = lr.get("outcome")
        rid = lr.get("reference_id")
        if outcome not in ("downloaded", "duplicate_content",
                           "skipped_existing"):
            continue
        iref = inv_by_id.get(rid, {})
        cid = lr.get("capture_id")
        frag = None
        fp = frag_dir / f"{cid}.fetch.json" if cid else None
        if fp and fp.is_file():
            frag = _load(fp)
        resolved_rp = _payload_relpath(
            lr.get("content_sha256"), lr.get("raw_path"))
        sha = lr.get("content_sha256")
        if sha in payload_state:
            payload_present, payload_verified, payload_size_ok = \
                payload_state[sha]
        else:
            pp = acquisition_dir / (resolved_rp or "")
            payload_present = bool(resolved_rp) and pp.is_file()
            payload_verified = False
            payload_size_ok = True
            if payload_present:
                try:
                    payload_verified = _sha256_file(pp) == sha
                    if lr.get("byte_size") is not None:
                        payload_size_ok = \
                            pp.stat().st_size == lr["byte_size"]
                except OSError:
                    payload_verified = False
            payload_state[sha] = (payload_present, payload_verified,
                                  payload_size_ok)
        accessible = (payload_present and payload_verified
                      and payload_size_ok)

        meta_cat = _meta_category(iref)
        meta_conf = _meta_confidence(iref, meta_cat)
        pdf = {"category": None, "confidence": None, "basis": "not_run",
               "evidence": []}
        if pdf_classify and accessible:
            pdf = _pdf_classify(acquisition_dir / resolved_rp)

        pdf_cat = pdf["category"]
        pdf_meaningful = pdf_cat not in (None, "unclassified")
        primary_cat = pdf_cat if pdf_meaningful else meta_cat
        basis = "pdf_verified" if pdf_meaningful else "metadata_only"
        confidence = pdf["confidence"] if pdf_meaningful else meta_conf
        priority = CATEGORY_PRIORITY.get(primary_cat, 10)
        # unavailable/quarantined never reach here; pending refs absent
        # from ledger are reported by reconcile, not queued.
        entries.append({
            "reference_id": rid,
            "capture_id": cid,
            "symbol": iref.get("symbol") or iref.get("symbol_observed"),
            "security_id_observed": iref.get("security_id_observed"),
            "isin_observed": iref.get("isin_observed"),
            "endpoint": lr.get("endpoint") or iref.get("endpoint"),
            "document_metadata": {
                "news_type": iref.get("news_type"),
                "report_type": iref.get("report_type"),
                "fiscal_year": iref.get("fiscal_year"),
                "document_type": iref.get("document_type"),
                "submitted_date": iref.get("submitted_date")
                or lr.get("submitted_date"),
                "record_id": iref.get("record_id"),
                "file_path_observed": iref.get("file_path_observed"),
            },
            "outcome": outcome,
            "sha256": lr.get("content_sha256"),
            "byte_size": lr.get("byte_size"),
            "raw_path": resolved_rp,
            "payload_present": payload_present,
            "payload_hash_verified": payload_verified,
            "payload_size_verified": payload_size_ok,
            "accessible": accessible,
            "preliminary_category": meta_cat,
            "preliminary_confidence": meta_conf,
            "pdf_category": pdf["category"],
            "pdf_confidence": pdf["confidence"],
            "pdf_basis": pdf["basis"],
            "pdf_categories_seen": pdf.get("categories_seen", []),
            "pdf_evidence": pdf.get("evidence", []),
            "classification": primary_cat,
            "classification_basis": basis,
            "classification_confidence": confidence,
            "review_priority": priority,
            "priority_reason":
                f"category={primary_cat};basis={basis};"
                f"endpoint={lr.get('endpoint') or iref.get('endpoint')};"
                f"submitted={iref.get('submitted_date') or lr.get('submitted_date')}",
            "review_status": "pending",
        })
    entries.sort(key=lambda e: (-e["review_priority"],
                                e["document_metadata"]["submitted_date"]
                                or "", e["reference_id"]))
    return {
        "queue_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "inventory": str(inventory_path),
        "ledger": str(ledger_path),
        "ledger_generated_at": led.get("generated_at"),
        "pdf_classification": "enabled" if pdf_classify else "disabled",
        # Queue accessibility is always hash-verified; this flag records
        # whether a separate access-manifest pass was reused.
        "hash_verification": "enabled" if verify_hashes else "inline",
        "documents_queued": len(entries),
        "documents_accessible": sum(1 for e in entries if e["accessible"]),
        "by_classification": dict(Counter(e["classification"]
                                          for e in entries)),
        "by_basis": dict(Counter(e["classification_basis"]
                                 for e in entries)),
        "entries": entries,
        "admitted_records": 0,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--inventory", required=True)
    common.add_argument("--ledger", required=True)
    common.add_argument("--acquisition-dir", required=True)
    common.add_argument("--out-dir", default="evidence")
    common.add_argument("--stamp", default=None)
    for name in ("reconcile", "access", "queue", "all"):
        sp = sub.add_parser(name, parents=[common])
        if name in ("queue", "all"):
            sp.add_argument("--no-pdf", action="store_true")
            sp.add_argument("--no-hash-verify", action="store_true")
        sp.set_defaults(fn=name)
    args = ap.parse_args()
    inv, led = Path(args.inventory), Path(args.ledger)
    acq = Path(args.acquisition_dir)
    out = Path(args.out_dir)
    stamp = args.stamp or datetime.now(timezone.utc).strftime(
        "%Y-%m-%d")

    if args.cmd in ("reconcile", "all"):
        r = reconcile(inv, led, acq)
        (out / f"p162_reconciliation_{stamp}.json").write_text(
            json.dumps(r, indent=1, sort_keys=True) + "\n")
        print(json.dumps({k: r[k] for k in
                          ("references_in_inventory",
                           "references_in_ledger",
                           "outcome_counts",
                           "references_pending_in_ledger",
                           "missing_fragments", "fragment_mismatches",
                           "missing_payloads")}, indent=1))
    access_result = None
    if args.cmd in ("access", "all"):
        access_result = access_manifest(acq, led)
        (out / f"p162_payload_accessibility_{stamp}.json").write_text(
            json.dumps(access_result, indent=1, sort_keys=True) + "\n")
        print(json.dumps({k: access_result[k] for k in
                          ("payloads_total", "payloads_present",
                           "payloads_hash_verified",
                           "blocked_raw_artifact_access")}, indent=1))
    if args.cmd in ("queue", "all"):
        q = build_queue(inv, led, acq,
                        verify_hashes=not getattr(args, "no_hash_verify",
                                                  True),
                        pdf_classify=not getattr(args, "no_pdf", False),
                        access=access_result)
        (out / f"p162_document_review_queue_{stamp}.json").write_text(
            json.dumps(q, indent=1, sort_keys=True) + "\n")
        print(json.dumps({k: q[k] for k in
                          ("documents_queued", "documents_accessible",
                           "by_classification", "by_basis")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
