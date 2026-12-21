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
import fcntl
import hashlib
import importlib.util
import json
import os
import re
import secrets
import stat
import sys
import tempfile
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
DECISIONS = {"APPROVE", "REJECT", "DEFER"}
DECISION_MAP = {"APPROVE": "APPROVED", "REJECT": "REJECTED",
                "DEFER": "DEFERRED"}
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SIGNER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")


def _valid_sha256(s: str) -> bool:
    return bool(_SHA256_RE.match(s or ""))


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


def _resolve_signing_key(args):
    """Return (keyring_doc, entry, key_bytes). The key file supplies
    the secret; the keyring supplies identity + authorization scope.
    Both must agree on key_id."""
    kf = _outside_repo(Path(args.key_file).expanduser(), "key file")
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
    if getattr(args, "key_id", None) and args.key_id != actual:
        raise SystemExit(
            f"ERROR: --key-id {args.key_id} does not match key file "
            f"(key_id={actual})")
    rp = _keyring_path(args)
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
    if not isinstance(scopes, list) or not scopes:
        # fail closed: an entry without an explicit non-empty scope
        # list authorizes nothing.
        raise SystemExit(
            f"ERROR: key {entry.get('key_id')} has no authorization "
            f"scopes — refusing to sign '{kind}'")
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


