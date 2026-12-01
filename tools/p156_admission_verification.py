#!/usr/bin/env python3
"""P156 — admission-side evidence trust verification.

Independent admission boundary for P150/P154 capture fragments. Unlike
``assemble()`` (a capture-pipeline stage that trusts its own key context),
this tool re-verifies everything from retained bytes plus an
operator-supplied trusted-key keyring, then emits an explicit admission
decision state. Self-reported ``attestation_status`` /
``attestation_sha256`` manifest fields are recorded as CLAIMS ONLY and
never trusted.

States (no automatic transition into ELIGIBLE_FOR_REVIEW):
  VERIFIED_AUTHENTIC           signature + payload + integrity verified
  ELIGIBLE_FOR_REVIEW          VERIFIED_AUTHENTIC + authority + content OK
  DECLARED_UNATTESTED          no attestation present (legacy captures)
  INVALID_ATTESTATION          malformed/tampered attestation or signature
  UNKNOWN_SIGNER               signer_key_id not in trusted keyring
  KEY_UNAVAILABLE              verification required but no keyring supplied
  SOURCE_AUTHORITY_UNVERIFIED  authority/URL fails official-source rules
  PROVENANCE_MISMATCH          signed payload != current fragment fields
  CONTENT_HASH_MISMATCH        raw artifact bytes != signed hash/size
  QUARANTINED                  fragment flagged with validation_problems

Authenticity != correctness: ELIGIBLE_FOR_REVIEW only means the capture
is cryptographically intact and provenance-consistent — it is NOT an
admission. Record-level admission still requires the independent
release-gate human approval path (tools/release_gate.py).

Usage:
  python3 tools/p156_admission_verification.py decide \
      --fragment F [--attest A] --trusted-keys KEYS.json [--log LOG.jsonl]
  python3 tools/p156_admission_verification.py batch \
      --fragments-root DIR --trusted-keys KEYS.json [--log LOG.jsonl]

Trusted keyring JSON (supplied by the operator, kept outside the repo):
  {"keys": [{"key_id": "k_<16hex>", "key_hex": "<64hex>"}, ...]}
Key IDs are public identifiers (sha256(key)[:16]); secrets never logged.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULE_VERSION = "p156.v1"

STATES = {
    "VERIFIED_AUTHENTIC", "ELIGIBLE_FOR_REVIEW", "DECLARED_UNATTESTED",
    "INVALID_ATTESTATION", "UNKNOWN_SIGNER", "KEY_UNAVAILABLE",
    "SOURCE_AUTHORITY_UNVERIFIED", "PROVENANCE_MISMATCH",
    "CONTENT_HASH_MISMATCH", "QUARANTINED",
}


def _load(name, filename):
    p = Path(__file__).resolve().parent / filename
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_p154 = _load("p154_attestation", "p154_capture_attestation.py")
_p150 = _load("p150_capture_mod", "p150_public_source_capture.py")


class KeyringError(Exception):
    pass


def load_keyring(path: str | None) -> dict[str, bytes]:
    """Load {key_id: key_bytes}. Refuses keyrings inside the repo."""
    if not path:
        return {}
    kp = Path(path).resolve()
    try:
        kp.relative_to(ROOT)
        raise KeyringError(f"keyring {kp} is inside the repository — refused")
    except ValueError:
        pass
    if not kp.is_file():
        raise KeyringError(f"keyring not found: {kp}")
    try:
        doc = json.loads(kp.read_text())
    except Exception as e:
        raise KeyringError(f"keyring unreadable: {e}")
    keys = doc.get("keys")
    if not isinstance(keys, list):
        raise KeyringError("keyring 'keys' must be a list")
    ring = {}
    for i, k in enumerate(keys):
        kid = k.get("key_id")
        kh = k.get("key_hex")
        if not (isinstance(kid, str) and kid) or \
                not (isinstance(kh, str) and len(kh) == 64):
            raise KeyringError(f"keyring entry {i} malformed")
        try:
            raw = bytes.fromhex(kh)
        except ValueError:
            raise KeyringError(f"keyring entry {i} bad hex")
        if len(raw) < 16:
            raise KeyringError(f"keyring entry {i} key too short")
        ring[kid] = raw
    return ring


def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True).encode("utf-8")


def _find_attestations(fragment: Path, explicit: str | None) -> list[Path]:
    """All attestation candidates for a fragment. An explicit --attest
    path is ADDITIONAL evidence: if it disagrees with the auto-detected
    sibling, that is a duplicate-attestation condition."""
    cands: list[Path] = []
    if fragment.name.endswith(".fetch.json"):
        stem = fragment.name[: -len(".fetch.json")]
        cands += sorted(fragment.parent.glob(stem + ".attest.json"))
    else:
        cands += sorted(fragment.parent.glob(fragment.stem + ".attest.json"))
    if explicit:
        cands.append(Path(explicit))
    # de-dup identical resolutions, keep only existing files
    return [Path(p) for p in sorted({p.resolve() for p in cands})
            if p.is_file()]


def _check_url_authority(rec: dict) -> list[str]:
    """Source-authority validation against the official allowlist."""
    problems = []
    authority = rec.get("source_authority")
    urls = [rec.get("request_url"), rec.get("final_url")]
    for h in rec.get("hops") or []:
        if isinstance(h, dict):
            urls.append(h.get("url"))
    for r in rec.get("redirects") or []:
        urls.append(r)
    if authority == "official":
        for u in urls:
            if u and (_p150._validate_fetch_url(str(u))
                      or _p150._host_of(str(u)) not in _p150.OFFICIAL_HOSTS):
                problems.append(f"official provenance URL rejected: {u}")
    elif authority in ("secondary", "synthetic"):
        # third-party/synthetic can never be official evidence — flag but
        # they may still be ELIGIBLE only for review as non-official.
        pass
    else:
        problems.append(f"unknown source_authority: {authority}")
    return problems


def _check_response_sanity(payload: dict, now: datetime) -> list[str]:
    """Timestamp/status/content-type sanity on the signed payload."""
    problems = []
    ret = payload.get("retrieved_at")
    try:
        dt = datetime.fromisoformat(str(ret))
        if dt.tzinfo is None:
            problems.append("retrieved_at lacks timezone")
        elif dt > now:
            problems.append("retrieved_at is in the future")
    except Exception:
        problems.append("retrieved_at malformed")
    if payload.get("http_status") != 200:
        problems.append(f"http_status={payload.get('http_status')}")
    if not payload.get("content_type"):
        problems.append("content_type missing")
    return problems


def _check_content_hash(fragment: Path, frag_root: Path, payload: dict) -> list[str]:
    """Raw artifact bytes must match signed sha256/byte_size."""
    problems = []
    rec = {}
    try:
        rec = json.loads(fragment.read_text())
    except Exception:
        return ["fragment unreadable for content check"]
    raw_rel = rec.get("raw_path")
    if not raw_rel:
        return ["fragment has no raw_path"]
    raw = _p150._resolve_fragment_raw(frag_root, raw_rel)
    if raw is None:
        return ["raw_path escapes fragment root or missing"]
    blob = raw.read_bytes()
    if len(blob) != payload.get("byte_size"):
        problems.append("raw byte_size != signed byte_size")
    if hashlib.sha256(blob).hexdigest() != payload.get("sha256"):
        problems.append("raw sha256 != signed sha256")
    return problems


def decide(fragment: Path, frag_root: Path, attest_explicit: str | None,
           keyring: dict[str, bytes], quarantine: bool = False,
           now: datetime | None = None) -> dict:
    """Produce an admission decision dict. Never mutates inputs."""
    now = now or datetime.now(timezone.utc)
    decision = {
        "rule_version": RULE_VERSION,
        "capture_id": None,
        "fragment": str(fragment),
        "claimed_attestation_status": None,
        "signer_key_id": None,
        "state": None,
        "reasons": [],
        "decided_at": now.isoformat(),
        "admitted_records": 0,
    }

    # 1. fragment must parse
    try:
        rec = json.loads(fragment.read_text())
    except Exception as e:
        decision["state"] = "PROVENANCE_MISMATCH"
        decision["reasons"].append(f"fragment unreadable: {e}")
        return decision
    decision["capture_id"] = rec.get("capture_id")
    # claims recorded but NEVER trusted
    decision["claimed_attestation_status"] = rec.get("attestation_status")

    # 2. quarantine flag (fragment self-report or operator) — retained,
    #    not deleted, never eligible
    if quarantine or rec.get("validation_problems"):
        decision["state"] = "QUARANTINED"
        decision["reasons"].append(
            "validation_problems present" if rec.get("validation_problems")
            else "operator quarantine")
        return decision

    # 3. locate attestation
    cands = _find_attestations(fragment, attest_explicit)
    if not cands:
        decision["state"] = "DECLARED_UNATTESTED"
        decision["reasons"].append("no attestation file present")
        return decision
    if len(cands) > 1:
        decision["state"] = "INVALID_ATTESTATION"
        decision["reasons"].append(
            f"duplicate attestation files: {[str(c) for c in cands]}")
        return decision
    attest = cands[0]
    decision["attestation"] = str(attest)
    try:
        doc = json.loads(attest.read_text())
    except Exception as e:
        decision["state"] = "INVALID_ATTESTATION"
        decision["reasons"].append(f"attestation unreadable: {e}")
        return decision
    payload = doc.get("payload")
    sig = doc.get("signature")
    kid = doc.get("signer_key_id")
    if doc.get("attestation_version") != _p154.ATTEST_VERSION \
            or not isinstance(payload, dict) or not isinstance(sig, str):
        decision["state"] = "INVALID_ATTESTATION"
        decision["reasons"].append("malformed attestation document")
        return decision

    # 4. key availability
    if not keyring:
        decision["state"] = "KEY_UNAVAILABLE"
        decision["signer_key_id"] = kid
        decision["reasons"].append("no trusted keyring supplied")
        return decision

    # 5. resolve signer key
    if kid:
        if kid not in keyring:
            decision["state"] = "UNKNOWN_SIGNER"
            decision["signer_key_id"] = kid
            decision["reasons"].append(f"signer_key_id {kid} not in keyring")
            return decision
        key = keyring[kid]
    else:
        # legacy attestation without key id: try every trusted key
        key = None
        for k in keyring.values():
            if hmac.compare_digest(sig, _p154.sign(payload, k)):
                key = k
                break
        if key is None:
            decision["state"] = "UNKNOWN_SIGNER"
            decision["reasons"].append(
                "legacy attestation: no trusted key verified signature")
            return decision

    decision["signer_key_id"] = kid or _p154.key_id(key)

    # 6. signature check
    if not hmac.compare_digest(sig, _p154.sign(payload, key)):
        decision["state"] = "INVALID_ATTESTATION"
        decision["reasons"].append("HMAC signature mismatch")
        return decision

    # 7. payload must match current fragment bytes exactly
    rebuilt = _p154.build_payload(fragment, rec)
    stale = [k for k in _p154.PAYLOAD_FIELDS
             if payload.get(k) != rebuilt.get(k)]
    if stale:
        decision["state"] = "PROVENANCE_MISMATCH"
        decision["reasons"].append(
            f"signed payload stale vs fragment: {sorted(stale)}")
        return decision

    # 8. source-authority + URL + response sanity validation
    auth_problems = _check_url_authority(rec) + \
        _check_response_sanity(payload, now)
    if auth_problems:
        decision["state"] = "SOURCE_AUTHORITY_UNVERIFIED"
        decision["reasons"].extend(auth_problems)
        return decision

    # 9. content hash vs signed values (raw artifact bytes)
    content_problems = _check_content_hash(fragment, frag_root, payload)
    if content_problems:
        decision["state"] = "CONTENT_HASH_MISMATCH"
        decision["reasons"].extend(content_problems)
        return decision

    decision["state"] = "VERIFIED_AUTHENTIC"
    # authenticity != admission: only official-authority captures whose
    # URLs passed the allowlist may be review-eligible; secondary/
    # synthetic stay VERIFIED_AUTHENTIC but never official-eligible.
    if rec.get("source_authority") == "official":
        decision["state"] = "ELIGIBLE_FOR_REVIEW"
        decision["reasons"].append(
            "signature+payload+authority+content verified; "
            "record-level review still required — NOT admitted")
    else:
        decision["reasons"].append(
            f"authentic {rec.get('source_authority')} capture; "
            "cannot be official evidence")
    return decision


def _record_hash(rec: dict) -> str:
    body = {k: v for k, v in rec.items() if k != "record_hash"}
    return hashlib.sha256(_canonical(body)).hexdigest()


def append_decision_log(log_path: Path, decision: dict) -> None:
    """Append a hash-chained decision record. Hash chain gives
    tamper-EVIDENCE (not immutability — storage is ordinary FS)."""
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    prev = "0" * 64
    if log_path.exists() and log_path.stat().st_size:
        last = None
        for line in log_path.read_text().splitlines():
            if line.strip():
                last = json.loads(line)
        if last:
            prev = last.get("record_hash", prev)
    rec = dict(decision)
    rec["prev_record_hash"] = prev
    rec["record_hash"] = _record_hash(rec)
    with open(log_path, "a") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")


def cmd_decide(args) -> int:
    frag = Path(args.fragment).resolve()
    frag_root = frag.parent
    try:
        keyring = load_keyring(args.trusted_keys)
    except KeyringError as e:
        print(f"ERROR: {e}")
        return 1
    d = decide(frag, frag_root, args.attest, keyring,
               quarantine=args.quarantine)
    print(json.dumps(d, indent=1, sort_keys=True))
    if args.log:
        append_decision_log(Path(args.log), d)
    return 0 if d["state"] in ("VERIFIED_AUTHENTIC", "ELIGIBLE_FOR_REVIEW",
                               "DECLARED_UNATTESTED") else 1


def verify_tree(fragments_root, keyring: dict[str, bytes],
                quarantine: bool = False) -> list[dict]:
    """Verify every *.fetch.json under fragments_root. Shared by the
    batch CLI and the P157 release-gate integration."""
    root = Path(fragments_root)
    if not root.is_dir():
        return []
    decisions = []
    for f in sorted(root.rglob("*.fetch.json")):
        frag_root = f.parent.parent if f.parent.name == "fragments" \
            else f.parent
        decisions.append(decide(f, frag_root, None, keyring,
                                quarantine=quarantine))
    return decisions


def cmd_batch(args) -> int:
    try:
        keyring = load_keyring(args.trusted_keys)
    except KeyringError as e:
        print(f"ERROR: {e}")
        return 1
    decisions = verify_tree(args.fragments_root, keyring,
                            quarantine=args.quarantine)
    if not decisions:
        print(f"ERROR: no *.fetch.json under {args.fragments_root}")
        return 1
    for d in decisions:
        if args.log:
            append_decision_log(Path(args.log), d)
    print(json.dumps({"decisions": decisions,
                      "counts": _counts(decisions)}, indent=1,
                     sort_keys=True))
    return 0


def _counts(decisions):
    out = {}
    for d in decisions:
        out[d["state"]] = out.get(d["state"], 0) + 1
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("decide", "batch"):
        sp = sub.add_parser(name)
        if name == "decide":
            sp.add_argument("--fragment", required=True)
            sp.add_argument("--attest", default=None)
        else:
            sp.add_argument("--fragments-root", required=True)
        sp.add_argument("--trusted-keys", default=None,
                        help="keyring JSON outside repo; omit -> KEY_UNAVAILABLE")
        sp.add_argument("--log", default=None,
                        help="append hash-chained decision log (JSONL)")
        sp.add_argument("--quarantine", action="store_true")
        sp.set_defaults(fn=cmd_decide if name == "decide" else cmd_batch)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
