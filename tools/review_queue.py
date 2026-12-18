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
QUEUE_GLOB = "release_review_queue_*.json"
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


def queue_path(explicit: str | None = None) -> Path:
    """Versioned queue selection: explicit path or newest
    evidence/release_review_queue_*.json — never a hardcoded stamp."""
    if explicit:
        return Path(explicit)
    cands = sorted((ROOT / "evidence").glob(QUEUE_GLOB))
    if not cands:
        raise SystemExit("ERROR: no review queue artifact found")
    return cands[-1]


def load_queue(explicit: str | None = None) -> dict:
    return json.loads(queue_path(explicit).read_text())


def iter_identity_requests():
    """Yield (request, source_file) for every identity request."""
    for rel in IDENTITY_REQUEST_FILES:
        p = ROOT / rel
        if not p.exists():
            continue
        doc = json.loads(p.read_text())
        for r in doc.get("requests", []):
            yield r, rel


# ------------------------------------------------------------------
# T02: real evidence-byte resolution
# ------------------------------------------------------------------
WS = ROOT.parent  # workspace root containing all agent checkouts
EVIDENCE_INDEX = ROOT / "evidence" / "review_evidence_index.json"
INDEX_ROOTS = [
    ROOT / "evidence",
    WS / "Nepse-master-data" / "evidence" / "captures",
    WS / "nepse-elite-ai-scanner-pro" / "data" / "evidence" / "raw",
]
INDEX_MAX_BYTES = 64 * 1024 * 1024


def _iter_index_files():
    for base in INDEX_ROOTS:
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or p == EVIDENCE_INDEX:
                continue
            try:
                if p.stat().st_size > INDEX_MAX_BYTES:
                    continue
            except OSError:
                continue
            yield p


def build_evidence_index(reindex: bool = False) -> dict:
    """sha256 -> [workspace-relative paths] over every accessible
    evidence byte store. Cached; --reindex forces a rebuild. Missing
    stores simply contribute nothing (fail-safe: unresolved evidence
    is reported missing, never assumed)."""
    if EVIDENCE_INDEX.exists() and not reindex:
        try:
            return json.loads(EVIDENCE_INDEX.read_text())
        except Exception:
            pass
    idx = {}
    for p in _iter_index_files():
        try:
            rel = str(p.relative_to(WS))
        except ValueError:
            rel = str(p)
        try:
            h = _sha256_file(p)
        except OSError:
            continue
        idx.setdefault(h, []).append(rel)
    doc = {"kind": "review_evidence_index",
           "generated_at_utc": datetime.now(timezone.utc).isoformat(),
           "roots": [str(r.relative_to(WS)) if r.is_relative_to(WS)
                     else str(r) for r in INDEX_ROOTS],
           "sha256_to_paths": idx}
    EVIDENCE_INDEX.write_text(json.dumps(doc, indent=0,
                                         sort_keys=True) + "\n")
    return doc


def evidence_index_map() -> dict:
    return build_evidence_index().get("sha256_to_paths", {})


def request_evidence_status(request: dict, idx: dict) -> dict:
    """Resolve every declared evidence hash to actual bytes.
    Returns per-entry status; a declared sha256 with no accessible
    bytes is MISSING — never treated as verified."""
    entries = []
    all_ok = True
    for i, e in enumerate(request.get("evidence") or []):
        sha = e.get("sha256") or e.get("document_sha256")
        paths = idx.get(sha, []) if sha else []
        # independently reproduce: re-hash the resolved file(s)
        verified = []
        for rel in paths:
            fp = WS / rel
            try:
                if _sha256_file(fp) == sha:
                    verified.append(rel)
            except OSError:
                pass
        ok = bool(sha) and bool(verified)
        all_ok = all_ok and ok
        entries.append({
            "index": i, "declared_sha256": sha,
            "source": e.get("source") or e.get("document_type"),
            "status": "VERIFIED_BYTES" if ok else "MISSING_BYTES",
            "resolved_paths": verified,
            "excerpt": e.get("excerpt"),
            "page": e.get("page"),
            "document_date": e.get("document_date"),
        })
    return {"entries": entries, "all_verified": all_ok}


