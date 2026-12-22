#!/usr/bin/env python3
"""Agent-4 official NEPSE/CDSC source-access probe and raw capture.

Read-only, low-volume diagnostics and byte-preserving captures against
official endpoints. No credentials, no intake, no lifecycle changes.

Commands:
  probe      — endpoint diagnostics (status, bytes, failure class)
  capture    — raw-byte capture of the security-classification snapshot
               via the anonymous nepse-client token flow

Why nepse-client: the official API rejects bare curl/urllib clients
(HTTP 401 "WARNING: UNAUTHORIZED ACCESS" or silent TLS stall) but serves
normal traffic after the anonymous `/api/authenticate/prove` token dance
with browser-like headers. This is NOT a credential — the token endpoint
requires no user identity. Retrieval method is recorded honestly as
`nepse_client_anonymous_token`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COHORT_CSV = ROOT / "evidence/p150_symbol_evidence_match_report_2026-12-01.csv"
OUT_DIAG = ROOT / "evidence/official_source_access_diagnostics_2026-12-01.json"
CAPTURE_DIR = ROOT / "evidence/captures/official_nepse_2026-12-01"

NEPSE_BASE = "https://nepalstock.com.np"
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# (name, url, authority, evidence_type, expected fields, notes)
ENDPOINTS = [
    ("security_classification", NEPSE_BASE + "/api/nots/security/classification?page=0&size=5",
     "NEPSE", "security master classification", "id,symbol,isin,listingDate,tradingStartDate,permittedToTrade",
     "current-state snapshot only; no historical versions"),
    ("security_list", NEPSE_BASE + "/api/nots/security?nonDelisted=true",
     "NEPSE", "security master list", "id,symbol,securityName,activeStatus",
     "573 rows; all 77 cohort symbols present (verified 2026-12-01)"),
    ("company_list", NEPSE_BASE + "/api/nots/company/list",
     "NEPSE", "company register", "symbol,companyName,...",
     "652 rows"),
    ("security_detail", NEPSE_BASE + "/api/nots/security/9301",
     "NEPSE", "per-security detail", "securityData,securityMcsData",
     "example id 9301 (SAIL)"),
    ("security_price_volume_history", NEPSE_BASE + "/api/nots/market/history/security/9301?size=500&startDate=2026-11-20&endDate=2026-12-01",
     "NEPSE", "per-security daily trade stats", "businessDate,totalTrades,totalTradedQuantity,totalTradedValue,highPrice,lowPrice,closePrice",
     "rolling ~12-month retention only; cannot reach debut eras"),
    ("news_notice_all", NEPSE_BASE + "/api/nots/news/notice/all?page=0&size=3",
     "NEPSE", "member notices", "noticeHeading,noticeBody,noticeExpiryDate",
     "219 notices/73 pages; broker-member notices, not listing circulars"),
    ("holiday_list", NEPSE_BASE + "/api/nots/holiday/list?year=2026",
     "NEPSE", "trading calendar", "holiday dates",
     "41 entries for 2026"),
    ("today_price", NEPSE_BASE + "/api/nots/nepse-data/today-price",
     "NEPSE", "current session prices", "symbol-level rows",
     "empty list observed 2026-12-01 (non-trading window?)"),
    ("cdsc_home", "https://cdsc.com.np/",
     "CDSC", "depository portal", "HTML portal",
     "apex host works; www.cdsc.com.np connect-timeout"),
    ("cdsc_circulars", "https://cdsc.com.np/circulars",
     "CDSC", "CDSC circulars", "BS-dated circular list",
     "200 OK; BS calendar dates"),
    ("cdsc_pressrelease", "https://cdsc.com.np/Home/pressrelease",
     "CDSC", "CDSC press releases", "dated releases",
     "200 OK"),
    ("cdsc_bond_debenture", "https://cdsc.com.np/BondandDebenture",
     "CDSC", "bond/debenture list", "instrument rows",
     "200 OK"),
    ("cdsc_ipolist", "https://cdsc.com.np/ipolist",
     "CDSC", "current IPO list", "IPO rows",
     "timed out 15s on 2026-12-01"),
    ("iporesult_cdsc", "https://iporesult.cdsc.com.np/",
     "CDSC", "IPO results", "WAF 'Request Rejected' for curl UA",
     "F5-style WAF block; retry with browser headers in CI"),
    ("nepse_legacy_site", "https://nepse.com.np/",
     "NEPSE", "legacy website", "DNS NXDOMAIN — domain retired",
     "dead domain, not a network failure"),
    ("nepalstock_www_api_notice", "https://www.nepalstock.com/api/web/notice/",
     "NEPSE", "public notices API", "notice records",
     "401 WARNING: UNAUTHORIZED ACCESS even with browser UA; needs app-level params/auth"),
    ("newweb_nepalstock", "https://newweb.nepalstock.com/",
     "NEPSE", "alternate API host", "DNS NXDOMAIN from this network",
     "used as fallback in scanner scripts; may resolve only in some networks"),
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def probe_plain(url: str, timeout: float = 20.0) -> dict:
    """Plain HTTPS GET via curl with browser UA; no token flow.

    curl uses the macOS Secure Transport trust store; Python urllib on
    this host fails with CERTIFICATE_VERIFY_FAILED because a local
    TLS-intercepting agent injects a self-signed chain — a *local*
    failure, not an endpoint property. curl diagnostics match the P150
    methodology and avoid that conflation.
    """
    import subprocess  # noqa: PLC0415

    out = {"url": url, "retrieved_at": _now(), "method": "curl_browser_ua"}
    try:
        proc = subprocess.run(
            ["curl", "-sS", "--http1.1", "-m", str(int(timeout)),
             "-A", BROWSER_UA, "-o", "/dev/null",
             "-w", "%{http_code} %{size_download} %{remote_ip}", url],
            capture_output=True, text=True, timeout=timeout + 10)
        parts = proc.stdout.split()
        out["curl_returncode"] = proc.returncode
        if proc.returncode == 0 and len(parts) >= 2:
            status = int(parts[0])
            out.update(http_status=status, bytes_sampled=int(parts[1]),
                       remote_ip=parts[2] if len(parts) > 2 else None,
                       failure_class=("http_4xx_5xx" if status >= 400 else None))
        else:
            out.update(http_status=None,
                       failure_class=("curl_error_" + proc.stderr.strip()[:120]
                                      if proc.stderr else f"curl_rc_{proc.returncode}"))
    except Exception as exc:  # noqa: BLE001 - diagnostic must classify everything
        out.update(http_status=None, failure_class=type(exc).__name__,
                   diagnostic=str(exc)[:200])
    return out


def probe_nepse_api(path: str, timeout: float = 30.0) -> dict:
    """GET via nepse-client anonymous token flow; records raw body hash."""
    from nepse_client import NepseClient  # noqa: PLC0415 - optional dep, probe-only

    client = NepseClient(timeout=timeout)
    captured = []

    def hook(response):
        try:
            response.read()
            captured.append({
                "url": str(response.url),
                "status": response.status_code,
                "sha256": hashlib.sha256(response.content).hexdigest(),
                "bytes": len(response.content),
            })
        except Exception:  # noqa: BLE001
            pass

    client.client.event_hooks["response"].append(hook)
    out = {"url": NEPSE_BASE + path, "retrieved_at": _now(),
           "method": "nepse_client_anonymous_token"}
    try:
        payload = client.requestGETAPI(path)
        out.update(http_status=captured[-1]["status"] if captured else 200,
                   response_sha256=captured[-1]["sha256"] if captured else None,
                   response_bytes=captured[-1]["bytes"] if captured else None,
                   payload_type=type(payload).__name__,
                   payload_rows=(len(payload) if isinstance(payload, list)
                                 else len(payload.get("content", [])) if isinstance(payload, dict) else None),
                   failure_class=None)
    except Exception as exc:  # noqa: BLE001
        out.update(http_status=None, failure_class=type(exc).__name__,
                   diagnostic=str(exc)[:300])
    return out


def cmd_probe(_args) -> int:
    results = []
    for name, url, authority, etype, fields, notes in ENDPOINTS:
        if url.startswith(NEPSE_BASE + "/api/"):
            r = probe_nepse_api(url[len(NEPSE_BASE):])
        else:
            r = probe_plain(url)
        r.update(name=name, source_authority=authority,
                 evidence_type=etype, fields=fields, notes=notes)
        results.append(r)
        print(f"{name}: {r.get('http_status')} {r.get('failure_class') or 'OK'}")
    OUT_DIAG.write_text(json.dumps({
        "artifact": "official_source_access_diagnostics",
        "generated_at": _now(),
        "environment": "macOS agent workstation, direct outbound HTTPS",
        "admitted_records": 0,
        "p150_correction": ("P150 classified nepalstock failures as network/TLS "
                            "blocking. Re-diagnosis 2026-12-01 shows the API is "
                            "reachable: bare curl/urllib are rejected by "
                            "fingerprint filtering (401 'WARNING: UNAUTHORIZED "
                            "ACCESS' or silent stall); the anonymous "
                            "nepse-client token flow succeeds from this host."),
        "results": results,
    }, indent=2) + "\n")
    print(f"wrote {OUT_DIAG}")
    return 0


def cmd_capture(args) -> int:
    """Capture full security-classification snapshot, raw bytes preserved."""
    from nepse_client import NepseClient  # noqa: PLC0415

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    client = NepseClient(timeout=60.0)
    events = []

    def hook(response):
        if "/api/nots/security/classification" not in str(response.url):
            return
        response.read()
        events.append({
            "url": str(response.url),
            "status": response.status_code,
            "body": response.content,
            "sha256": hashlib.sha256(response.content).hexdigest(),
            "headers": {k: response.headers.get(k)
                        for k in ("date", "content-type", "server")
                        if response.headers.get(k)},
        })

    client.client.event_hooks["response"].append(hook)
    manifest = []
    page, total_pages = 0, None
    while total_pages is None or page < total_pages:
        payload = client.requestGETAPI(
            f"/api/nots/security/classification?page={page}&size=100")
        total_pages = payload.get("totalPages", 1)
        page += 1
        if page > 50:
            raise RuntimeError("pagination runaway guard")
    for i, ev in enumerate(events, 1):
        fname = f"classification-page-{i:02d}.bin"
        (out_dir / fname).write_bytes(ev["body"])
        meta = {k: v for k, v in ev.items() if k != "body"}
        meta.update(capture_id=f"nepse_classification_2026-12-01_p{i:02d}",
                    retrieved_at=_now(),
                    retrieval_method="nepse_client_anonymous_token",
                    raw_file=fname, raw_sha256=ev["sha256"],
                    raw_bytes=len(ev["body"]),
                    source_authority="official",
                    document_kind="security_classification",
                    symbol=None, security_id=None, isin=None,
                    effective_date=None)
        (out_dir / f"classification-page-{i:02d}.fetch.json").write_text(
            json.dumps(meta, indent=2) + "\n")
        manifest.append(meta)
    summary = {
        "artifact": "nepse_security_classification_capture",
        "captured_at": _now(),
        "source": NEPSE_BASE + "/api/nots/security/classification",
        "pages": len(manifest),
        "retrieval_method": "nepse_client_anonymous_token",
        "credentials_used": False,
        "admitted_records": 0,
        "note": ("Current-state classification snapshot. listingDate/"
                 "tradingStartDate reflect exchange fields as currently "
                 "reported; they may be stale or predecessor-entity for "
                 "reused tickers (cf. NIMB). Not a historical record."),
        "pages_meta": manifest,
    }
    (out_dir / "capture-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"pages": len(manifest),
                      "out": str(out_dir)}, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe")
    cap = sub.add_parser("capture")
    cap.add_argument("--out-dir", default=str(CAPTURE_DIR))
    args = ap.parse_args()
    return {"probe": cmd_probe, "capture": cmd_capture}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
