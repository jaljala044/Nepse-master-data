#!/usr/bin/env python3
"""Agent-4 P158: official NEPSE filing acquisition, preservation, handoff.

Acquisition and preservation ONLY — no evidence admission, no lifecycle
verification, no identity resolution. Downloads the official NEPSE
application documents referenced by the P155 probe (dividend / AGM /
reports records for the 77-symbol cohort) through the anonymously
accessible `nepalstock.com.np` API using the nepse-client token flow.

Emits p150/p147-compatible capture fragments (`fragments/<cid>.bin` +
`<cid>.fetch.json`) so `tools/p150_public_source_capture.py assemble`
can build the p147.v1 intake manifest unchanged.

Guarantees:
- Original response bytes preserved unmodified; SHA-256 recorded.
- Resumable: existing fragments are verified and skipped, never
  overwritten.
- Content-addressed payload storage: identical bytes are stored once
  (`content-<sha256[:24]>.bin`) while every reference keeps its own
  capture_id, URL and provenance fragment.
- Conservative rate limiting, bounded retries with backoff, timeouts
  and a response-size cap. No access-control evasion.
- PDF validation: %PDF- magic, pypdf parseability, EOF marker,
  content-type sanity. HTML/error pages and malformed files are
  quarantined in the ledger and never enter the valid-PDF inventory.

Commands:
  inventory  — re-fetch the 77x3 application endpoints, extract every
               document reference, reconcile counts vs P155's 662,
               write evidence/p158_document_reference_inventory.json
  download   — resumable acquisition against an inventory file
  assemble   — wrapper producing the p147.v1 manifest via p150 assemble

Usage:
  python3 tools/p158_official_document_acquisition.py inventory
  python3 tools/p158_official_document_acquisition.py download \
      --inventory evidence/p158_document_reference_inventory.json \
      --out-dir evidence/captures/p158_nepse_filing_2026-12-01/acquisition \
      [--delay 0.6] [--max-retries 3] [--timeout 60] [--max-bytes 52428800] \
      [--limit N] [--only-symbol SYM]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX_CSV = ROOT / "evidence/official_source_coverage_matrix_77_2026-12-01.csv"
P155_JSON = ROOT / "evidence/p155_application_endpoint_probe_2026-12-01.json"
INVENTORY_JSON = ROOT / "evidence/p158_document_reference_inventory.json"
LEDGER_JSON = ROOT / "evidence/p158_acquisition_ledger.json"
NEPSE_BASE = "https://nepalstock.com.np"

APPLICATION_ENDPOINTS = ("dividend", "agm", "reports")
CAPTURE_ID_RE_MAX = 64


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _iter_records(payload):
    if isinstance(payload, list):
        yield from payload
    elif isinstance(payload, dict):
        for key in ("content", "data", "results"):
            v = payload.get(key)
            if isinstance(v, list):
                yield from v
                return


def _doc_fetch_url(doc: dict) -> tuple[str | None, str | None]:
    """Return (url_path, id_kind) for a document reference.

    encryptedId -> application/fetchFiles; filePath ->
    security/fetchFiles (mirrors nepse-client document-URL logic).
    """
    enc = doc.get("encryptedId")
    if enc:
        return ("/api/nots/application/fetchFiles?encryptedId="
                + str(enc), "encryptedId")
    fp = doc.get("filePath")
    if fp:
        return ("/api/nots/security/fetchFiles?fileLocation="
                + str(fp), "filePath")
    return None, None


def _record_context(rec: dict, endpoint: str) -> dict:
    """Observed (not inferred) metadata for one application record."""
    cn = rec.get("companyNews") or {}
    sec = cn.get("security") or {}
    fr = rec.get("fiscalReport") or {}
    fy = fr.get("financialYear") or {}
    rt = fr.get("reportTypeMaster") or {}
    return {
        "endpoint": endpoint,
        "record_id": rec.get("id"),
        "application_type": rec.get("applicationType"),
        "application_status": rec.get("applicationStatus"),
        "news_type": cn.get("newsType"),
        "news_headline": cn.get("newsHeadline"),
        "report_type": rt.get("reportName"),
        "fiscal_year": fy.get("fyName"),
        "fy_from": fy.get("fromYear"),
        "fy_to": fy.get("toYear"),
        "security_id_observed": sec.get("id"),
        "isin_observed": sec.get("isin"),
        "symbol_observed": sec.get("symbol"),
    }


def build_references(payload_by_endpoint: dict[str, object],
                     symbol: str, company_id: int) -> list[dict]:
    """Extract document references from fetched application payloads."""
    refs = []
    for endpoint in APPLICATION_ENDPOINTS:
        payload = payload_by_endpoint.get(endpoint)
        for rec in _iter_records(payload) or []:
            if not isinstance(rec, dict):
                continue
            ctx = _record_context(rec, endpoint)
            docs = rec.get("applicationDocumentDetailsList") or []
            for di, doc in enumerate(docs):
                if not isinstance(doc, dict):
                    continue
                url_path, id_kind = _doc_fetch_url(doc)
                if not url_path:
                    continue
                ident = doc.get("encryptedId") or doc.get("filePath")
                ref_key = "|".join(str(x) for x in (
                    endpoint, company_id, rec.get("id"), di, ident))
                refs.append({
                    "reference_id": _sha256(ref_key.encode())[:20],
                    "symbol": symbol,
                    "company_id": company_id,
                    **ctx,
                    "doc_index": di,
                    "id_kind": id_kind,
                    "identifier": ident,
                    "file_path_observed": doc.get("filePath"),
                    "encrypted_id_present": bool(doc.get("encryptedId")),
                    "document_type": doc.get("documentType"),
                    "submitted_date": doc.get("submittedDate"),
                    "fetch_path": url_path,
                })
    return refs


def cmd_inventory(args) -> int:
    from nepse_client import NepseClient  # noqa: PLC0415

    symbols, meta = [], {}
    with MATRIX_CSV.open() as fh:
        import csv
        for row in csv.DictReader(fh):
            symbols.append(row["symbol"])
            meta[row["symbol"]] = {"security_id": row.get("security_id"),
                                   "isin": row.get("isin")}
    symbols = sorted(set(symbols))

    client = NepseClient(timeout=30)
    payload, m = _api_get(client, "/api/nots/company/list")
    company_map = {c.get("symbol"): c.get("id")
                   for c in _iter_records(payload) or []
                   if isinstance(c, dict)}

    all_refs, symbol_report = [], {}
    endpoint_row_totals = {e: 0 for e in APPLICATION_ENDPOINTS}
    for i, sym in enumerate(symbols):
        cid = company_map.get(sym)
        entry = {"company_id": cid, "endpoints": {}, "reference_count": 0}
        payloads = {}
        if cid is None:
            entry["error"] = "symbol_not_in_company_list"
            symbol_report[sym] = entry
            continue
        for ep in APPLICATION_ENDPOINTS:
            p, mm = _api_get(client, f"/api/nots/application/{ep}/{cid}")
            rows = list(_iter_records(p) or [])
            endpoint_row_totals[ep] += len(rows)
            entry["endpoints"][ep] = {
                "http_status": mm.get("status"),
                "row_count": len(rows),
                "response_sha256": mm.get("sha256"),
            }
            payloads[ep] = p
            time.sleep(args.delay)
        refs = build_references(payloads, sym, cid)
        for r in refs:
            r["fetch_url"] = NEPSE_BASE + r.pop("fetch_path")
        all_refs.extend(refs)
        entry["reference_count"] = len(refs)
        symbol_report[sym] = entry
        if (i + 1) % 10 == 0:
            print(f"  {i+1}/{len(symbols)} symbols")

    # reconcile vs P155 reported count
    p155_docs = None
    if P155_JSON.exists():
        p155_docs = json.loads(P155_JSON.read_text()).get(
            "document_refs_discovered")

    unique_urls = {r["fetch_url"] for r in all_refs}
    out = {
        "artifact": "p158_document_reference_inventory",
        "generated_at": _now(),
        "admitted_records": 0,
        "evidence_caveat": ("Document references are pointers to official "
                            "NEPSE filings; acquisition is not admission. "
                            "No lifecycle inference permitted."),
        "p155_reported_document_refs": p155_docs,
        "symbols_probed": len(symbols),
        "endpoint_row_totals": endpoint_row_totals,
        "references_extracted": len(all_refs),
        "unique_fetch_urls": len(unique_urls),
        "references_missing_url": sum(1 for r in all_refs
                                     if not r.get("fetch_url")),
        "references": all_refs,
        "symbol_report": symbol_report,
        "symbol_security_meta": meta,
    }
    INVENTORY_JSON.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(f"references={len(all_refs)} unique_urls={len(unique_urls)} "
          f"p155_reported={p155_docs}")
    print(f"wrote {INVENTORY_JSON}")
    return 0


def _api_get(client, path: str) -> tuple[object, dict]:
    """JSON GET via nepse-client; captures raw response metadata."""
    captured = []

    def hook(response):
        try:
            response.read()
            captured.append({
                "status": response.status_code,
                "sha256": _sha256(response.content),
                "bytes": len(response.content),
            })
        except Exception:  # noqa: BLE001
            pass

    client.client.event_hooks["response"].append(hook)
    err = None
    try:
        payload = client.requestGETAPI(path)
    except Exception as exc:  # noqa: BLE001
        payload, err = None, {"exception": type(exc).__name__,
                              "detail": str(exc)[:200]}
    finally:
        if client.client.event_hooks["response"]:
            client.client.event_hooks["response"].pop()
    meta = captured[-1] if captured else {}
    if err:
        meta["client_error"] = err
    return payload, meta


def _server_date_future(headers: dict) -> bool:
    raw = headers.get("Date") or headers.get("date")
    if not raw:
        return False
    try:
        dt = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return False
    if dt.tzinfo is None:
        return False
    return dt.astimezone(timezone.utc) > datetime.now(timezone.utc)


def _pdf_check(body: bytes) -> list[str]:
    """Structural PDF validation; returns problems (empty = valid)."""
    problems = []
    if not body.startswith(b"%PDF-"):
        problems.append("missing_pdf_magic")
    if b"%%EOF" not in body[-4096:]:
        problems.append("missing_eof_marker")
    try:
        from pypdf import PdfReader  # noqa: PLC0415
        import io
        r = PdfReader(io.BytesIO(body))
        if len(r.pages) < 1:
            problems.append("pdf_zero_pages")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"pdf_parse_error:{type(exc).__name__}")
    return problems


class _Downloader:
    """Resumable, rate-limited document fetcher over nepse-client."""

    def __init__(self, client, delay: float, timeout: float,
                 max_retries: int, max_bytes: int):
        self.client = client
        self.delay = delay
        self.timeout = timeout
        self.max_retries = max_retries
        self.max_bytes = max_bytes
        self.last_request = 0.0

    def _pace(self):
        wait = self.delay - (time.monotonic() - self.last_request)
        if wait > 0:
            time.sleep(wait)
        self.last_request = time.monotonic()

    def get_bytes(self, url: str) -> dict:
        """GET url returning raw bytes; bounded retries with backoff.

        Thread-safe: each worker has its own pacing timestamp."""
        result = {"http_status": None, "body": b"", "headers": {},
                  "final_url": url, "error": None, "attempts": 0}
        for attempt in range(1, self.max_retries + 1):
            self._pace()
            result["attempts"] = attempt
            try:
                resp = self.client.client.get(
                    url, headers=self.client.getAuthorizationHeaders(),
                    timeout=self.timeout, follow_redirects=False)
            except Exception as exc:  # noqa: BLE001
                result["error"] = f"transport:{type(exc).__name__}"
                time.sleep(min(2 ** attempt, 8))
                continue
            result["http_status"] = resp.status_code
            result["headers"] = dict(resp.headers)
            result["final_url"] = str(resp.url)
            body = resp.content
            if resp.status_code == 200:
                if len(body) > self.max_bytes:
                    result["error"] = "response_too_large"
                    result["body"] = b""
                    return result
                result["body"] = body
                result["error"] = None
                return result
            if resp.status_code in (429, 500, 502, 503, 504):
                result["error"] = f"http_{resp.status_code}"
                time.sleep(min(2 ** attempt, 8))
                continue
            result["error"] = f"http_{resp.status_code}"
            result["body"] = body
            return result
        return result


def _store_payload(sha: str, body: bytes, out_dir: Path,
                   content_seen: dict) -> tuple[str, bool]:
    """Content-addressed storage. Returns (raw_rel, is_new).

    Identical bytes map to one payload object; every caller keeps its
    own provenance fragment. Never overwrites: an existing payload whose
    hash matches is reused, a mismatch raises (corruption guard)."""
    if sha in content_seen:
        return content_seen[sha], False
    raw_rel = f"payloads/content-{sha[:24]}.bin"
    raw_path = out_dir / raw_rel
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    if raw_path.exists():
        existing = _sha256(raw_path.read_bytes())
        if existing != sha:
            raise RuntimeError(
                f"payload hash mismatch at {raw_path}: {existing} != {sha}")
        content_seen[sha] = raw_rel
        return raw_rel, False
    raw_path.write_bytes(body)
    content_seen[sha] = raw_rel
    return raw_rel, True


def _fragment_record(cid: str, url: str, result: dict,
                     raw_rel: str | None, symbol: str,
                     security_id, isin, submitted_date,
                     endpoint: str, doc_kind: str,
                     extra: dict) -> dict:
    body = result["body"]
    ctype = (result["headers"].get("Content-Type")
             or result["headers"].get("content-type") or "")
    base_ctype = ctype.split(";")[0].strip().lower()
    problems = []
    if result["http_status"] != 200:
        problems.append(f"http_status={result['http_status']}")
    if result["error"]:
        problems.append(str(result["error"]))
    if not body:
        problems.append("empty_body")
    else:
        problems.extend(_pdf_check(body))
        if base_ctype and not any(
                base_ctype.startswith(p)
                for p in ("application/pdf", "application/octet-stream")):
            problems.append(f"content_type_not_allowed:{base_ctype}")
        elif "html" in base_ctype:
            problems.append(f"content_type_not_allowed:{base_ctype}")
    if _server_date_future(result["headers"]):
        problems.append("server_date_in_future")
    rec = {
        "capture_id": cid,
        "request_url": url,
        "final_url": result["final_url"],
        "redirects": [],
        "hops": [{"url": url, "status": result["http_status"]}],
        "http_status": result["http_status"],
        "content_type": ctype,
        "retrieved_at": _now(),
        "retrieval_method": "nepse_client_anonymous_token httpx-get",
        "capture_environment": "local-cli p158",
        "source_authority": "official",
        "document_kind": doc_kind,
        "symbol": symbol,
        "security_id": security_id,
        "isin": isin,
        "effective_date": submitted_date,
        "server_date_future": _server_date_future(result["headers"]),
        "transport_error": result["error"],
        "byte_size": len(body),
        "sha256": _sha256(body) if body else None,
        "validation_problems": problems,
        "raw_path": raw_rel,
        "p158": {**extra, "endpoint": endpoint},
    }
    return rec


def cmd_download(args) -> int:
    from nepse_client import NepseClient  # noqa: PLC0415

    inv = json.loads(Path(args.inventory).read_text())
    refs = inv["references"]
    if args.only_symbol:
        refs = [r for r in refs if r["symbol"] == args.only_symbol]
    if args.limit:
        refs = refs[: args.limit]

    out_dir = Path(args.out_dir)
    frag_dir = out_dir / "fragments"
    frag_dir.mkdir(parents=True, exist_ok=True)

    client = NepseClient(timeout=args.timeout)
    # force token acquisition before the loop
    _api_get(client, "/api/nots/company/list")

    ledger_path = ROOT / args.ledger
    ledger = {"artifact": "p158_acquisition_ledger",
              "generated_at": _now(), "admitted_records": 0,
              "out_dir": str(out_dir), "delay_s": args.delay,
              "workers": args.workers,
              "max_retries": args.max_retries, "timeout_s": args.timeout,
              "max_bytes": args.max_bytes,
              "references": [], "summary": {}}
    if ledger_path.exists() and args.resume_ledger:
        old = json.loads(ledger_path.read_text())
        # drop prior 'unavailable' entries: they are transient and will be
        # re-attempted this run, so each reference keeps one outcome.
        ledger["references"] = [
            r for r in old.get("references", [])
            if r.get("outcome") != "unavailable"]
        ledger["prior_runs"] = old.get("prior_runs", 0) + 1

    # 'unavailable' is NOT terminal: transport errors (AssertionError,
    # NepseNetworkError, 5xx/429 exhaustion) are transient and must be
    # retried on resume. Only verified outcomes are skipped.
    done_ids = {r["reference_id"] for r in ledger["references"]
                if r["outcome"] in ("downloaded", "duplicate_content",
                                    "quarantined", "invalid",
                                    "skipped_existing")}
    content_seen: dict[str, str] = {}  # sha256 -> raw_rel
    for r in ledger["references"]:
        if r.get("content_sha256") and r.get("raw_path"):
            content_seen.setdefault(r["content_sha256"], r["raw_path"])

    sym_meta = inv.get("symbol_security_meta", {})
    outcomes = {"downloaded": 0, "duplicate_content": 0,
                "unavailable": 0, "invalid": 0, "quarantined": 0,
                "skipped_existing": 0, "error": 0}
    total_bytes = 0

    # Phase 1 — preflight: skip ledger-done refs, mark invalid/missing
    # URLs, and verify already-written fragments (resume). Everything
    # left goes to the bounded worker pool.
    pending = []
    for ref in refs:
        rid = ref["reference_id"]
        if rid in done_ids:
            continue
        url = ref.get("fetch_url")
        entry = {"reference_id": rid, "symbol": ref["symbol"],
                 "endpoint": ref["endpoint"],
                 "submitted_date": ref.get("submitted_date"),
                 "id_kind": ref.get("id_kind")}
        if not url:
            entry.update(outcome="invalid", reason="missing_fetch_url")
            outcomes["invalid"] += 1
            ledger["references"].append(entry)
            continue
        cid = "p158-" + _sha256(url.encode())[:16]
        frag_json = frag_dir / f"{cid}.fetch.json"
        if frag_json.exists():
            try:
                prev = json.loads(frag_json.read_text())
                if prev.get("sha256") and prev.get("raw_path"):
                    cand = out_dir / prev["raw_path"]
                    if cand.is_file() and \
                            _sha256(cand.read_bytes()) == prev["sha256"]:
                        entry.update(outcome="skipped_existing",
                                     capture_id=cid,
                                     content_sha256=prev["sha256"])
                        outcomes["skipped_existing"] += 1
                        ledger["references"].append(entry)
                        content_seen.setdefault(prev["sha256"],
                                                prev["raw_path"])
                        continue
            except Exception:  # noqa: BLE001 - fall through to refetch
                pass
        pending.append((ref, entry, cid))

    print(f"pending fetches: {len(pending)} "
          f"(workers={args.workers}, delay={args.delay}s each)")
    _flush_ledger(ledger_path, ledger, outcomes, total_bytes)

    # Phase 2 — bounded parallel fetch. Each worker paces itself; the
    # shared httpx client is thread-safe. Results return to the main
    # thread for validation, content-addressed storage and ledgering.
    import threading  # noqa: PLC0415
    from concurrent.futures import ThreadPoolExecutor, as_completed  # noqa: PLC0415

    local = threading.local()

    def _worker_dl() -> _Downloader:
        d = getattr(local, "dl", None)
        if d is None:
            d = _Downloader(client, args.delay, args.timeout,
                            args.max_retries, args.max_bytes)
            local.dl = d
        return d

    def _fetch(item):
        ref, entry, cid = item
        url = ref["fetch_url"]
        try:
            dl = _worker_dl()
            result = dl.get_bytes(url)
            # encryptedId tokens can expire server-side (HTTP 500);
            # fall back to the durable filePath identifier when the
            # record carried both.
            if (result["http_status"] != 200 and result["error"]
                    and ref.get("id_kind") == "encryptedId"
                    and ref.get("file_path_observed")):
                alt = (NEPSE_BASE
                       + "/api/nots/security/fetchFiles?fileLocation="
                       + str(ref["file_path_observed"]))
                alt_result = dl.get_bytes(alt)
                if alt_result["http_status"] == 200 and not alt_result["error"]:
                    alt_result["final_url"] = alt
                    alt_result["_used_url"] = alt
                    result = alt_result
                    entry["fetch_url_used"] = "fileLocation_fallback"
                else:
                    entry["fallback_status"] = alt_result["http_status"]
                    entry["fallback_error"] = alt_result["error"]
        except Exception as exc:  # noqa: BLE001
            result = {"http_status": None, "body": b"", "headers": {},
                      "final_url": url,
                      "error": f"worker:{type(exc).__name__}",
                      "attempts": 0}
        return ref, entry, cid, result

    done_count = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(_fetch, it) for it in pending]
        for fut in as_completed(futures):
            ref, entry, cid, result = fut.result()
            done_count += 1
            body = result["body"]
            sha = _sha256(body) if body else None
            doc_kind = ("corporate_action"
                        if ref["endpoint"] in ("dividend", "agm")
                        else "other")
            meta = sym_meta.get(ref["symbol"], {})
            used_url = result.pop("_used_url", ref["fetch_url"])
            problems = _fragment_record(
                cid, used_url, result, None, ref["symbol"],
                meta.get("security_id"), meta.get("isin"),
                ref.get("submitted_date"), ref["endpoint"], doc_kind,
                {"reference_id": ref["reference_id"],
                 "record_id": ref.get("record_id"),
                 "news_type": ref.get("news_type"),
                 "report_type": ref.get("report_type"),
                 "fiscal_year": ref.get("fiscal_year"),
                 "document_type": ref.get("document_type")})
            entry.update(http_status=result["http_status"],
                         content_sha256=sha, byte_size=len(body))
            if result["http_status"] != 200 or result["error"]:
                entry.update(outcome="unavailable",
                             reason=result["error"] or
                             f"http_{result['http_status']}")
                outcomes["unavailable"] += 1
            elif problems["validation_problems"]:
                entry.update(outcome="quarantined",
                             reason=";".join(problems["validation_problems"]))
                outcomes["quarantined"] += 1
            else:
                raw_rel, is_new = _store_payload(sha, body, out_dir,
                                               content_seen)
                if is_new:
                    outcome = "downloaded"
                    outcomes["downloaded"] += 1
                    total_bytes += len(body)
                else:
                    outcome = "duplicate_content"
                    outcomes["duplicate_content"] += 1
                problems["raw_path"] = raw_rel
                frag_json = frag_dir / f"{cid}.fetch.json"
                frag_json.write_text(json.dumps(problems, indent=1,
                                                sort_keys=True) + "\n")
                entry.update(outcome=outcome, capture_id=cid,
                             raw_path=raw_rel)
            ledger["references"].append(entry)
            if done_count % 25 == 0:
                print(f"  {done_count}/{len(pending)} fetched "
                      f"(dl={outcomes['downloaded']} "
                      f"dup={outcomes['duplicate_content']} "
                      f"unavail={outcomes['unavailable']} "
                      f"quar={outcomes['quarantined']})")
                _flush_ledger(ledger_path, ledger, outcomes, total_bytes)

    _flush_ledger(ledger_path, ledger, outcomes, total_bytes)
    print(json.dumps({"outcomes": outcomes, "total_bytes": total_bytes,
                      "ledger": str(ledger_path)}, indent=1))
    return 0


def _flush_ledger(path: Path, ledger: dict, outcomes: dict,
                  total_bytes: int):
    ledger["summary"] = {**outcomes, "total_bytes": total_bytes,
                         "references_recorded": len(ledger["references"])}
    path.write_text(json.dumps(ledger, indent=1, sort_keys=True) + "\n")


def cmd_payload_manifest(args) -> int:
    """Emit the raw-payload accessibility manifest for Agent 3.

    Maps every content-addressed payload to its sha256, byte size,
    repo-relative path, and every capture_id / reference_id / symbol
    whose provenance fragment points at it. Deterministic (sorted).
    """
    out_dir = Path(args.out_dir)
    frag_dir = out_dir / "fragments"
    payloads: dict[str, dict] = {}
    captures = []
    for fp in sorted(frag_dir.glob("*.fetch.json")):
        try:
            rec = json.loads(fp.read_text())
        except Exception as e:  # noqa: BLE001
            print(f"WARN: unreadable fragment {fp.name}: {e}")
            continue
        if rec.get("validation_problems") or not rec.get("raw_path"):
            continue
        raw_rel = rec["raw_path"]
        raw_path = out_dir / raw_rel
        entry = payloads.setdefault(raw_rel, {
            "raw_path": raw_rel,
            "payload_file": raw_path.name,
            "sha256": rec.get("sha256"),
            "byte_size": rec.get("byte_size"),
            "capture_ids": [], "reference_ids": [], "symbols": [],
            "endpoints": [],
        })
        entry["capture_ids"].append(rec.get("capture_id"))
        p158 = rec.get("p158") or {}
        if p158.get("reference_id"):
            entry["reference_ids"].append(p158["reference_id"])
        if rec.get("symbol"):
            entry["symbols"].append(rec["symbol"])
        if p158.get("endpoint"):
            entry["endpoints"].append(p158["endpoint"])
        captures.append({
            "capture_id": rec.get("capture_id"),
            "reference_id": p158.get("reference_id"),
            "symbol": rec.get("symbol"),
            "endpoint": p158.get("endpoint"),
            "raw_path": raw_rel,
            "sha256": rec.get("sha256"),
            "byte_size": rec.get("byte_size"),
            "request_url": rec.get("request_url"),
            "retrieved_at": rec.get("retrieved_at"),
        })
    for e in payloads.values():
        for k in ("capture_ids", "reference_ids", "symbols", "endpoints"):
            e[k] = sorted(set(e[k]))
    manifest = {
        "artifact": "p158_payload_accessibility_manifest",
        "generated_at": _now(),
        "admitted_records": 0,
        "note": ("Payload .bin files are gitignored bulk artifacts kept "
                 "locally under the acquisition out-dir; this manifest is "
                 "the committed index. Verify: sha256sum <file> == "
                 "sha256; path is relative to the acquisition out-dir."),
        "acquisition_out_dir": str(out_dir),
        "payload_count": len(payloads),
        "capture_count": len(captures),
        "payloads": [payloads[k] for k in sorted(payloads)],
        "captures": captures,
    }
    out = Path(args.manifest_out)
    if out.exists():
        print(f"ERROR: refusing to overwrite {out}")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(f"wrote {out}: {len(payloads)} payloads, {len(captures)} captures")
    return 0


def cmd_assemble(args) -> int:
    import subprocess  # noqa: PLC0415
    cmd = [sys.executable, str(ROOT / "tools/p150_public_source_capture.py"),
           "assemble", "--fragments", str(Path(args.out_dir)),
           "--manifest-out", str(Path(args.manifest_out))]
    if args.attest_key_file:
        cmd += ["--attest-key-file", args.attest_key_file]
    return subprocess.call(cmd)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    pi = sub.add_parser("inventory")
    pi.add_argument("--delay", type=float, default=0.3)
    pi.set_defaults(fn=cmd_inventory)

    pd = sub.add_parser("download")
    pd.add_argument("--inventory", required=True)
    pd.add_argument("--out-dir", required=True)
    pd.add_argument("--ledger", default="evidence/p158_acquisition_ledger.json")
    pd.add_argument("--resume-ledger", action="store_true", default=True)
    pd.add_argument("--no-resume-ledger", dest="resume_ledger",
                    action="store_false")
    pd.add_argument("--delay", type=float, default=0.6)
    pd.add_argument("--workers", type=int, default=4)
    pd.add_argument("--timeout", type=float, default=60.0)
    pd.add_argument("--max-retries", type=int, default=3)
    pd.add_argument("--max-bytes", type=int, default=52428800)
    pd.add_argument("--limit", type=int, default=None)
    pd.add_argument("--only-symbol", default=None)
    pd.set_defaults(fn=cmd_download)

    ppm = sub.add_parser("payload-manifest")
    ppm.add_argument("--out-dir", required=True)
    ppm.add_argument("--manifest-out", required=True)
    ppm.set_defaults(fn=cmd_payload_manifest)

    pa = sub.add_parser("assemble")
    pa.add_argument("--out-dir", required=True)
    pa.add_argument("--manifest-out", required=True)
    pa.add_argument("--attest-key-file", default=None)
    pa.set_defaults(fn=cmd_assemble)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