def _master_symbols() -> set:
    import csv as _csv
    out = set()
    for cand in (ROOT / "evidence").glob("security_master*.csv"):
        with open(cand, newline="", encoding="utf-8-sig") as fh:
            for r in _csv.DictReader(fh):
                if r.get("symbol"):
                    out.add(r["symbol"])
    return out


def _request_flags(request: dict, idx: dict, master_syms: set) -> dict:
    """Full per-request verification -> category + flags."""
    rk = request.get("record_key") or {}
    ev = request_evidence_status(request, idx)
    flags = []
    blob = json.dumps(request.get("proposed_value") or {},
                      sort_keys=True).lower() + " " + str(
        request.get("event_semantics") or "").lower()
    ca_terms = ("split", "dividend", "bonus share", "right issue",
                "right_share", "corporate action")
    # chronology is UNRESOLVED only when the request itself signals a
    # contested ordering/entity succession — a plain listing-date or
    # ISIN-binding proposal is not a chronology conflict.
    chrono_signals = (("merger", "successor", "predecessor",
                       "chronolog")
                      if (request.get("counterparty")
                          or request.get("restrictions"))
                      else ("merger", "successor", "predecessor"))
    unresolved_ca = any(t in blob for t in ca_terms)
    unresolved_chrono = any(t in blob for t in chrono_signals)
    integrity = request.get("_integrity_errors") or []
    if integrity:
        flags.append("CONFLICTING_EVIDENCE")
    if not ev["all_verified"]:
        flags.append("MISSING_SOURCE_BYTES")
    sid = rk.get("security_id")
    sym = rk.get("symbol")
    if not sid or (sym and master_syms and sym not in master_syms):
        flags.append("UNRESOLVED_IDENTITY")
    if unresolved_ca:
        flags.append("UNRESOLVED_CORPORATE_ACTION")
    if unresolved_chrono:
        flags.append("UNRESOLVED_CHRONOLOGY")
    # precedence: conflicts > missing bytes > identity > CA > chrono
    order = ["CONFLICTING_EVIDENCE", "MISSING_SOURCE_BYTES",
             "UNRESOLVED_IDENTITY", "UNRESOLVED_CORPORATE_ACTION",
             "UNRESOLVED_CHRONOLOGY"]
    cat = next((c for c in order if c in flags), "REVIEW_READY")
    return {"category": cat, "flags": flags, "evidence": ev,
            "record_key": rk}


