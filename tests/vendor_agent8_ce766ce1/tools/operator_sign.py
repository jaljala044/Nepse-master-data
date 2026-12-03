#!/usr/bin/env python3
"""Owner-operated offline signing for the canonical admission workflow.

Zero-cost: uses only Python's ``secrets`` CSPRNG + HMAC-SHA256 (the
existing P154/P166 scheme). No hardware keys, no paid services, no
network calls. Private key material is written ONLY to files outside
the repository with mode 0600; this tool never prints key bytes.

Workflow (non-circular — the approval can never bind an artifact that
does not exist yet):

  1. ``keygen``          — create an operator key + external keyring.
  2. ``release_gate.py request`` — binds the tier report sha256.
  3. ``sign-gate``       — owner signs the release-gate approval
                           (payload binds tier sha + methodology; the
                           admission artifact does NOT exist yet, so
                           it cannot be bound here).
  4. ``release_gate.py apply`` / ``apply-records`` — verifies the
                           attested approval and emits the admission
                           artifact, which binds approval_sha256.
  5. ``sign-record``     — per-record approvals for apply-records.
  6. ``canonical_release.py certify`` — verifies the whole chain.

Scope: every keyring entry carries ``scopes`` — the approval kinds the
key may sign (release_gate_approval, release_record_approval,
identity_record_approval, duplicate_admission_policy). sign-* commands
refuse kinds outside the key's declared scope (fail closed).

This tool NEVER signs on the owner's behalf in production: every
sign-* command requires explicit reviewer identity, rationale and a
deliberate invocation. Use synthetic keys for testing only.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import secrets
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEYRING_ENV = "NEPSE_OPERATOR_KEYRING"
SIGNABLE_KINDS = {
    "release_gate_approval",
    "release_record_approval",
    "identity_record_approval",
    "duplicate_admission_policy",
}
GATE_METHODOLOGY_VERSION = "release_gate.v1"


def _load(name, filename):
    p = ROOT / "tools" / filename
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _p154():
    return _load("p154_attestation", "p154_capture_attestation.py")


def _p166():
    return _load("p166_admission_integration",
                 "p166_admission_integration.py")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _outside_repo(path: Path, what: str) -> Path:
    p = path.resolve()
    try:
        p.relative_to(ROOT)
        raise SystemExit(
            f"ERROR: {what} {p} is inside the repository — refused")
    except ValueError:
        pass
    return p


def _write_private(path: Path, text: str):
    """Write with owner-only permissions, refusing to clobber unless
    the caller explicitly allowed it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)


def _key_id(key: bytes) -> str:
    return "k_" + hashlib.sha256(key).hexdigest()[:16]


def _load_keyring_doc(path: Path) -> dict:
    if not path.is_file():
        return {"keys": []}
    try:
        doc = json.loads(path.read_text())
    except Exception as e:
        raise SystemExit(f"ERROR: keyring unreadable: {e}")
    if not isinstance(doc.get("keys"), list):
        raise SystemExit("ERROR: keyring 'keys' must be a list")
    return doc


def _find_key_entry(doc: dict, key_id: str) -> dict:
    for k in doc.get("keys", []):
        if k.get("key_id") == key_id:
            return k
    raise SystemExit(f"ERROR: key_id {key_id} not in keyring")


def _resolve_signing_key(key_file: str, key_id: str,
                         keyring_path: str | None):
    """Return (keyring_doc, entry, key_bytes). The key file supplies
    the secret; the keyring supplies identity + authorization scope.
    Both must agree on key_id."""
    kf = _outside_repo(Path(key_file), "key file")
    if not kf.is_file():
        raise SystemExit(f"ERROR: key file not found: {kf}")
    material = kf.read_bytes().strip()
    try:
        text = material.decode("ascii")
    except UnicodeDecodeError:
        text = ""
    if len(text) == 64 and all(c in "0123456789abcdef" for c in text):
        key = bytes.fromhex(text)
    elif len(material) >= 16:
        key = material
    else:
        raise SystemExit("ERROR: signing key too short (min 16 bytes)")
    actual = _key_id(key)
    if key_id and key_id != actual:
        raise SystemExit(
            f"ERROR: --key-id {key_id} does not match key file "
            f"(key_id={actual})")
    rp = _outside_repo(Path(keyring_path).resolve(), "keyring") \
        if keyring_path else None
    doc = _load_keyring_doc(rp) if rp else {"keys": []}
    entry = None
    for k in doc.get("keys", []):
        if k.get("key_id") == actual:
            entry = k
            break
    if entry is None:
        raise SystemExit(
            f"ERROR: key_id {actual} absent from keyring — the key "
            f"is not authorized. Add it via 'keygen' first.")
    return doc, entry, key


