#!/usr/bin/env python3
"""Local human-review interface for the 149-request admission queue.

Zero-cost, stdlib-only, binds 127.0.0.1. The owner reviews each
package's evidence and records an explicit APPROVE / REJECT / DEFER
decision; decisions are signed through ``tools/review_queue.py sign``
using the owner's external key file — this server never sees or stores
key material and never signs on its own.

Usage:

    export NEPSE_OPERATOR_KEYRING=~/nepse-operator-keys/keyring.json
    python3 tools/human_review_server.py \
        --key-file ~/nepse-operator-keys/<signer>.key [--port 8777]

Then open http://127.0.0.1:8777/ in a browser. Every package defaults
to DEFER — nothing is approved by browsing or by omission.
"""
from __future__ import annotations

import argparse
import html
import json
import subprocess
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "evidence"
RQ = ROOT / "tools" / "review_queue.py"


def _load_packages() -> list[dict]:
    pkgs = []
    for f in sorted(EVIDENCE.glob("review_packages*_latest.json")):
        doc = json.loads(f.read_text())
        for p in doc.get("review_packages", []):
            pkgs.append({**p, "_batch": f.name})
    return pkgs


def _existing_decisions() -> dict:
    """request_id -> decision for already-signed identity approvals."""
    out = {}
    adir = EVIDENCE / "identity_record_approvals"
    if adir.is_dir():
        for f in adir.glob("*.json"):
            try:
                doc = json.loads(f.read_text())
                payload = doc.get("attestation", {}).get("payload", doc)
                rid = payload.get("request_id")
                if rid:
                    out[rid] = payload.get("decision")
            except Exception:
                continue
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


def _index_html(pkgs, decisions, keyring_ok):
    rows = []
    for i, p in enumerate(pkgs):
        rid = p.get("request_id", "?")
        dec = decisions.get(rid, "—")
        rows.append(
            f"<tr><td>{i+1}</td>"
            f"<td><a href='/request?id={urllib.parse.quote(rid)}'>"
            f"{_h(rid)}</a></td>"
            f"<td>{_h(p.get('symbol'))}</td>"
            f"<td>{_h(p.get('security_id'))}</td>"
            f"<td>{_h(p.get('field'))}</td>"
            f"<td>{_h(str(p.get('original_value'))[:40])}</td>"
            f"<td>{_h(str(p.get('proposed_value'))[:40])}</td>"
            f"<td>{_h(dec)}</td></tr>")
    banner = ("" if keyring_ok else
              "<p class='warn'>NEPSE_OPERATOR_KEYRING is not set — "
              "you can browse packages but cannot sign decisions. "
              "Start the server with the env var exported.</p>")
    return PAGE.replace("__BODY__",f"""
<h1>NEPSE canonical admission — human review queue</h1>
<p class='small'>{len(pkgs)} review-ready packages across all batches.
Default recommendation is DEFER. APPROVE requires your signature via
your external key file; this page never handles key material.
Decisions already recorded: {len(decisions)}.</p>
{banner}
<p class='small'>Duplicate-policy request:
<code>__duplicate_policy__</code> — sign via
<code>review_queue.py sign --request-id __duplicate_policy__
--decision APPROVE</code> after review.</p>
<table><tr><th>#</th><th>request</th><th>symbol</th>
<th>security_id</th><th>field</th><th>original</th><th>proposed</th>
<th>decision</th></tr>{''.join(rows)}</table>""")


def _request_html(p, decisions, keyring_ok, key_file):
    rid = p.get("request_id")
    dec = decisions.get(rid)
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
<input type=hidden name=request_id value="{_h(rid)}">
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
<p><button type=submit>Sign decision</button></p>
<p class=small>Signs with key file <code>{_h(key_file)}</code> via
review_queue.py. Existing decision for this request:
<b>{_h(dec or 'none')}</b> — resubmitting requires --force semantics;
a second approval overwrites only with explicit confirmation.</p>
</form>"""
    else:
        form = ("<p class=warn>Signing disabled: NEPSE_OPERATOR_KEYRING "
                "not set.</p>")
    return PAGE.replace("__BODY__",f"""
<p><a href=/>← queue</a></p>
<h1>{_h(rid)}</h1>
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
    key_file = None

    def _send(self, body: str, code=200):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        pkgs = _load_packages()
        decisions = _existing_decisions()
        keyring_ok = bool(__import__("os").environ.get(
            "NEPSE_OPERATOR_KEYRING"))
        if u.path == "/":
            self._send(_index_html(pkgs, decisions, keyring_ok))
        elif u.path == "/request":
            q = urllib.parse.parse_qs(u.query)
            rid = q.get("id", [""])[0]
            p = next((x for x in pkgs if x.get("request_id") == rid),
                     None)
            if p is None:
                self._send("<h1>unknown request</h1>", 404)
            else:
                self._send(_request_html(p, decisions, keyring_ok,
                                         self.key_file or ""))
        else:
            self._send("not found", 404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if u.path != "/decide":
            self._send("not found", 404)
            return
        n = int(self.headers.get("Content-Length", 0))
        form = urllib.parse.parse_qs(self.rfile.read(n).decode())
        rid = form.get("request_id", [""])[0]
        if not self.key_file:
            self._send(PAGE.replace("__BODY__","<h1>error</h1><p>server "
                        "started without --key-file</p>"), 400)
            return
        cmd = [sys.executable, str(RQ), "sign",
               "--request-id", rid,
               "--decision", form.get("decision", ["DEFER"])[0],
               "--reviewer", form.get("reviewer", [""])[0],
               "--rationale", form.get("rationale", [""])[0],
               "--expires-at", form.get("expires_at", [""])[0],
               "--key-file", self.key_file]
        try:
            r = subprocess.run(cmd, cwd=str(ROOT), capture_output=True,
                               text=True, timeout=60)
            out = (r.stdout + r.stderr).strip()
            code = 200 if r.returncode == 0 else 400
        except Exception as e:  # noqa: BLE001
            out, code = f"signing failed: {e}", 500
        self._send(PAGE.replace("__BODY__",(
            f"<h1>decision result</h1><pre>{_h(out)}</pre>"
            f"<p><a href='/request?id={urllib.parse.quote(rid)}'>"
            f"back to request</a> · <a href=/>queue</a></p>")), code)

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
    Handler.key_file = args.key_file
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"review UI: http://{args.host}:{args.port}/  "
          f"(Ctrl-C to stop; requires NEPSE_OPERATOR_KEYRING for "
          f"signing)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