def cmd_packages(args) -> int:
    """T02: categorize all 149 outstanding requests with REAL
    evidence-byte verification and emit at most ten genuinely
    review-ready packages. REVIEW_READY requires every declared
    evidence hash to resolve to accessible bytes that reproduce the
    hash — a sha256 field alone is not evidence."""
    idx = build_evidence_index(
        reindex=bool(getattr(args, "reindex", False))
    ).get("sha256_to_paths", {})
    master_syms = _master_symbols()
    offset = getattr(args, "offset", 0) or 0
    results = {}
    packages = []
    n_policy = 0
    review_ready_iter = []
    for req, rel in iter_identity_requests():
        rid = req.get("request_id")
        info = _request_flags(req, idx, master_syms)
        results[rid] = {"category": info["category"],
                        "flags": info["flags"],
                        "source_file": rel,
                        "evidence": info["evidence"]["entries"]}
        if info["category"] == "REVIEW_READY":
            review_ready_iter.append((req, rel, info))
    for req, rel, info in review_ready_iter[offset:offset + 10]:
            rid = req.get("request_id")
            rk = info["record_key"]
            orig = _original_value(ROOT, req)
            orig_val = None
            if orig:
                fld = rk.get("field") or ""
                orig_val = orig.get(fld) or orig
            packages.append({
                "request_id": rid,
                "symbol": rk.get("symbol"),
                "security_id": rk.get("security_id"),
                "field": rk.get("field"),
                "event_semantics": req.get("event_semantics"),
                "original_value": orig_val,
                "proposed_value": req.get("proposed_value"),
                "source_evidence": info["evidence"]["entries"],
                "verified_artifact_hashes": [
                    e["declared_sha256"] for e in
                    info["evidence"]["entries"]],
                "restrictions": req.get("restrictions") or [],
                "recommended_decision": "DEFER",
                "recommendation_rationale": (
                    "evidence bytes verified but proposed value "
                    "requires human confirmation against the source "
                    "document content; DEFER is the safe default "
                    "until a reviewer inspects the resolved bytes"),
                "expected_downstream_impact": (
                    "APPROVE would admit this identity/lifecycle "
                    "correction into the authenticated key set; "
                    "REJECT/DEFER leaves the record blocked"),
                "reviewer_must_verify": [
                    "resolved source bytes actually state the "
                    "proposed value",
                    "security_id/symbol binding is correct",
                    "effective-date boundaries vs lifecycle window",
                    "no conflicting observation in evidence",
                    "restrictions acceptable for research use"],
            })
    # duplicate-policy request -> its own category
    policy = {"category": "DUPLICATE_POLICY_REVIEW",
              "request": "__duplicate_policy__",
              "note": "sign via review_queue.py sign "
                      "--request-id __duplicate_policy__"}
    cats = {}
    for rid, info in results.items():
        cats.setdefault(info["category"], []).append(rid)
    out = {
        "kind": "human_review_packages",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "queue": queue_path(getattr(args, "queue", None)).name,
        "batch_offset": offset,
        "evidence_index": EVIDENCE_INDEX.name,
        "categories": {k: {"count": len(v), "request_ids": v}
                       for k, v in sorted(cats.items())},
        "duplicate_policy": policy,
        "review_packages": packages,
        "review_ready_count": len(cats.get("REVIEW_READY", [])),
        "note": ("REVIEW_READY means evidence bytes resolve and "
                 "hash-verify; it is NOT approval. Every decision "
                 "still requires an individual human signature. "
                 "Recommendations are advisory DEFER defaults."),
        "admitted_records": 0,
    }
    suffix = "" if offset == 0 else f"_batch{offset // 10 + 1}"
    op = ROOT / "evidence" / f"review_packages{suffix}_latest.json"
    op.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: len(v) for k, v in cats.items()}))
    print(f"review_ready={out['review_ready_count']} "
          f"packages={len(packages)} -> {op}")
    return 0


def find_request(request_id: str):
    for r, rel in iter_identity_requests():
        if r.get("request_id") == request_id:
            return r, rel
    return None, None


def cmd_list(args) -> int:
    q = load_queue(getattr(args, "queue", None))
    print(f"queue: {queue_path(getattr(args, 'queue', None))}")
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
    q = load_queue(getattr(args, "queue", None))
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
    ev = req.get("evidence") or []
    if not ev:
        raise SystemExit(
            "ERROR: request has no evidence — approval blocked "
            "(missing evidence prevents approval)")
    # T02/A70-D: APPROVE requires the request to be fully
    # REVIEW_READY — every declared evidence hash must resolve to
    # accessible bytes reproducing the hash AND no unresolved
    # identity, chronology, corporate-action or conflicting-evidence
    # flag may remain. REJECT/DEFER are legitimate decisions on
    # incomplete evidence and are exempt.
    if decision == "APPROVE":
        idx = evidence_index_map()
        info = _request_flags(req, idx, _master_symbols())
        if info["category"] != "REVIEW_READY":
            raise SystemExit(
                f"ERROR: APPROVE blocked — request category is "
                f"{info['category']} (flags: {info['flags']}). "
                f"Resolve the underlying evidence gap first or "
                f"choose REJECT/DEFER.")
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
        "evidence_sha256": req.get("evidence_sha256"),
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
    existed = out.exists()
    if existed and not args.force:
        raise SystemExit(f"ERROR: {out} exists — use --force to replace")
    out.write_text(json.dumps(env, indent=1, sort_keys=True) + "\n")
    # audit trail: every signing event is appended, never overwritten
    audit = (ROOT / "evidence" / "identity_record_approvals"
             / "_audit_log.jsonl")
    with open(audit, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({
            "ts": _now(), "request_id": args.request_id,
            "decision": decision, "reviewer": reviewer,
            "signer_key_id": next(iter(keyring)),
            "payload_sha256": hashlib.sha256(
                json.dumps(payload, sort_keys=True).encode()
            ).hexdigest(),
            "approval_file": out.name,
            "replaced_prior": bool(existed and args.force),
        }, sort_keys=True) + "\n")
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
    p = sub.add_parser("list")
    p.add_argument("--queue", default=None)
    p = sub.add_parser("show")
    p.add_argument("request_id")
    p.add_argument("--queue", default=None)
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
    sub.add_parser("categorize")
    p = sub.add_parser("packages")
    p.add_argument("--queue", default=None)
    p.add_argument("--offset", type=int, default=0,
                   help="skip this many REVIEW_READY requests "
                        "(emit the next batch of ten)")
    p.add_argument("--reindex", action="store_true",
                   help="rebuild the evidence-byte sha256 index")
    p = sub.add_parser("keyring-init")
    p.add_argument("--out", required=True)
    p.add_argument("--force", action="store_true")
    args = ap.parse_args()
    return {"list": cmd_list, "show": cmd_show, "sign": cmd_sign,
            "verify": cmd_verify,
            "keyring-init": cmd_keyring_init,
            "categorize": cmd_categorize,
            "packages": cmd_packages}[args.cmd](args)