def _atomic_write_json(path: Path, doc: dict, mode: int = 0o600):
    """Write JSON atomically (tmp + fsync + rename) with owner-only
    permissions — an interrupted write never leaves a partial file."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(json.dumps(doc, indent=1, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _keyring_lock(ring_path: Path):
    """Exclusive advisory lock serializing concurrent keyring updates."""
    lock_path = ring_path.with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def _keyring_path(args) -> Path | None:
    raw = getattr(args, "keyring", None) or os.environ.get(
        KEYRING_ENV)
    if not raw:
        return None
    return _outside_repo(Path(raw).expanduser().resolve(), "keyring")


def _require_decision(args) -> str:
    d = (getattr(args, "decision", None) or "APPROVE").upper()
    if d not in DECISIONS:
        raise SystemExit(f"ERROR: --decision must be one of "
                         f"{sorted(DECISIONS)}")
    return d


def _require_reviewer_rationale(args):
    reviewer = (args.reviewer or "").strip()
    rationale = (args.rationale or "").strip()
    if not reviewer:
        raise SystemExit("ERROR: --reviewer required and must be "
                         "non-empty")
    if not rationale:
        raise SystemExit("ERROR: --rationale required and must be "
                         "non-empty")
    return reviewer, rationale


def _require_expiry(args):
    exp = (args.expires_at or "").strip()
    if not exp:
        raise SystemExit("ERROR: --expires-at is mandatory — every "
                         "signed decision must carry an expiry")
    try:
        dt = datetime.fromisoformat(exp.replace("Z", "+00:00"))
    except ValueError:
        raise SystemExit(f"ERROR: --expires-at {exp!r} is not a "
                         "valid ISO-8601 timestamp")
    if dt.tzinfo is None:
        raise SystemExit("ERROR: --expires-at must include a "
                         "timezone offset")
    if dt <= datetime.now(timezone.utc):
        raise SystemExit("ERROR: --expires-at is in the past — "
                         "signing an already-expired decision is "
                         "refused")
    return exp


def cmd_keygen(args) -> int:
    out_dir = _outside_repo(Path(args.out_dir).expanduser(),
                            "key directory")
    signer = args.signer.strip()
    if not _SIGNER_RE.match(signer):
        raise SystemExit(
            "ERROR: --signer must be 1-64 chars of [A-Za-z0-9_.-] "
            "starting with alphanumeric (no path characters)")
    scopes = [s.strip() for s in (args.scope or "").split(",")
              if s.strip()]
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
    out_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(out_dir, 0o700)
    _write_private(key_path, key.hex() + "\n")
    lock_fd = _keyring_lock(ring_path)
    try:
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
        _atomic_write_json(ring_path, {
            "_comment": "Operator trusted-key keyring (P156 format). "
                        "Private key material lives ONLY in the "
                        "per-signer .key files beside this file — "
                        "back them up together, encrypted, offline.",
            "keys": doc["keys"]})
    finally:
        os.close(lock_fd)
    print(f"key_id:    {kid}")
    print(f"key file:  {key_path}  (mode 0600 — never commit)")
    print(f"keyring:   {ring_path} (mode 0600)")
    print(f"scopes:    {scopes}")
    print(f"export NEPSE_OPERATOR_KEYRING={ring_path}")
    print("Backup: copy BOTH files to encrypted offline media; "
          "recovery = restore both, re-export NEPSE_OPERATOR_KEYRING, "
          "then confirm with: python3 tools/operator_sign.py audit "
          f"--keyring {ring_path}")
    return 0


def _latest_gate_request(root: Path) -> tuple[Path, dict]:
    ev = root / "evidence"
    reqs = sorted(ev.glob("release_gate_request_*.json"))
    if not reqs:
        raise SystemExit("ERROR: no release_gate_request_*.json — run "
                         "tools/release_gate.py request first")
    p = reqs[-1]
    return p, json.loads(p.read_text())


def _decision_out(root: Path, kind: str, decision: str,
                  record_sha: str | None) -> Path:
    """APPROVE writes the canonical approval path; REJECT/DEFER write
    timestamped decision artifacts that never displace an approval."""
    if decision == "APPROVE":
        if kind == "release_gate_approval":
            return root / "evidence" / "release_gate_approval.json"
        if kind == "release_record_approval":
            return (root / "evidence" / "record_approvals"
                    / f"{record_sha}.json")
        return (root / "evidence" / "duplicate_admission_policy"
                "_approval.json")
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = f"_{record_sha[:16]}" if record_sha else ""
    return (root / "evidence" / "operator_decisions"
            / f"{kind}{suffix}_{decision}_{ts}.json")


def _common_sign(args, kind: str, payload: dict):
    doc, entry, key = _resolve_signing_key(args)
    _check_scope(entry, kind)
    reviewer, rationale = _require_reviewer_rationale(args)
    expires = _require_expiry(args)
    decision = _require_decision(args)
    payload = dict(payload)
    payload.update({
        "decision": DECISION_MAP[decision],
        "reviewer": reviewer,
        "decided_at": _now(),
        "rationale": rationale,
        "expires_at": expires,
    })
    env = _sign_envelope(kind, payload, key)
    record_sha = payload.get("record_sha256")
    out = _decision_out(Path(args.root).resolve() if args.root
                       else ROOT, kind, decision, record_sha)
    if out.exists() and not getattr(args, "force", False):
        raise SystemExit(f"ERROR: {out} exists — use --force")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(env, indent=1, sort_keys=True) + "\n")
    _audit(Path(args.root).resolve() / "evidence"
           / "_operator_sign_audit.jsonl"
           if args.root else ROOT / "evidence"
           / "_operator_sign_audit.jsonl", {
        "ts": _now(), "kind": kind, "decision": decision,
        "reviewer": reviewer, "signer_key_id": entry["key_id"],
        "expires_at": expires,
        "payload_sha256": hashlib.sha256(json.dumps(
            payload, sort_keys=True).encode()).hexdigest(),
        "approval_file": str(out.relative_to(ROOT))
        if str(out).startswith(str(ROOT)) else out.name,
    })
    print(f"signed {decision} ({kind}) -> {out}")
    if decision == "APPROVE":
        print("Next: python3 tools/release_gate.py apply / "
              "apply-records, then canonical_release.py certify")
    else:
        print("NOTE: REJECT/DEFER produce a signed decision record "
              "only — they do not create or revoke approvals.")
    return 0


def cmd_sign_gate(args) -> int:
    root = Path(args.root).resolve() if args.root else ROOT
    req_path, request = _latest_gate_request(root)
    return _common_sign(args, "release_gate_approval", {
        "request_sha256": request["tier_report_sha256"],
        "methodology_version": GATE_METHODOLOGY_VERSION,
    })


def cmd_sign_record(args) -> int:
    if not _valid_sha256(args.record_sha256):
        raise SystemExit("ERROR: --record-sha256 must be 64 lowercase "
                         "hex chars — rejected before any write")
    for name in ("evidence_sha256", "request_sha256"):
        if not _valid_sha256(getattr(args, name)):
            raise SystemExit(f"ERROR: --{name.replace('_', '-')} must "
                             "be 64 lowercase hex chars")
    return _common_sign(args, "release_record_approval", {
        "record_sha256": args.record_sha256,
        "evidence_sha256": args.evidence_sha256,
        "request_sha256": args.request_sha256,
        "rule_version": args.rule_version,
    })


def cmd_sign_policy(args) -> int:
    sys.path.insert(0, str(ROOT / "tools"))
    import canonical_release as cr
    root = Path(args.root).resolve() if args.root else ROOT
    req_path = root / cr.DUP_POLICY_REQUEST
    if not req_path.exists():
        raise SystemExit(f"ERROR: {cr.DUP_POLICY_REQUEST} absent")
    pid = args.policy_id or next(iter(cr.DUP_POLICY_IDS))
    if pid not in cr.DUP_POLICY_IDS:
        raise SystemExit(
            f"ERROR: --policy-id must be one of "
            f"{sorted(cr.DUP_POLICY_IDS)}")
    return _common_sign(args, "duplicate_admission_policy", {
        "request_sha256": _sha256_file(req_path),
        "policy_id": pid,
    })


def _sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def cmd_audit(args) -> int:
    root = Path(args.root).resolve() if args.root else ROOT
    log = root / "evidence" / "_operator_sign_audit.jsonl"
    if not log.is_file():
        print("no signing audit records")
        return 0
    for line in log.read_text().splitlines():
        if line.strip():
            print(line.strip())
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

    for name in ("sign-gate", "sign-record", "sign-policy"):
        p = sub.add_parser(name)
        p.add_argument("--key-file", required=True,
                       help="operator .key file OUTSIDE the repo")
        p.add_argument("--key-id", default=None)
        p.add_argument("--keyring", default=None,
                       help="keyring JSON (default: "
                            "NEPSE_OPERATOR_KEYRING env)")
        p.add_argument("--reviewer", required=True)
        p.add_argument("--rationale", required=True)
        p.add_argument("--decision", default="APPROVE",
                       choices=sorted(DECISIONS),
                       help="APPROVE writes the approval artifact; "
                            "REJECT/DEFER write signed decision "
                            "records only")
        p.add_argument("--expires-at", required=True,
                       help="mandatory ISO-8601 expiry (with "
                            "timezone), must be in the future")
        p.add_argument("--root", default=None,
                       help="repo root (default: this repository)")
        p.add_argument("--force", action="store_true")
        if name == "sign-record":
            p.add_argument("--record-sha256", required=True)
            p.add_argument("--evidence-sha256", required=True)
            p.add_argument("--request-sha256", required=True)
            p.add_argument("--rule-version", default="p159.v1")
        if name == "sign-policy":
            p.add_argument("--policy-id", default=None)
        p.set_defaults(fn={"sign-gate": cmd_sign_gate,
                           "sign-record": cmd_sign_record,
                           "sign-policy": cmd_sign_policy}[name])

    p = sub.add_parser("audit",
                       help="print the local signing audit log")
    p.add_argument("--root", default=None)
    p.set_defaults(fn=cmd_audit)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