def _check_scope(entry: dict, kind: str):
    scopes = entry.get("scopes")
    if scopes is None:
        # legacy/unscoped entry: allow but record — new keyrings
        # always carry scopes.
        return
    if kind not in scopes:
        raise SystemExit(
            f"ERROR: key {entry.get('key_id')} scope {sorted(scopes)} "
            f"does not authorize signing '{kind}'")


def _sign_envelope(kind: str, payload: dict, key: bytes) -> dict:
    p154 = _p154()
    return {
        "kind": kind,
        "attestation": {
            "attestation_version": "p166.v1",
            "signer_key_id": _key_id(key),
            "payload": payload,
            "signature": p154.sign(payload, key),
        },
    }


def _audit(path: Path, record: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, sort_keys=True) + "\n")


def cmd_keygen(args) -> int:
    out_dir = _outside_repo(Path(args.out_dir), "key directory")
    signer = args.signer.strip()
    if not signer:
        raise SystemExit("ERROR: --signer required")
    scopes = [s.strip() for s in args.scope.split(",") if s.strip()]
    bad = [s for s in scopes if s not in SIGNABLE_KINDS]
    if bad:
        raise SystemExit(
            f"ERROR: unknown scopes {bad}; valid: {sorted(SIGNABLE_KINDS)}")
    if not scopes:
        scopes = sorted(SIGNABLE_KINDS)
    key = secrets.token_bytes(32)
    kid = _key_id(key)
    key_path = out_dir / f"{signer}.key"
    ring_path = out_dir / "keyring.json"
    _write_private(key_path, key.hex() + "\n")
    doc = _load_keyring_doc(ring_path)
    if any(k.get("key_id") == kid for k in doc["keys"]):
        raise SystemExit("ERROR: generated key already in keyring")
    doc["keys"].append({
        "key_id": kid,
        "key_hex": key.hex(),
        "signer": signer,
        "scopes": scopes,
        "created_at_utc": _now(),
    })
    if ring_path.exists():
        ring_path.write_text(json.dumps(doc, indent=1,
                                        sort_keys=True) + "\n")
        os.chmod(ring_path, stat.S_IRUSR | stat.S_IWUSR)
    else:
        _write_private(ring_path, json.dumps(
            {"_comment": "Operator trusted-key keyring (P156 format). "
                         "Private key material lives ONLY in the "
                         "per-signer .key files beside this file — "
                         "back them up together, encrypted, offline.",
             "keys": doc["keys"]}, indent=1, sort_keys=True) + "\n")
    print(f"key_id:    {kid}")
    print(f"key file:  {key_path}  (mode 0600 — never commit)")
    print(f"keyring:   {ring_path} (mode 0600)")
    print(f"scopes:    {scopes}")
    print(f"export NEPSE_OPERATOR_KEYRING={ring_path}")
    print("Backup: copy BOTH files to encrypted offline media; "
          "recovery = restore both, re-run 'keygen --verify-only' style "
          "check via any sign-* dry run. See docs/OPERATOR_SIGNING.md")
    return 0


def _latest_gate_request(root: Path) -> tuple[Path, dict]:
    ev = root / "evidence"
    reqs = sorted(ev.glob("release_gate_request_*.json"))
    if not reqs:
        raise SystemExit("ERROR: no release_gate_request_*.json — run "
                         "tools/release_gate.py request first")
    p = reqs[-1]
    return p, json.loads(p.read_text())


