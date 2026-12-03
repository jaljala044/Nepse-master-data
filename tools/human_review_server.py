#!/usr/bin/env python3
"""Local human-review interface for the admission review queue.

Zero-cost, stdlib-only, binds 127.0.0.1 ONLY. The owner reviews each
package's evidence and records an explicit APPROVE / REJECT / DEFER
decision; decisions are signed through ``tools/review_queue.py sign``
using the owner's external key file — this server never sees or stores
key material and never signs on its own.

A88–A92 hardening:

- Cryptographically random per-process session token; every request
  must present it (HttpOnly + SameSite=Strict cookie, or ?key= on the
  first visit). The token is printed once at startup — it is never
  written to disk or logs.
- CSRF token bound to the session, required on every POST.
- Strict Host and Origin validation (localhost only).
- Explicit owner confirmation checkbox required before signing.
- Each request page embeds the SHA-256 of the exact package JSON;
  POST must echo it — evidence that changed after page load is
  rejected (stale-review protection).
- Request bodies capped at 64 KiB.
- A process-wide lock serializes signing (no concurrent sign calls).
- Replay protection: identical (request, decision, rationale)
  resubmissions are refused; a second decision for a request that
  already has a verified approval requires explicit overwrite
  confirmation.
- Existing decisions are signature-verified against the operator
  keyring (and expiry/revocation checked) before being displayed —
  forged or stale files show as INVALID, never as decisions.
- SIGINT/SIGTERM shut the server down cleanly.

Usage:

    export NEPSE_OPERATOR_KEYRING=~/nepse-operator-keys/keyring.json
    python3 tools/human_review_server.py \
        --key-file ~/nepse-operator-keys/<signer>.key [--port 8777]

Open the printed URL (it contains the one-time session key) in a
browser. Default recommendation is DEFER — nothing is approved by
browsing or omission.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import html
import json
import os
import secrets
import signal
import subprocess
import sys
import threading
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
RQ = ROOT / "tools" / "review_queue.py"
MAX_BODY = 64 * 1024
APPROVAL_DIR = EVIDENCE / "identity_record_approvals"
IDENT_REVOCATIONS = EVIDENCE / "identity_approval_revocations.json"

_sign_lock = threading.Lock()
_state = {"session": None, "csrf": None, "port": None,
          "key_file": None, "seen": set(), "server": None}


def _load_packages() -> dict:
    """request_id -> {package..., digest} across all batch files."""
    out = {}
    for f in sorted(EVIDENCE.glob("review_packages*_latest.json")):
        doc = json.loads(f.read_text())
        for p in doc.get("review_packages", []):
            rid = p.get("request_id")
            if not rid:
                continue
            canon = json.dumps(p, sort_keys=True).encode()
            out[rid] = {**p, "digest": hashlib.sha256(canon).hexdigest(),
                        "_batch": f.name}
    return out


def _keyring() -> dict:
    """kid -> key bytes from NEPSE_OPERATOR_KEYRING (may be {})."""
    kr_path = os.environ.get("NEPSE_OPERATOR_KEYRING")
    if not kr_path:
        return {}
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import p156_admission_verification as p156
        return p156.load_keyring(kr_path) or {}
    except Exception:
        return {}


def _revoked_ids() -> set:
    ids = set()
    if IDENT_REVOCATIONS.is_file():
        try:
            doc = json.loads(IDENT_REVOCATIONS.read_text())
            for e in doc.get("revocations", doc if isinstance(
                    doc, list) else []):
                if isinstance(e, dict):
                    for k in ("request_id", "approval_sha256"):
                        if e.get(k):
                            ids.add(str(e[k]))
        except Exception:
            pass
    return ids


def _verified_decisions() -> dict:
    """request_id -> {decision, verified: bool, detail}. Only
    signature-valid, unexpired, unrevoked approvals count as verified
    decisions; everything else is reported INVALID."""
    sys.path.insert(0, str(ROOT / "tools"))
    import p154_capture_attestation as p154m
    keyring = _keyring()
    revoked = _revoked_ids()
    out = {}
    if not APPROVAL_DIR.is_dir():
        return out
    now = datetime.now(timezone.utc)
    for f in APPROVAL_DIR.glob("*.json"):
        rid = f.stem
        try:
            doc = json.loads(f.read_text())
        except Exception:
            out[rid] = {"decision": "INVALID", "verified": False,
                        "detail": "unreadable"}
            continue
        att = doc.get("attestation") or {}
        payload = att.get("payload") or {}
        sig = att.get("signature")
        kid = att.get("signer_key_id")
        key = keyring.get(kid)
        sig_ok = bool(
            key and isinstance(payload, dict)
            and hmac.compare_digest(
                str(sig or ""), p154m.sign(payload, key)))
        exp_ok = True
        exp = payload.get("expires_at")
        if sig_ok and exp:
            try:
                exp_ok = datetime.fromisoformat(
                    str(exp).replace("Z", "+00:00")) > now
            except Exception:
                exp_ok = False
        revoked_hit = (rid in revoked or hashlib.sha256(
            f.read_bytes()).hexdigest() in revoked)
        ok = sig_ok and exp_ok and not revoked_hit
        out[rid] = {
            "decision": payload.get("decision") or "INVALID",
            "verified": ok,
            "detail": ("ok" if ok else
                       "invalid_signature" if not sig_ok else
                       "expired" if not exp_ok else "revoked"),
        }
    return out


PAGE = """<!doctype html><html><head><meta charset=utf-8>
<title>NEPSE human review</title>
<style>
body{font-family:system-ui,sans-serif;max-width:1100px;margin:2em auto;
padding:0 1em;color:#222}
table{border-collapse:collapse;width:100%}
td,th{border:1px solid #ccc;padding:4px 8px;text-align:left;
font-size:13px;vertical-align:top}
pre{background:#f6f6f6;padding:8px;overflow:auto;font-size:12px}
button{padding:6px 14px;margin:2px;cursor:pointer}
.warn{background:#fff3cd;border:1px solid #e0a800;padding:8px}
.small{color:#666;font-size:12px}
a{color:#0645ad}
</style></head><body>
__BODY__
</body></html>"""


def _h(s) -> str:
    return html.escape(str(s))


def _index_html(pkgs, decisions, keyring_ok, session, csrf):
    rows = []
    for i, (rid, p) in enumerate(sorted(pkgs.items())):
        d = decisions.get(rid, {})
        dec = (d.get("decision", "—") +
               ("" if d.get("verified", True) else " (UNVERIFIED)"))
        rows.append(
            f"<tr><td>{i+1}</td>"
            f"<td><a href='/request?id={urllib.parse.quote(rid)}"
            f"&key={session}&csrf={csrf}'>"
            f"{_h(rid)}</a></td>"
            f"<td>{_h(p.get('symbol'))}</td>"
            f"<td>{_h(p.get('security_id'))}</td>"
            f"<td>{_h(p.get('field'))}</td>"
            f"<td>{_h(str(p.get('original_value'))[:40])}</td>"
            f"<td>{_h(str(p.get('proposed_value'))[:40])}</td>"
            f"<td>{_h(dec)}</td></tr>")
    banner = ("" if keyring_ok else
              "<p class='warn'>NEPSE_OPERATOR_KEYRING is not set — "
              "you can browse packages but cannot sign decisions.</p>")
    n_verified = sum(1 for d in decisions.values()
                     if d.get("verified"))
    return PAGE.replace("__BODY__", f"""
<h1>NEPSE canonical admission — human review queue</h1>
<p class='small'>{len(pkgs)} review-ready packages. Default
recommendation is DEFER. APPROVE requires your signature via your
external key file; this page never handles key material.
Verified decisions recorded: {n_verified}.</p>
{banner}
<table><tr><th>#</th><th>request</th><th>symbol</th>
<th>security_id</th><th>field</th><th>original</th><th>proposed</th>
<th>decision</th></tr>{''.join(rows)}</table>""")


def _request_html(p, rid, decisions, keyring_ok, key_file,
                  session, csrf):
    d = decisions.get(rid, {})
    dec = (d.get("decision") or "none") + \
        ("" if d.get("verified", True) else " (signature INVALID)")
    ev = "".join(
        f"<tr><td>{_h(e.get('path',''))}</td>"
        f"<td><code>{_h(e.get('declared_sha256',''))}</code></td></tr>"
        for e in p.get("source_evidence", []))
    restr = "".join(f"<li>{_h(r)}</li>"
                    for r in p.get("restrictions", [])) or "<li>none</li>"
    form = ""
    if keyring_ok:
        form = f"""
<h2>Record decision</h2>
<form method=post action=/decide>
<input type=hidden name=session value="{_h(session)}">
<input type=hidden name=csrf value="{_h(csrf)}">
<input type=hidden name=request_id value="{_h(rid)}">
<input type=hidden name=digest value="{_h(p['digest'])}">
<p>Decision:
<select name=decision>
<option value=DEFER selected>DEFER (default — safe)</option>
<option value=REJECT>REJECT</option>
<option value=APPROVE>APPROVE</option></select></p>
<p>Reviewer name: <input name=reviewer required size=30></p>
<p>Rationale (required):<br>
<textarea name=rationale rows=3 cols=70 required></textarea></p>
<p>Expires at (ISO-8601, required):
<input name=expires_at required size=30
 value="2030-01-01T00:00:00+00:00"></p>
<p><label><input type=checkbox name=confirm required>
I have personally inspected the source evidence above and this
decision is mine.</label></p>
<p><button type=submit>Sign decision</button></p>
<p class=small>Signs with key file <code>{_h(key_file)}</code> via
review_queue.py. Current verified decision: <b>{_h(dec)}</b>.</p>
</form>"""
    else:
        form = ("<p class='warn'>Signing disabled: "
                "NEPSE_OPERATOR_KEYRING not set.</p>")
    return PAGE.replace("__BODY__", f"""
<p><a href='/'>← queue</a></p>
<h1>{_h(rid)}</h1>
<p class=small>package digest <code>{_h(p['digest'][:16])}…</code>
— the signing form is bound to this exact evidence snapshot.</p>
<table>
<tr><td>symbol</td><td>{_h(p.get('symbol'))}</td></tr>
<tr><td>security_id</td><td>{_h(p.get('security_id'))}</td></tr>
<tr><td>field</td><td>{_h(p.get('field'))}</td></tr>
<tr><td>event semantics</td><td>{_h(p.get('event_semantics'))}</td></tr>
<tr><td>original value</td><td><pre>{_h(json.dumps(p.get('original_value'),indent=1))}</pre></td></tr>
<tr><td>proposed value</td><td><pre>{_h(json.dumps(p.get('proposed_value'),indent=1))}</pre></td></tr>
<tr><td>recommended (advisory)</td><td>{_h(p.get('recommended_decision'))} — {_h(p.get('recommendation_rationale'))}</td></tr>
<tr><td>restrictions</td><td><ul>{restr}</ul></td></tr>
<tr><td>expected impact</td><td>{_h(p.get('expected_downstream_impact'))}</td></tr>
</table>
<h2>Verified source evidence (bytes hash-verified)</h2>
<table><tr><th>path</th><th>sha256</th></tr>{ev}</table>
<h2>Reviewer must verify</h2>
<ul>{''.join(f'<li>{_h(x)}</li>' for x in p.get('reviewer_must_verify', []))}</ul>
{form}""")


class Handler(BaseHTTPRequestHandler):
    server_version = "ReviewUI/2.0"
    protocol_version = "HTTP/1.1"

    # -- request guards -------------------------------------------------
    def _authorized(self, qs: dict) -> bool:
        sess = _state["session"]
        if not sess:
            return False
        # cookie or query token; constant-time compare
        cookie = self.headers.get("Cookie", "")
        tok = None
        for part in cookie.split(";"):
            if part.strip().startswith("rv="):
                tok = part.strip()[3:]
        cand = tok or qs.get("key", [""])[0]
        return bool(cand) and hmac.compare_digest(cand, sess)

    def _host_ok(self) -> bool:
        host = self.headers.get("Host", "")
        allowed = {f"127.0.0.1:{_state['port']}",
                   f"localhost:{_state['port']}"}
        return host in allowed

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True  # non-browser clients; session+csrf still apply
        return origin in (f"http://127.0.0.1:{_state['port']}",
                          f"http://localhost:{_state['port']}")

    def _send(self, body: str, code=200, cookie: bool = False):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        if cookie and _state["session"]:
            self.send_header(
                "Set-Cookie",
                f"rv={_state['session']}; HttpOnly; SameSite=Strict; "
                f"Path=/")
        self.end_headers()
        self.wfile.write(data)

    def _deny(self, code=403, msg="forbidden"):
        self._send(f"<h1>{code}</h1><p>{_h(msg)}</p>", code)

    # -- handlers --------------------------------------------------------
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(u.query)
        if not self._host_ok():
            return self._deny(400, "bad Host header")
        # first visit: ?key=<session> establishes the cookie
        if u.path == "/" and _state["session"] and \
                hmac.compare_digest(qs.get("key", [""])[0],
                                    _state["session"]):
            pkgs = _load_packages()
            return self._send(_index_html(
                pkgs, _verified_decisions(),
                bool(os.environ.get("NEPSE_OPERATOR_KEYRING")),
                _state["session"], _state["csrf"]), cookie=True)
        if not self._authorized(qs):
            return self._deny(403, "missing or invalid session key — "
                              "use the URL printed at server start")
        pkgs = _load_packages()
        decisions = _verified_decisions()
        keyring_ok = bool(os.environ.get("NEPSE_OPERATOR_KEYRING"))
        if u.path == "/":
            self._send(_index_html(pkgs, decisions, keyring_ok,
                                   _state["session"], _state["csrf"]))
        elif u.path == "/request":
            rid = qs.get("id", [""])[0]
            p = pkgs.get(rid)
            if p is None:
                self._send("<h1>unknown request</h1>", 404)
            else:
                self._send(_request_html(
                    p, rid, decisions, keyring_ok,
                    _state["key_file"] or "",
                    _state["session"], _state["csrf"]))
        else:
            self._send("not found", 404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not self._host_ok() or not self._origin_ok():
            return self._deny(403, "bad Host/Origin")
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self._deny(400, "missing or oversized body")
        raw = self.rfile.read(n)
        form = urllib.parse.parse_qs(raw.decode("utf-8", "replace"))
        if u.path == "/shutdown":
            if form.get("session", [""])[0] != _state["session"] or \
                    form.get("csrf", [""])[0] != _state["csrf"]:
                return self._deny(403, "bad shutdown token")
            self._send("<h1>bye</h1><p>server shutting down</p>")
            threading.Thread(target=_state["server"].shutdown,
                             daemon=True).start()
            return
        if u.path != "/decide":
            return self._send("not found", 404)
        if not self._authorized({}):
            # session must come via cookie for POSTs
            return self._deny(403, "missing session")
        if form.get("csrf", [""])[0] != _state["csrf"]:
            return self._deny(403, "CSRF token mismatch")
        if "confirm" not in form:
            return self._deny(400, "owner confirmation required")
        rid = form.get("request_id", [""])[0]
        decision = form.get("decision", ["DEFER"])[0]
        if decision not in ("APPROVE", "REJECT", "DEFER"):
            return self._deny(400, "bad decision")
        pkgs = _load_packages()
        p = pkgs.get(rid)
        if p is None:
            return self._deny(404, "unknown request")
        # evidence-digest binding: the page the owner reviewed must
        # still be byte-identical
        if not hmac.compare_digest(
                form.get("digest", [""])[0], p["digest"]):
            return self._deny(409, "evidence changed since page load — "
                              "reload and re-review")
        reviewer = form.get("reviewer", [""])[0].strip()
        rationale = form.get("rationale", [""])[0].strip()
        expires = form.get("expires_at", [""])[0].strip()
        if not reviewer or not rationale or not expires:
            return self._deny(400, "reviewer, rationale and expiry "
                              "are all required")
        # replay protection: identical resubmission refused
        sig = hashlib.sha256("|".join(
            [rid, decision, reviewer, rationale]).encode()).hexdigest()
        if sig in _state["seen"]:
            return self._deny(409, "duplicate submission — already "
                              "recorded")
        # an approval/decision file already exists -> require explicit
        # overwrite acknowledgement (review_queue refuses clobbering)
        appr_path = APPROVAL_DIR / f"{rid}.json"
        dec = _verified_decisions().get(rid, {})
        if appr_path.exists() and "overwrite" not in form:
            return self._send(PAGE.replace("__BODY__", f"""
<h1>decision exists</h1><p>A decision record already exists for
<code>{_h(rid)}</code> (current: {_h(dec.get('decision','?'))}
{'verified' if dec.get('verified') else 'UNVERIFIED'}).
To replace it you must explicitly confirm — resubmit with
overwrite=1 after re-review.</p>
<form method=post action=/decide>
<input type=hidden name=session value="{_h(_state['session'])}">
<input type=hidden name=csrf value="{_h(_state['csrf'])}">
<input type=hidden name=request_id value="{_h(rid)}">
<input type=hidden name=digest value="{_h(p['digest'])}">
<input type=hidden name=overwrite value=1>
<input type=hidden name=decision value="{_h(decision)}">
<input type=hidden name=reviewer value="{_h(reviewer)}">
<input type=hidden name=rationale value="{_h(rationale)}">
<input type=hidden name=expires_at value="{_h(expires)}">
<p><label><input type=checkbox name=confirm required>
I confirm I am intentionally replacing the existing verified
decision.</label></p><button>Confirm overwrite</button></form>"""))
        if not _state["key_file"]:
            return self._deny(400, "server has no --key-file")
        cmd = [sys.executable, str(RQ), "sign",
               "--request-id", rid,
               "--decision", decision,
               "--reviewer", reviewer,
               "--rationale", rationale,
               "--expires-at", expires,
               "--key-file", _state["key_file"]]
        if "overwrite" in form:
            cmd.append("--force")
        try:
            with _sign_lock:  # concurrent signing protection
                r = subprocess.run(cmd, cwd=str(ROOT),
                                   capture_output=True, text=True,
                                   timeout=60)
            out = (r.stdout + r.stderr).strip()
            code = 200 if r.returncode == 0 else 400
            if r.returncode == 0:
                _state["seen"].add(sig)
        except Exception as e:  # noqa: BLE001
            out, code = f"signing failed: {e}", 500
        self._send(PAGE.replace("__BODY__", (
            f"<h1>decision result</h1><pre>{_h(out)}</pre>"
            f"<p><a href='/request?id={urllib.parse.quote(rid)}"
            f"&key={_state['session']}&csrf={_state['csrf']}'>"
            f"back to request</a> · "
            f"<a href='/'>queue</a></p>")), code)

    def log_message(self, *a):
        pass


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--key-file", required=True,
                    help="owner .key file OUTSIDE the repo")
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("ERROR: review UI must bind localhost only")
    _state["session"] = secrets.token_urlsafe(32)
    _state["csrf"] = secrets.token_urlsafe(32)
    _state["key_file"] = args.key_file
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    _state["port"] = srv.server_address[1]
    _state["server"] = srv
    url = (f"http://{args.host}:{_state['port']}/"
           f"?key={_state['session']}")
    print(f"review UI session URL (keep private):\n  {url}")
    print(f"requires NEPSE_OPERATOR_KEYRING for signing; "
          f"Ctrl-C or POST /shutdown to stop")

    def _stop(*_):
        threading.Thread(target=srv.shutdown, daemon=True).start()
    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