def cmd_categorize(args) -> int:
    """T03: categorize every identity request for human triage and emit
    a prioritized first batch (<=10 evidence-complete requests).

    Categories:
      A evidence-complete   — sha256 evidence present, identity
                              resolved, no integrity flags
      B missing source bytes— no sha256-bearing evidence entries
      C conflicting values  — producer integrity flags present
      D unresolved identity — no security_id or master row absent
      E chronology/CA restriction — restrictions or lifecycle-date
                              semantics needing extra evidence
      F duplicate-policy    — handled separately (__duplicate_policy__)
    """
    import csv as _csv
    master_syms = set()
    mp = ROOT / "evidence" / "security_master.csv"
    if not mp.exists():
        for cand in (ROOT / "evidence").glob("security_master*.csv"):
            mp = cand
            break
    if mp.exists():
        with open(mp, newline="", encoding="utf-8-sig") as fh:
            for r in _csv.DictReader(fh):
                master_syms.add(r.get("symbol"))
    cats = {"A": [], "B": [], "C": [], "D": [], "E": []}
    for req, rel in iter_identity_requests():
        rid = req.get("request_id")
        rk = req.get("record_key") or {}
        ev = req.get("evidence") or []
        has_sha = any(e.get("sha256") or e.get("document_sha256")
                      for e in ev)
        integrity = req.get("_integrity_errors") or []
        no_sid = not rk.get("security_id")
        sym_unknown = (rk.get("symbol")
                       and master_syms and rk["symbol"] not in master_syms)
        sem = str(req.get("event_semantics") or "").lower()
        restricted = (bool(req.get("restrictions"))
                      or any(w in sem for w in
                             ("corporate", "chronolog", "split",
                              "dividend", "bonus", "right")))
        if not ev or not has_sha:
            cats["B"].append(rid)
        elif integrity:
            cats["C"].append(rid)
        elif no_sid or sym_unknown:
            cats["D"].append(rid)
        elif restricted:
            cats["E"].append(rid)
        else:
            cats["A"].append(rid)
    batch = []
    for rid in cats["A"][:10]:
        req, _ = find_request(rid)
        rk = req.get("record_key") or {}
        batch.append({
            "request_id": rid,
            "symbol": rk.get("symbol"),
            "field": rk.get("field"),
            "reviewer_must_verify": [
                "source document bytes match evidence sha256",
                "proposed_value matches the cited document",
                "security_id/symbol binding is correct",
                "no conflicting observation in evidence",
                "restrictions acceptable for research use"],
        })
    out = {
        "kind": "human_review_categories",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "queue": queue_path(getattr(args, "queue", None)).name,
        "categories": {k: {"count": len(v), "request_ids": v}
                       for k, v in cats.items()},
        "duplicate_policy": "category F — sign via "
                            "--request-id __duplicate_policy__",
        "prioritized_first_batch": batch,
        "note": ("categories are triage heuristics; every decision "
                 "still requires individual human review and an "
                 "externally-keyed signature. Category A requests "
                 "are evidence-complete candidates for consideration "
                 "— NOT pre-approved."),
        "admitted_records": 0,
    }
    op = ROOT / "evidence" / "review_categories_latest.json"
    op.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: len(v) for k, v in cats.items()}))
    print(f"batch={len(batch)} -> {op}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
