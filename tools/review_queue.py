#!/usr/bin/env python3
"""T02/A46 — individual human-review utility for the release review
queue.

Every actionable request is reviewed INDIVIDUALLY. This tool:

  - lists queue sections and per-request detail (request id, symbol,
    security id, trading date, original vs proposed value, source
    evidence + hashes, supporting/dissenting observations, remaining
    restrictions, risk notes);
  - signs a single decision (APPROVE / REJECT / DEFER) into the
    P166/P154 HMAC envelope format verified by
    ``verify_identity_approval`` (identity requests) or
    ``verify_duplicate_policy`` (the duplicate-counting policy);
  - verifies already-signed decisions against the external operator
    keyring (``NEPSE_OPERATOR_KEYRING`` — the P156 loader refuses
    in-repo keyrings);
  - enforces revocation through the existing verifiers.

It NEVER generates approvals on the operator's behalf: signing
requires an explicit per-request command with reviewer identity,
rationale and a key from the operator keyring. There is no blanket
or batch-approval command.

Usage:
  python3 tools/review_queue.py list
  python3 tools/review_queue.py show <request_id>
  python3 tools/review_queue.py sign --request-id <id> \
      --decision APPROVE|REJECT|DEFER --reviewer <name> \
      --key-id <k_...> --key-file <outside-repo-key> \
      --rationale "<why>" [--policy-id <id>] [--expires-at <iso>]
  python3 tools/review_queue.py verify
  python3 tools/review_queue.py keyring-init --out <outside-repo.json>
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE = "evidence/release_review_queue_2026-12-02o.json"
IDENTITY_REQUEST_FILES = [
    "evidence/p165_admission_requests.json",
    "evidence/p169_admission_requests_v2_2026-12-02.json",
]
KEYRING_ENV = "NEPSE_OPERATOR_KEYRING"
DECISIONS = {"APPROVE", "REJECT", "DEFER"}


def _load(name, filename):
    p = ROOT / "tools" / filename
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _p166():
    return _load("p166_admission_integration",
                 "p166_admission_integration.py")


def _p154():
    return _load("p154_attestation", "p154_capture_attestation.py")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_queue() -> dict:
    return json.loads((ROOT / QUEUE).read_text())


def iter_identity_requests():
    """Yield (request, source_file) for every identity request."""
    for rel in IDENTITY_REQUEST_FILES:
        p = ROOT / rel
        if not p.exists():
            continue
        doc = json.loads(p.read_text())
        for r in doc.get("requests", []):
            yield r, rel


def find_request(request_id: str):
    for r, rel in iter_identity_requests():
        if r.get("request_id") == request_id:
            return r, rel
    return None, None


def cmd_list(_args) -> int:
    q = load_queue()
    print(f"queue: {QUEUE}")
    print(f"generation: {q.get('generation_id')}  "
          f"admitted_records: {q.get('admitted_records')}")
    for name, sec in q.get("sections", {}).items():
        n = sec.get("count") or sec.get("input_requests") or \
            len(sec.get("requests") or []) or \
            sec.get("pairs") or sec.get("official_observations") or "?"
        print(f"  {name}: {n}  [{sec.get('status', '?')}]")
    print("signing:", q.get("signing"))
    return 0


def _original_value(root: Path, request: dict):
    """Best-effort current master value for display; None if absent."""
    sym = (request.get("record_key") or {}).get("symbol")
    master = ROOT / "evidence" / "security_master.csv"
    if not sym or not master.exists():
        return None
    import csv
    with open(master, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if row.get("symbol") == sym:
                return {k: row.get(k) for k in row.keys()}
    return None


def cmd_show(args) -> int:
    rid = args.request_id
    req, rel = find_request(rid)
    if req is not None:
        rk = req.get("record_key") or {}
        print(f"request_id:      {rid}")
        print(f"kind:            {req.get('kind')}")
        print(f"source file:     {rel}")
        print(f"symbol:          {rk.get('symbol')}")
        print(f"security_id:     {rk.get('security_id')}")
        print(f"field:           {rk.get('field')}")
        print(f"trade_date:      {rk.get('trade_date', 'n/a')}")
        print(f"event_semantics: {req.get('event_semantics')}")
        print(f"proposed_value:  "
              f"{json.dumps(req.get('proposed_value'), sort_keys=True)}")
        orig = _original_value(ROOT, req)
        print(f"original_value:  "
              f"{json.dumps(orig, sort_keys=True) if orig else 'ABSENT'}")
        print(f"evidence_sha256: {req.get('evidence_sha256')}")
        print("evidence:")
        for e in req.get("evidence") or []:
            print(f"  - {json.dumps(e, sort_keys=True)[:300]}")
        print(f"restrictions:    {json.dumps(req.get('restrictions'))}")
        print(f"risk:            {req.get('risk_note') or req.get('note')}")
        print(f"status:          {req.get('status')}")
        appr = (ROOT / "evidence" / "identity_record_approvals"
                / f"{rid}.json")
        print(f"approval_file:   {appr} "
              f"({'present' if appr.exists() else 'absent'})")
        return 0
    # fall back to queue-level entries
    q = load_queue()
    for name, sec in q.get("sections", {}).items():
        blob = json.dumps(sec)
        if rid in blob:
            print(f"section: {name}")
            print(json.dumps(sec, indent=1, sort_keys=True)[:6000])
            return 0
    print(f"ERROR: request {rid} not found", file=sys.stderr)
    return 1


def _load_operator_key(key_file: str):
    """Load a single operator signing key. Refuses in-repo paths."""
    kf = Path(key_file).resolve()
    try:
        kf.relative_to(ROOT)
        raise SystemExit(
            f"ERROR: key file {kf} is inside the repository — refused")
    except ValueError:
        pass
    if not kf.is_file():
        raise SystemExit(f"ERROR: key file not found: {kf}")
    material = kf.read_bytes().strip()
    try:
        text = material.decode("ascii")
    except UnicodeDecodeError:
        text = ""
    if len(text) == 64 and all(c in "0123456789abcdef"
                              for c in text):
        return bytes.fromhex(text)
    if len(material) < 16:
        raise SystemExit("ERROR: signing key too short (min 16 bytes)")
    return material


def _keyring_for_sign(key_file: str, key_id: str) -> dict:
    key = _load_operator_key(key_file)
    p154 = _p154()
    actual = p154.key_id(key)
    if key_id and key_id != actual:
        raise SystemExit(
            f"ERROR: --key-id {key_id} does not match key file "
            f"(key_id={actual})")
    return {actual: key}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sign_envelope(kind: str, payload: dict, keyring: dict) -> dict:
    p154 = _p154()
    kid = next(iter(keyring))
    sig = p154.sign(payload, keyring[kid])
    return {
        "kind": kind,
        "attestation": {
            "attestation_version": "p166.v1",
            "signer_key_id": kid,
            "payload": payload,
            "signature": sig,
        },
    }


def cmd_sign(args) -> int:
    decision = args.decision.upper()
    if decision not in DECISIONS:
        raise SystemExit(f"ERROR: decision must be one of {DECISIONS}")
    reviewer = args.reviewer.strip()
    if not reviewer:
        raise SystemExit("ERROR: --reviewer required")
    if not args.rationale or not args.rationale.strip():
        raise SystemExit("ERROR: --rationale required")
    keyring = _keyring_for_sign(args.key_file, args.key_id)

    if args.request_id == "__duplicate_policy__":
        return _sign_policy(args, decision, reviewer, keyring)

    req, rel = find_request(args.request_id)
    if req is None:
        raise SystemExit(
            f"ERROR: identity request {args.request_id} not found")
    if not (req.get("evidence") or []):
        raise SystemExit(
            "ERROR: request has no evidence — approval blocked "
            "(missing evidence prevents approval)")
    p166 = _p166()
    exp = p166.expected_approval(req, ROOT)
    # source hashes: declared-only sha256 entries from the request
    # evidence (external artifacts); dict-shaped entries would be
    # byte-verified by the verifier.
    source_hashes = {}
    for i, e in enumerate(req.get("evidence") or []):
        sha = e.get("sha256") or e.get("document_sha256")
        if sha:
            source_hashes[f"evidence_{i}"] = sha
    payload = {
        "decision": "APPROVED" if decision == "APPROVE"
        else f"{decision}ED" if decision == "REJECT" else "DEFERRED",
        **{k: exp[k] for k in
           ("request_id", "request_sha256", "record_key",
            "proposed_value_sha256", "original_value_sha256",
            "methodology_version", "submitted_by")},
        "effective_dates": {},
        "restrictions": req.get("restrictions") or [],
        "source_hashes": source_hashes,
        "reviewer": reviewer,
        "decided_at": _now(),
        "rationale": args.rationale.strip(),
    }
    if args.expires_at:
        payload["expires_at"] = args.expires_at
    env = _sign_envelope("identity_record_approval", payload, keyring)
    out = (ROOT / "evidence" / "identity_record_approvals"
           / f"{args.request_id}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and not args.force:
        raise SystemExit(f"ERROR: {out} exists — use --force to replace")
    out.write_text(json.dumps(env, indent=1, sort_keys=True) + "\n")
    print(f"signed {decision} for {args.request_id} -> {out}")
    print("NOTE: only decision=APPROVED can verify as an approval; "
          "REJECT/DEFER are authenticated non-approvals.")
    return 0


def _sign_policy(args, decision, reviewer, keyring) -> int:
    sys.path.insert(0, str(ROOT / "tools"))
    import canonical_release as cr
    req_path = ROOT / cr.DUP_POLICY_REQUEST
    if not req_path.exists():
        raise SystemExit(f"ERROR: {cr.DUP_POLICY_REQUEST} absent")
    if decision != "APPROVE":
        raise SystemExit(
            "ERROR: duplicate policy only supports APPROVE here; "
            "REJECT/DEFER have no verifier semantics")
    pid = args.policy_id or next(iter(cr.DUP_POLICY_IDS))
    if pid not in cr.DUP_POLICY_IDS:
        raise SystemExit(
            f"ERROR: --policy-id must be one of {sorted(cr.DUP_POLICY_IDS)}")
    payload = {
        "request_sha256": _sha256_file(req_path),
        "policy_id": pid,
        "decision": "APPROVED",
        "reviewer": reviewer,
        "decided_at": _now(),
        "rationale": args.rationale.strip(),
    }
    if args.expires_at:
        payload["expires_at"] = args.expires_at
    env = _sign_envelope(cr.DUP_POLICY_KIND, payload, keyring)
    out = ROOT / cr.DUP_POLICY_APPROVAL
    if out.exists() and not args.force:
        raise SystemExit(f"ERROR: {out} exists — use --force")
    out.write_text(json.dumps(env, indent=1, sort_keys=True) + "\n")
    print(f"signed APPROVED policy {pid} -> {out}")
    return 0


def cmd_verify(_args) -> int:
    sys.path.insert(0, str(ROOT / "tools"))
    import canonical_release as cr
    keyring_path = os.environ.get(KEYRING_ENV)
    keyring = None
    if keyring_path:
        try:
            keyring = _p166()._load_keyring(keyring_path)
        except Exception as e:
            print(f"keyring error: {e}")
            keyring = {}
    ident = cr.verify_identity_approvals(ROOT, keyring)
    print("identity approvals:", ident["state"],
          f"checked={ident['checked']} approved={ident['approved']} "
          f"blocked={ident['blocked']}")
    pol = cr.verify_duplicate_policy(ROOT, keyring)
    print("duplicate policy:", pol["state"], pol.get("errors"))
    return 0


def cmd_keyring_init(args) -> int:
    out = Path(args.out).resolve()
    try:
        out.relative_to(ROOT)
        raise SystemExit(
            "ERROR: keyring must live OUTSIDE the repository "
            "(the P156 loader refuses in-repo keyrings)")
    except ValueError:
        pass
    if out.exists() and not args.force:
        raise SystemExit(f"ERROR: {out} exists — use --force")
    doc = {
        "_comment": ("Operator trusted-key keyring (P156 format). "
                     "Generate each key with: "
                     "openssl rand -hex 32. Fill key_hex values; "
                     "key_id must equal 'k_' + sha256(key_bytes)"
                     "[:16]. Keep this file outside the repo and "
                     "set NEPSE_OPERATOR_KEYRING to its path."),
        "keys": [{"key_id": "k_<16hex>", "key_hex": "<64hex>"}],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"keyring template -> {out}")
    print("Next steps:")
    print("  1. openssl rand -hex 32   # one key per authorized reviewer")
    print("  2. compute key_id = 'k_' + sha256(bytes.fromhex(key_hex))"
          "[:16]")
    print("  3. export NEPSE_OPERATOR_KEYRING=" + str(out))
    print("  4. review each request with: "
          "python3 tools/review_queue.py show <request_id>")
    print("  5. sign individually: python3 tools/review_queue.py sign "
          "--request-id <id> --decision APPROVE --reviewer <you> "
          "--key-id <k_...> --key-file <keyfile> --rationale <why>")
    print("  6. verify: python3 tools/review_queue.py verify")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    p = sub.add_parser("show")
    p.add_argument("request_id")
    p = sub.add_parser("sign")
    p.add_argument("--request-id", required=True,
                   help="request id, or __duplicate_policy__")
    p.add_argument("--decision", required=True,
                   choices=sorted(DECISIONS))
    p.add_argument("--reviewer", required=True)
    p.add_argument("--key-id", default=None)
    p.add_argument("--key-file", required=True,
                   help="operator key file OUTSIDE the repo")
    p.add_argument("--rationale", required=True)
    p.add_argument("--policy-id", default=None)
    p.add_argument("--expires-at", default=None)
    p.add_argument("--force", action="store_true")
    sub.add_parser("verify")
    p = sub.add_parser("keyring-init")
    p.add_argument("--out", required=True)
    p.add_argument("--force", action="store_true")
    args = ap.parse_args()
    return {"list": cmd_list, "show": cmd_show, "sign": cmd_sign,
            "verify": cmd_verify,
            "keyring-init": cmd_keyring_init}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