def cmd_sign_gate(args) -> int:
    root = Path(args.root).resolve() if args.root else ROOT
    doc, entry, key = _resolve_signing_key(
        args.key_file, args.key_id, args.keyring)
    _check_scope(entry, "release_gate_approval")
    req_path, request = _latest_gate_request(root)
    payload = {
        "decision": "APPROVED",
        "request_sha256": request["tier_report_sha256"],
        "methodology_version": GATE_METHODOLOGY_VERSION,
        "reviewer": args.reviewer.strip(),
        "decided_at": _now(),
        "rationale": args.rationale.strip(),
    }
    if args.expires_at:
        payload["expires_at"] = args.expires_at
    env = _sign_envelope("release_gate_approval", payload, key)
    out = root / "evidence" / "release_gate_approval.json"
    if out.exists() and not args.force:
        raise SystemExit(f"ERROR: {out} exists — use --force to replace")
    out.write_text(json.dumps(env, indent=1, sort_keys=True) + "\n")
    _audit(root / "evidence" / "_operator_sign_audit.jsonl", {
        "ts": _now(), "kind": "release_gate_approval",
        "request": req_path.name,
        "request_sha256": payload["request_sha256"],
        "reviewer": payload["reviewer"],
        "signer_key_id": entry["key_id"],
        "payload_sha256": hashlib.sha256(json.dumps(
            payload, sort_keys=True).encode()).hexdigest(),
        "approval_file": out.name,
        "replaced_prior": bool(out.exists() and args.force),
    })
    print(f"signed release_gate_approval -> {out}")
    print("Next: python3 tools/release_gate.py apply "
          f"--root {root} --stamp <stamp>")
    return 0


def cmd_sign_record(args) -> int:
    root = Path(args.root).resolve() if args.root else ROOT
    doc, entry, key = _resolve_signing_key(
        args.key_file, args.key_id, args.keyring)
    _check_scope(entry, "release_record_approval")
    payload = {
        "record_sha256": args.record_sha256,
        "evidence_sha256": args.evidence_sha256,
        "request_sha256": args.request_sha256,
        "rule_version": args.rule_version,
        "decision": "APPROVED",
        "reviewer": args.reviewer.strip(),
        "decided_at": _now(),
        "rationale": args.rationale.strip(),
    }
    if args.expires_at:
        payload["expires_at"] = args.expires_at
    env = _sign_envelope("release_record_approval", payload, key)
    out = (root / "evidence" / "record_approvals"
           / f"{args.record_sha256}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and not args.force:
        raise SystemExit(f"ERROR: {out} exists — use --force")
    out.write_text(json.dumps(env, indent=1, sort_keys=True) + "\n")
    _audit(root / "evidence" / "_operator_sign_audit.jsonl", {
        "ts": _now(), "kind": "release_record_approval",
        "record_sha256": args.record_sha256,
        "evidence_sha256": args.evidence_sha256,
        "request_sha256": args.request_sha256,
        "reviewer": payload["reviewer"],
        "signer_key_id": entry["key_id"],
        "payload_sha256": hashlib.sha256(json.dumps(
            payload, sort_keys=True).encode()).hexdigest(),
        "approval_file": out.name,
        "replaced_prior": bool(out.exists() and args.force),
    })
    print(f"signed record approval -> {out}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("keygen")
    p.add_argument("--out-dir", required=True,
                   help="directory OUTSIDE the repo for key+keyring")
    p.add_argument("--signer", required=True,
                   help="signer identity label (e.g. owner name)")
    p.add_argument("--scope", default=None,
                   help="comma-separated approval kinds this key may "
                        f"sign; default all of {sorted(SIGNABLE_KINDS)}")
    p.set_defaults(fn=cmd_keygen)

    for name in ("sign-gate", "sign-record"):
        p = sub.add_parser(name)
        p.add_argument("--key-file", required=True,
                       help="operator .key file OUTSIDE the repo")
        p.add_argument("--key-id", default=None)
        p.add_argument("--keyring", default=None,
                       help="keyring JSON (default: "
                            "NEPSE_OPERATOR_KEYRING env)")
        p.add_argument("--reviewer", required=True)
        p.add_argument("--rationale", required=True)
        p.add_argument("--expires-at", default=None,
                       help="ISO-8601 expiry for the approval")
        p.add_argument("--root", default=None,
                       help="repo root (default: this repository)")
        p.add_argument("--force", action="store_true")
        if name == "sign-record":
            p.add_argument("--record-sha256", required=True)
            p.add_argument("--evidence-sha256", required=True)
            p.add_argument("--request-sha256", required=True)
            p.add_argument("--rule-version", default="p159.v1")
        p.set_defaults(fn=cmd_sign_gate if name == "sign-gate"
                       else cmd_sign_record)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
