#!/usr/bin/env python3
"""P150 public primary-source capture adapter.

Fetches public artifacts over HTTP(S) and emits (a) preserved raw bytes and
(b) a p147.v1-compatible manifest fragment that can be fed to the hardened
P149 intake (`tools/p147_capture_intake.py import`).

Guarantees:
- Original response bytes preserved unmodified; SHA-256 + byte size recorded.
- Request URL, redirect chain, final URL, HTTP status, content type,
  timezone-aware retrieval timestamp and retrieval method recorded.
- Rejects non-2xx, empty bodies, disallowed content types and future-dated
  server Date headers.
- source_authority=official is only permitted for hosts on the official
  allowlist; mirrors must be declared secondary/synthetic.
- Never overwrites existing raw files or manifests.

Commands:
  fetch    --url URL --symbol SYM --document-kind KIND --out-dir DIR
           [--capture-id ID] [--security-id N] [--isin ISIN]
           [--effective-date YYYY-MM-DD] [--source-authority official|secondary|synthetic]
           [--timeout SEC]
  assemble --fragments DIR1 [DIR2 ...] --manifest-out M.json
           (validates each fragment then writes one p147.v1 manifest)
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlparse
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path


def _load_attestation_module():
    """P154: load the sibling attestation tool for assemble-time verify."""
    p = Path(__file__).resolve().parent / "p154_capture_attestation.py"
    spec = importlib.util.spec_from_file_location("p154_attestation", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_p154 = _load_attestation_module()

OFFICIAL_HOSTS = {
    "nepalstock.com.np", "www.nepalstock.com.np", "newweb.nepalstock.com",
    "nepse.com.np", "www.nepse.com.np",
    "cdsc.com.np", "www.cdsc.com.np",
}
ALLOWED_CONTENT_PREFIXES = (
    "application/json", "application/pdf", "text/", "application/xml",
    "application/zip", "image/", "application/vnd",
    "application/octet-stream",
)
DOC_KINDS = {
    "security_classification", "listing_notice", "trading_commencement",
    "corporate_action", "isin_allotment", "daily_bulletin",
    "floorsheet", "other",
}
AUTHORITIES = {"official", "secondary", "synthetic"}
CAPTURE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class FetchError(Exception):
    pass


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


REDIRECT_STATUSES = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 5


def _host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def _validate_fetch_url(url: str) -> list[str]:
    """Structural URL validation. Returns list of problems (empty = ok)."""
    problems = []
    try:
        p = urlparse(url)
    except ValueError as e:
        return [f"malformed_url:{e}"]
    if p.scheme != "https":
        problems.append(f"scheme_not_https:{p.scheme or 'none'}")
    if p.username is not None or p.password is not None:
        problems.append("userinfo_credentials_present")
    if not p.hostname:
        problems.append("hostname_missing")
    else:
        host = p.hostname.lower()
        if not re.match(r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$", host):
            problems.append(f"hostname_malformed:{host}")
    try:
        if p.port is not None and not (1 <= p.port <= 65535):
            problems.append(f"port_out_of_range:{p.port}")
    except ValueError:
        problems.append("port_malformed")
    return problems


def fetch_url(url: str, timeout: float,
              allowed_hosts: set[str] | None = None) -> dict:
    """GET url with manually validated redirects.

    Every hop (initial URL and each redirect target) must be a structurally
    valid https URL with no userinfo. When allowed_hosts is given, EVERY hop
    hostname must match the allowlist exactly — an official-source fetch can
    never be redirected onto an unapproved host. Relative redirects are
    resolved with urljoin. Raises FetchError on transport failure or policy
    violation; HTTP error statuses are returned for classification.
    """
    redirects: list[str] = []
    hops: list[dict] = []
    current = url

    class _RefuseRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None  # surface 3xx as HTTPError for manual validation

    opener = urllib.request.build_opener(_RefuseRedirect)

    for _hop in range(MAX_REDIRECTS + 1):
        url_problems = _validate_fetch_url(current)
        if url_problems:
            raise FetchError(f"URL rejected: {current}: {url_problems}")
        host = _host_of(current)
        if allowed_hosts is not None and host not in allowed_hosts:
            raise FetchError(
                f"redirect/host not in allowlist: {host} "
                f"(from {current})")
        req = urllib.request.Request(
            current, headers={"User-Agent": "p150-evidence-capture/1.0"})
        try:
            resp = opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            body = e.read() if e.fp else b""
            status = e.code
            headers = dict(e.headers or {})
            resp_headers = headers
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise FetchError(f"transport failure: {e}")
        else:
            status = resp.status
            resp_headers = dict(resp.headers)
            body = resp.read()
            resp.close()

        hops.append({"url": current, "status": status})
        if status in REDIRECT_STATUSES:
            loc = resp_headers.get("Location") or resp_headers.get("location")
            if not loc:
                return {"http_status": status, "final_url": current,
                        "redirects": redirects, "hops": hops,
                        "headers": resp_headers, "body": body,
                        "error": "redirect_without_location"}
            nxt = urljoin(current, loc)
            nxt_problems = _validate_fetch_url(nxt)
            if nxt_problems:
                raise FetchError(
                    f"redirect target rejected: {nxt}: {nxt_problems}")
            nxt_host = _host_of(nxt)
            if allowed_hosts is not None and nxt_host not in allowed_hosts:
                raise FetchError(
                    f"redirect to unapproved host: {nxt_host} "
                    f"(target {nxt})")
            redirects.append(nxt)
            current = nxt
            continue
        return {"http_status": status, "final_url": current,
                "redirects": redirects, "hops": hops,
                "headers": resp_headers, "body": body, "error": None}
    raise FetchError(f"too many redirects (>{MAX_REDIRECTS}) from {url}")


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


def cmd_fetch(args) -> int:
    url = args.url
    host = _host_of(url)
    authority = args.source_authority
    url_problems = _validate_fetch_url(url)
    if url_problems:
        print(f"ERROR: URL rejected: {url_problems}")
        return 1
    if authority == "official" and host not in OFFICIAL_HOSTS:
        print(f"ERROR: source_authority=official requires an official host; "
              f"{host or url} not in allowlist")
        return 1
    if authority == "synthetic":
        print("ERROR: synthetic authority cannot be produced by live fetch")
        return 1
    if args.document_kind not in DOC_KINDS:
        print(f"ERROR: document_kind must be one of {sorted(DOC_KINDS)}")
        return 1
    capture_id = args.capture_id or re.sub(r"[^A-Za-z0-9._-]", "-",
                                           f"{authority}-{host}-{args.document_kind}")[:64]
    if not CAPTURE_ID_RE.match(capture_id):
        print(f"ERROR: capture_id invalid: {capture_id}")
        return 1

    out_dir = Path(args.out_dir)
    try:
        result = fetch_url(
            url, args.timeout,
            allowed_hosts=OFFICIAL_HOSTS if authority == "official" else None)
    except FetchError as e:
        print(f"ERROR: {e}")
        return 1

    body = result["body"]
    ctype = (result["headers"].get("Content-Type")
             or result["headers"].get("content-type") or "")
    base_ctype = ctype.split(";")[0].strip().lower()
    record = {
        "capture_id": capture_id,
        "request_url": url,
        "final_url": result["final_url"],
        "redirects": result["redirects"],
        "hops": result.get("hops", []),
        "http_status": result["http_status"],
        "content_type": ctype,
        "retrieved_at": _utcnow(),
        "retrieval_method": f"https-get urllib timeout={args.timeout}s",
        "capture_environment": args.environment,
        "source_authority": authority,
        "document_kind": args.document_kind,
        "symbol": args.symbol,
        "security_id": args.security_id,
        "isin": args.isin,
        "effective_date": args.effective_date,
        "server_date_future": _server_date_future(result["headers"]),
        "transport_error": result["error"],
    }
    problems = []
    if result["http_status"] != 200:
        problems.append(f"http_status={result['http_status']}")
    if not body:
        problems.append("empty_body")
    if base_ctype and not any(base_ctype.startswith(p) for p in ALLOWED_CONTENT_PREFIXES):
        problems.append(f"content_type_not_allowed:{base_ctype}")
    if record["server_date_future"]:
        problems.append("server_date_in_future")
    record["byte_size"] = len(body)
    record["sha256"] = hashlib.sha256(body).hexdigest() if body else None
    record["validation_problems"] = problems

    out_dir.mkdir(parents=True, exist_ok=True)
    frag_dir = out_dir / "fragments"
    frag_dir.mkdir(exist_ok=True)
    raw_name = f"{capture_id}.bin"
    raw_path = frag_dir / raw_name
    if raw_path.exists():
        print(f"ERROR: refusing to overwrite {raw_path}")
        return 1
    if body:
        raw_path.write_bytes(body)
    record["raw_path"] = f"fragments/{raw_name}" if body else None
    frag_path = frag_dir / f"{capture_id}.fetch.json"
    if frag_path.exists():
        print(f"ERROR: refusing to overwrite {frag_path}")
        return 1
    frag_path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"capture_id": capture_id, "problems": problems,
                      "http_status": result["http_status"],
                      "byte_size": record["byte_size"],
                      "fragment": str(frag_path)}, indent=1))
    return 0 if not problems else 2


def _resolve_fragment_raw(frag_root: Path, raw_path) -> Path | None:
    """Resolve fragment raw_path inside frag_root; reject escapes."""
    if not isinstance(raw_path, str) or not raw_path:
        return None
    if raw_path.startswith("/") or ".." in Path(raw_path).parts:
        return None
    try:
        resolved = (frag_root / raw_path).resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    root_r = frag_root.resolve()
    if resolved != root_r and root_r not in resolved.parents:
        return None
    return resolved if resolved.is_file() else None


def cmd_assemble(args) -> int:
    captures = []
    seen_ids: set[str] = set()
    for d in args.fragments:
        frag_root = Path(d)
        frag_dir = frag_root / "fragments"
        if not frag_dir.is_dir():
            print(f"ERROR: no fragments dir in {d}")
            return 1
        for fp in sorted(frag_dir.glob("*.fetch.json")):
            try:
                rec = json.loads(fp.read_text())
            except Exception as e:
                print(f"ERROR: fragment {fp.name} unreadable: {e}")
                return 1
            if rec.get("validation_problems"):
                print(f"ERROR: fragment {fp.name} has problems "
                      f"{rec['validation_problems']}; not eligible for intake")
                return 1
            cid = rec.get("capture_id") or fp.stem.replace(".fetch", "")
            if not CAPTURE_ID_RE.match(str(cid)):
                print(f"ERROR: fragment {fp.name} invalid capture_id: {cid}")
                return 1
            if cid in seen_ids:
                print(f"ERROR: duplicate capture_id across fragments: {cid}")
                return 1
            seen_ids.add(cid)
            # P152: official authority requires independently checkable
            # provenance — fetch-record URLs on the official allowlist.
            if rec.get("source_authority") == "official":
                prov_urls = [rec.get("request_url"), rec.get("final_url")]
                hops = rec.get("hops")
                if isinstance(hops, list):
                    prov_urls += [h.get("url") for h in hops if isinstance(h, dict)]
                redirects = rec.get("redirects")
                if isinstance(redirects, list):
                    prov_urls += redirects
                ok = True
                for u in prov_urls:
                    if not u:
                        continue
                    if _validate_fetch_url(str(u)) or _host_of(str(u)) not in OFFICIAL_HOSTS:
                        print(f"ERROR: fragment {fp.name} official provenance URL "
                              f"rejected: {u}")
                        ok = False
                        break
                if not ok:
                    return 1
                if not rec.get("request_url") or not rec.get("final_url"):
                    print(f"ERROR: fragment {fp.name} official claim lacks "
                          f"request_url/final_url provenance")
                    return 1
            # P154: fetch-time attestation. A sibling .attest.json must
            # verify against the operator-held key — a present-but-invalid
            # or unverifiable attestation rejects the whole assemble.
            # Absent attestation is allowed but flagged DECLARED_UNATTESTED
            # so pre-P154 captures (e.g. Agent-4 NEPSE/CDSC) stay compatible
            # without ever being upgraded to verified authenticity.
            attest_file = _p154.attest_path(fp)
            attestation_status = "DECLARED_UNATTESTED"
            attestation_sha = None
            if attest_file.is_file():
                try:
                    key = _p154.load_key(getattr(args, "attest_key_file", None))
                except _p154.AttestationError as e:
                    print(f"ERROR: fragment {fp.name} has attestation but "
                          f"key unavailable: {e}")
                    return 1
                problems = _p154.verify_attestation(fp, attest_file, key)
                if problems:
                    print(f"ERROR: fragment {fp.name} attestation INVALID: "
                          + "; ".join(problems))
                    return 1
                attestation_status = "VERIFIED"
                attestation_sha = hashlib.sha256(
                    attest_file.read_bytes()).hexdigest()
            if not rec.get("raw_path"):
                print(f"ERROR: fragment {fp.name} has no raw artifact")
                return 1
            raw_file = _resolve_fragment_raw(frag_root, rec["raw_path"])
            if raw_file is None:
                print(f"ERROR: fragment {fp.name} raw_path escapes or missing: "
                      f"{rec['raw_path']}")
                return 1
            blob = raw_file.read_bytes()
            if len(blob) != rec.get("byte_size"):
                print(f"ERROR: fragment {fp.name} raw size mismatch: "
                      f"{len(blob)} != {rec.get('byte_size')}")
                return 1
            if hashlib.sha256(blob).hexdigest() != rec.get("sha256"):
                print(f"ERROR: fragment {fp.name} raw sha256 mismatch")
                return 1
            captures.append({
                "capture_id": cid,
                "source_authority": rec["source_authority"],
                "source_url_or_document_id": rec.get("final_url") or rec.get("request_url") or rec.get("source_url_or_document_id",""),
                "retrieved_at": rec["retrieved_at"],
                "capture_environment": rec["capture_environment"],
                "content_type": rec["content_type"],
                "sha256": rec["sha256"],
                "byte_size": rec["byte_size"],
                "raw_path": rec["raw_path"],
                "parser_version": "none",
                "document_kind": rec.get("document_kind"),
                "symbol": rec.get("symbol"),
                "security_id": rec.get("security_id"),
                "isin": rec.get("isin"),
                "effective_date": rec.get("effective_date"),
                "attestation_status": attestation_status,
                "attestation_sha256": attestation_sha,
                "notes": (f"p150 fetch: request={rec.get('request_url')} "
                          f"final={rec.get('final_url')} "
                          f"redirects={rec.get('redirects')} "
                          f"status={rec.get('http_status')}"),
            })
    if not captures:
        print("ERROR: no eligible fragments")
        return 1
    manifest = {
        "manifest_version": "p147.v1",
        "generated_at": _utcnow(),
        "generated_by": "p150_public_source_capture assemble",
        "notes": "assembled from p150 fetch fragments; intake via p147_capture_intake.py",
        "captures": captures,
    }
    out = Path(args.manifest_out)
    if out.exists():
        print(f"ERROR: refusing to overwrite {out}")
        return 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(f"wrote {out} with {len(captures)} capture(s)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pf = sub.add_parser("fetch")
    pf.add_argument("--url", required=True)
    pf.add_argument("--symbol", required=True)
    pf.add_argument("--document-kind", required=True)
    pf.add_argument("--out-dir", required=True)
    pf.add_argument("--capture-id", default=None)
    pf.add_argument("--security-id", default=None)
    pf.add_argument("--isin", default=None)
    pf.add_argument("--effective-date", default=None)
    pf.add_argument("--source-authority", default="official",
                    choices=sorted(AUTHORITIES))
    pf.add_argument("--environment", default="local-cli")
    pf.add_argument("--timeout", type=float, default=20.0)
    pf.set_defaults(fn=cmd_fetch)
    pa = sub.add_parser("assemble")
    pa.add_argument("--fragments", nargs="+", required=True)
    pa.add_argument("--manifest-out", required=True)
    pa.add_argument("--attest-key-file", default=None,
                    help="P154: key file (outside repo) or env "
                         "NEPSE_CAPTURE_KEY to verify fragment attestations")
    pa.set_defaults(fn=cmd_assemble)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
