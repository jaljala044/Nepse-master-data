#!/usr/bin/env python3
"""P154 — fetch-time evidence authenticity attestation.

Closes the residual gap documented in P152: a hand-forged P150 fragment
with self-consistent hashes and approved official URLs could previously
pass assemble()+intake as ``official``. This tool binds a fetch fragment
to an HMAC-SHA256 attestation keyed by an operator-held secret that is
NEVER committed to the repository.

Attestation file: ``<fragment-stem>.attest.json`` beside the fragment::

    {
      "attestation_version": "p154.v1",
      "payload": { ...canonical capture fields + fragment_sha256... },
      "signature": "hmac-sha256:<64 hex>"
    }

Security properties:
  - signature = HMAC-SHA256(key, canonical-json(payload)); key loaded
    from ``--key-file`` (must resolve OUTSIDE the repo) or env
    ``NEPSE_CAPTURE_KEY`` (64 hex chars). Key material is never written
    to the repo, evidence, manifests or logs.
  - ``verify`` rebuilds the payload from the CURRENT fragment bytes and
    compares every field — editing the fragment, its hashes, URLs,
    timestamps, redirect chain or metadata invalidates the attestation
    even if the attacker recomputes the fragment's own sha256.
  - Editing the attest file invalidates the signature.
  - Editing BOTH consistently still requires the key — that is the
    trusted signing boundary. See docs/P154_FETCH_TIME_EVIDENCE_AUTHENTICITY.md.

Usage:
  python3 tools/p154_capture_attestation.py attest  --fragment F --key-file K
  python3 tools/p154_capture_attestation.py attest  --fragment F   # env key
  python3 tools/p154_capture_attestation.py verify  --fragment F --attest A --key-file K
  python3 tools/p154_capture_attestation.py verify  --fragment F   # finds sibling attest
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ATTEST_VERSION = "p154.v1"
TOOL_NAME = "p150_public_source_capture"
TOOL_VERSION = "p150.v1+p151.redirect-hardening"
ENV_KEY = "NEPSE_CAPTURE_KEY"
HEX64 = re.compile(r"^[0-9a-f]{64}$")

# Fields bound into the signature. fragment_sha256 covers the whole
# fragment file so ANY byte-level edit is detected.
PAYLOAD_FIELDS = [
    "attestation_version", "capture_id", "tool", "tool_version",
    "source_authority", "request_url", "redirects", "hops", "final_url",
    "http_status", "retrieved_at", "sha256", "byte_size", "content_type",
    "document_kind", "symbol", "security_id", "isin", "effective_date",
    "capture_environment", "fragment_sha256",
]


class AttestationError(Exception):
    pass


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_key(key_file: str | None = None) -> bytes:
    """Load the attestation key. Never returns key material to callers
    beyond this process; refuses key files inside the repository."""
    if key_file:
        kf = Path(key_file).resolve()
        try:
            kf.relative_to(ROOT)
            raise AttestationError(
                f"key file {kf} is inside the repository — refused")
        except ValueError:
            pass
        if not kf.is_file():
            raise AttestationError(f"key file not found: {kf}")
        material = kf.read_bytes().strip()
    else:
        material = os.environ.get(ENV_KEY, "").strip().encode()
        if not material:
            raise AttestationError(
                f"no attestation key: set {ENV_KEY} or pass --key-file")
    # Accept raw bytes or 64-hex encoding.
    try:
        text = material.decode("ascii")
    except UnicodeDecodeError:
        text = ""
    if HEX64.match(text):
        return bytes.fromhex(text)
    if len(material) < 16:
        raise AttestationError("attestation key too short (min 16 bytes)")
    return material


def attest_path(fragment: Path) -> Path:
    """X.fetch.json -> X.attest.json"""
    name = fragment.name
    if name.endswith(".fetch.json"):
        return fragment.with_name(name[: -len(".fetch.json")] + ".attest.json")
    return fragment.with_suffix(fragment.suffix + ".attest.json")


def build_payload(fragment: Path, rec: dict) -> dict:
    frag_sha = _sha256_file(fragment)
    payload = {
        "attestation_version": ATTEST_VERSION,
        "capture_id": rec.get("capture_id"),
        "tool": TOOL_NAME,
        "tool_version": TOOL_VERSION,
        "source_authority": rec.get("source_authority"),
        "request_url": rec.get("request_url"),
        "redirects": rec.get("redirects"),
        "hops": rec.get("hops"),
        "final_url": rec.get("final_url"),
        "http_status": rec.get("http_status"),
        "retrieved_at": rec.get("retrieved_at"),
        "sha256": rec.get("sha256"),
        "byte_size": rec.get("byte_size"),
        "content_type": rec.get("content_type"),
        "document_kind": rec.get("document_kind"),
        "symbol": rec.get("symbol"),
        "security_id": rec.get("security_id"),
        "isin": rec.get("isin"),
        "effective_date": rec.get("effective_date"),
        "capture_environment": rec.get("capture_environment"),
        "fragment_sha256": frag_sha,
    }
    return {k: payload.get(k) for k in PAYLOAD_FIELDS}


def key_id(key: bytes) -> str:
    """Public signer identifier — SHA-256 of key material, truncated.
    Identifies the key for audit/rotation without revealing it."""
    return "k_" + hashlib.sha256(key).hexdigest()[:16]


def sign(payload: dict, key: bytes) -> str:
    return "hmac-sha256:" + hmac.new(
        key, _canonical(payload), hashlib.sha256).hexdigest()


def cmd_attest(args) -> int:
    frag = Path(args.fragment)
    if not frag.is_file():
        print(f"ERROR: fragment not found: {frag}")
        return 1
    try:
        rec = json.loads(frag.read_text())
    except Exception as e:
        print(f"ERROR: fragment unreadable: {e}")
        return 1
    try:
        key = load_key(args.key_file)
    except AttestationError as e:
        print(f"ERROR: {e}")
        return 1
    out = Path(args.out) if args.out else attest_path(frag)
    if out.exists():
        print(f"ERROR: refusing to overwrite {out}")
        return 1
    payload = build_payload(frag, rec)
    doc = {
        "attestation_version": ATTEST_VERSION,
        "signer_key_id": key_id(key),
        "payload": payload,
        "signature": sign(payload, key),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(f"attested {frag.name} -> {out} "
          f"(capture_id={rec.get('capture_id')})")
    return 0


def verify_attestation(fragment: Path, attest: Path, key: bytes) -> list[str]:
    """Return list of problems; empty means VERIFIED."""
    problems = []
    try:
        doc = json.loads(attest.read_text())
    except Exception as e:
        return [f"attestation unreadable: {e}"]
    if doc.get("attestation_version") != ATTEST_VERSION:
        problems.append(f"attestation_version != {ATTEST_VERSION}")
    payload = doc.get("payload")
    sig = doc.get("signature")
    if not isinstance(payload, dict) or not isinstance(sig, str):
        problems.append("attestation missing payload/signature")
        return problems
    expected = sign(payload, key)
    if not hmac.compare_digest(sig, expected):
        problems.append("signature mismatch (payload or key wrong)")
    # Rebuild payload from current fragment; any fragment edit —
    # including recomputed self-hashes — changes fragment_sha256 or a
    # bound field and is detected here.
    try:
        rec = json.loads(fragment.read_text())
    except Exception as e:
        problems.append(f"fragment unreadable: {e}")
        return problems
    rebuilt = build_payload(fragment, rec)
    for k in PAYLOAD_FIELDS:
        if payload.get(k) != rebuilt.get(k):
            problems.append(f"payload field tampered or stale: {k}")
    return problems


def cmd_verify(args) -> int:
    frag = Path(args.fragment)
    attest = Path(args.attest) if args.attest else attest_path(frag)
    if not frag.is_file():
        print(f"ERROR: fragment not found: {frag}")
        return 1
    if not attest.is_file():
        print(f"ERROR: no attestation found: {attest}")
        return 1
    try:
        key = load_key(args.key_file)
    except AttestationError as e:
        print(f"ERROR: {e}")
        return 1
    problems = verify_attestation(frag, attest, key)
    if problems:
        for p in problems:
            print(f"INVALID: {p}")
        return 1
    print(f"VERIFIED {frag.name} attestation "
          f"(capture_id={json.loads(frag.read_text()).get('capture_id')})")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("attest", "verify"):
        sp = sub.add_parser(name)
        sp.add_argument("--fragment", required=True)
        sp.add_argument("--key-file", default=None,
                        help=f"key file outside repo, or env {ENV_KEY}")
        if name == "attest":
            sp.add_argument("--out", default=None)
        else:
            sp.add_argument("--attest", default=None)
        sp.set_defaults(fn=cmd_attest if name == "attest" else cmd_verify)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
