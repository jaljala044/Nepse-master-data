#!/usr/bin/env python3
"""Agent-4 P155: NEPSE application-endpoint coverage probe (read-only).

Probes the anonymous-token NEPSE API application endpoints discovered in
nepse-client 0.1.4 data/API_ENDPOINTS.json:

  /api/nots/application/dividend/{company_id}
  /api/nots/application/agm/{company_id}
  /api/nots/application/reports/{company_id}
  /api/nots/application/fetchFiles?encryptedId=...
  /api/nots/security/fetchFiles?fileLocation=...
  /api/nots/news/notice/fetchFiles/{path}

For every symbol in the 77-symbol P150 cohort it records status, row
counts, fiscal-year coverage, submitted-date ranges, document metadata
counts, and a SHA-256 of each raw response. Real document ids collected
from payloads are then used to test the fetchFiles download paths
(metadata + body hash only; file bytes are not persisted).

Application records (dividends/AGM/reports) are exchange-published
corporate-action/application data, NOT verified lifecycle events;
admitted_records=0.

Usage: python3 tools/p155_application_endpoint_probe.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX_CSV = ROOT / "evidence/official_source_coverage_matrix_77_2026-12-01.csv"
OUT_JSON = ROOT / "evidence/p155_application_endpoint_probe_2026-12-01.json"
NEPSE_BASE = "https://nepalstock.com.np"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _raw_get(client, path: str) -> tuple[object, dict]:
    """GET via nepse-client anonymous token flow; capture raw response."""
    captured = []

    def hook(response):
        try:
            response.read()
            captured.append({
                "url": str(response.url),
                "status": response.status_code,
                "sha256": hashlib.sha256(response.content).hexdigest(),
                "bytes": len(response.content),
                "content_type": response.headers.get("Content-Type", ""),
            })
        except Exception:  # noqa: BLE001
            pass

    client.client.event_hooks["response"].append(hook)
    client_error = None
    try:
        payload = client.requestGETAPI(path)
    except Exception as exc:  # noqa: BLE001 - record, don't abort sweep
        payload = None
        client_error = {"exception": type(exc).__name__,
                        "detail": str(exc)[:200]}
    finally:
        if client.client.event_hooks["response"]:
            client.client.event_hooks["response"].pop()
    meta = captured[-1] if captured else {}
    if client_error:
        meta["client_error"] = client_error
    return payload, meta


def _iter_records(payload):
    if isinstance(payload, list):
        for r in payload:
            yield r
    elif isinstance(payload, dict):
        for key in ("content", "data", "results"):
            v = payload.get(key)
            if isinstance(v, list):
                for r in v:
                    yield r
                return


def _summarize(rows: list) -> dict:
    """Extract lifecycle-adjacent fields from application records."""
    fy_names, submitted, news_dates, doc_count = set(), [], [], 0
    doc_refs = []
    news_types = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        fr = r.get("fiscalReport") or {}
        fy = (fr.get("financialYear") or {}).get("fyName")
        if fy:
            fy_names.add(fy)
        cn = r.get("companyNews") or {}
        if cn.get("newsType"):
            news_types.add(cn["newsType"])
        body = cn.get("newsBody") or ""
        for m in re.findall(r"(?:AGM Date|Date|Fiscal Year)[:\s]*([0-9/\-A-Za-z ]+)", body):
            news_dates.append(m.strip()[:20])
        for doc in (r.get("applicationDocumentDetailsList") or []):
            if isinstance(doc, dict):
                doc_count += 1
                if doc.get("encryptedId") or doc.get("filePath"):
                    doc_refs.append({"filePath": doc.get("filePath"),
                                     "encryptedId": doc.get("encryptedId"),
                                     "submittedDate": doc.get("submittedDate")})
        sd = r.get("submittedDate")
        if isinstance(sd, str):
            submitted.append(sd[:10])
    submitted = sorted(set(submitted))
    return {
        "row_count": len(rows),
        "fiscal_years": sorted(fy_names),
        "submitted_min": submitted[0] if submitted else None,
        "submitted_max": submitted[-1] if submitted else None,
        "news_types": sorted(news_types),
        "news_body_date_mentions": sorted(set(news_dates))[:20],
        "document_count": doc_count,
        "sample_documents": doc_refs[:3],
    }


def main() -> int:
    from nepse_client import NepseClient  # noqa: PLC0415

    symbols = []
    with MATRIX_CSV.open() as fh:
        for row in csv.DictReader(fh):
            symbols.append(row["symbol"])
    symbols = sorted(set(symbols))
    print(f"cohort symbols: {len(symbols)}")

    client = NepseClient(timeout=30)

    payload, meta = _raw_get(client, "/api/nots/company/list")
    company_map = {c.get("symbol"): c.get("id") for c in _iter_records(payload)
                   if isinstance(c, dict)}
    print(f"company list: {len(company_map)} symbols, sha256={meta.get('sha256','')[:12]}")

    results = {"artifact": "p155_application_endpoint_probe",
               "generated_at": _now(), "admitted_records": 0,
               "evidence_caveat": ("Application records are exchange-published "
                                   "corporate-action/application data, NOT "
                                   "verified lifecycle events; embedded "
                                   "security objects are current-state fields. "
                                   "No admission."),
               "company_list_meta": meta,
               "endpoints": {}, "symbols": {}}

    endpoints = ("dividend", "agm", "reports")
    all_doc_refs = []
    for i, sym in enumerate(symbols):
        cid = company_map.get(sym)
        entry = {"company_id": cid}
        if cid is None:
            entry["error"] = "symbol_not_in_company_list"
            results["symbols"][sym] = entry
            continue
        for ep in endpoints:
            p, m = _raw_get(client, f"/api/nots/application/{ep}/{cid}")
            rows = list(_iter_records(p)) if p is not None else []
            summ = _summarize(rows)
            summ.update(http_status=m.get("status"),
                        response_sha256=m.get("sha256"),
                        response_bytes=m.get("bytes"),
                        content_type=m.get("content_type"))
            if m.get("client_error"):
                summ["client_error"] = m["client_error"]
            for d in summ.pop("sample_documents"):
                if d.get("encryptedId") or d.get("filePath"):
                    all_doc_refs.append({"symbol": sym, "endpoint": ep, **d})
            entry[ep] = summ
            time.sleep(0.25)
        results["symbols"][sym] = entry
        if (i + 1) % 10 == 0:
            print(f"  {i+1}/{len(symbols)} symbols done")

    results["document_refs_discovered"] = len(all_doc_refs)

    # fetchFiles probes with REAL ids harvested from payloads
    enc = next((d["encryptedId"] for d in all_doc_refs if d.get("encryptedId")), None)
    fpath = next((d["filePath"] for d in all_doc_refs if d.get("filePath")), None)
    fetch_probes = [
        ("application_fetchFiles_real_id",
         "/api/nots/application/fetchFiles?encryptedId=" + (enc or ""), enc is not None),
        ("security_fetchFiles_real_path",
         "/api/nots/security/fetchFiles?fileLocation=" + (fpath or ""), fpath is not None),
    ]
    # notice fetchFiles needs a noticeFilePath; sample the notice endpoint
    np_, nm_ = _raw_get(client, "/api/nots/news/notice/all?page=0&size=3")
    npath = None
    for item in _iter_records(np_) or []:
        if isinstance(item, dict) and item.get("noticeFilePath"):
            npath = item["noticeFilePath"]
            break
        c = item.get("content") if isinstance(item, dict) else None
        if isinstance(c, dict) and c.get("noticeFilePath"):
            npath = c["noticeFilePath"]
            break
    if npath:
        fetch_probes.append(("notice_fetchFiles_real_path",
                             "/api/nots/news/notice/fetchFiles/" + npath, True))
    results["notice_sample_meta"] = nm_

    for name, path, is_real in fetch_probes:
        p, m = _raw_get(client, path)
        results["endpoints"][name] = {
            "url": NEPSE_BASE + path.split("?")[0] + ("?<redacted-id>" if "?" in path else path),
            "id_source": "real_payload_document" if is_real else "none_found",
            "http_status": m.get("status"),
            "response_sha256": m.get("sha256"),
            "response_bytes": m.get("bytes"),
            "content_type": m.get("content_type"),
            "client_error": m.get("client_error"),
            "note": ("real document id from application payload" if is_real
                     else "no document id available; skipped")}
        print(f"fetchFiles {name}: status={m.get('status')} bytes={m.get('bytes')}")
        time.sleep(0.3)

    OUT_JSON.write_text(json.dumps(results, indent=2) + "\n")
    print(f"wrote {OUT_JSON}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
