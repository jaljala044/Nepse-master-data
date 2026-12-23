"""Agent 10 — release-gate approval state matrix against Agent 8's actual
cryptographic verifier (canonical_release.verify_release_gate_approval,
agent8/canonical-release @ 298479f1, p154 HMAC + p156 external keyring).

Executes the real verifier on synthetic scratch roots covering:
  absent / PENDING template / plaintext APPROVED / forged signature /
  revoked / expired / valid synthetic authenticated approval.

All artifacts are synthetic fixtures under temp dirs; nothing is written
to repo evidence and nothing is admitted.
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
SRC = "2026-11-29"

# --- load Agent 8 v3 consumer modules (pinned external dependency) ---
CONSUMER_DIR = Path(os.environ.get(
    "AGENT8_CONSUMER_DIR", "/tmp/agent8-consumer/tools"))


def _load(name, fname):
    spec = importlib.util.spec_from_file_location(
        name, CONSUMER_DIR / fname)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def build_root(tmp: Path, approval_doc, signed=False, key=None,
               revoke=False, expire_hours=None):
    """Create a scratch root with evidence/{approval,admission,request}."""
    ev = tmp / "evidence"
    ev.mkdir(parents=True, exist_ok=True)
    # tier report = real committed artifact bytes
    tier_src = EVID / f"exception_admission_tiers_{SRC}.json"
    tier = ev / "exception_admission_tiers_2026-11-29.json"
    tier.write_bytes(tier_src.read_bytes())
    tier_sha = _sha(tier)
    adm = {
        "schema_version": 1, "kind": "release_admission",
        "generated_at_utc": "2026-12-02T00:00:00+00:00",
        "request": "release_gate_request_test.json",
        "tier_report": tier.name,
        "tier_report_sha256": tier_sha,
        "admitted": 0, "keys": [],
    }
    (ev / "release_gate_request_test.json").write_text(json.dumps(
        {"kind": "release_gate_request", "tier_report": tier.name}))
    if signed:
        p154 = _load("p154", "p154_capture_attestation.py")
        now = datetime.now(timezone.utc)
        payload = {
            "decision": "APPROVED",
            "request_sha256": tier_sha,
            "methodology_version": "release_gate.v1",
            "reviewer": "synthetic-test-reviewer",
            "rationale": "synthetic test only",
            "decided_at": now.isoformat(),
        }
        if expire_hours is not None:
            payload["expires_at"] = (
                now + timedelta(hours=expire_hours)).isoformat()
        approval_doc = dict(approval_doc)
        approval_doc["attestation"] = {
            "attestation_version": "p166.v1",
            "payload": payload,
            "signer_key_id": "test-key-1",
            "signature": p154.sign(payload, key),
        }
    appr_path = ev / "release_gate_approval.json"
    appr_path.write_text(json.dumps(approval_doc))
    adm["approval_sha256"] = _sha(appr_path)
    (ev / "release_admission_2026-11-29.json").write_text(
        json.dumps(adm))
    if revoke:
        (ev / "release_gate_revocations.json").write_text(json.dumps(
            {"revoked_approval_sha256": [_sha(appr_path)]}))
    return tmp


def make_keyring(tmp: Path):
    key = bytes.fromhex("ab" * 32)
    kr = tmp / "operator_keyring.json"
    kr.write_text(json.dumps({"keys": [
        {"key_id": "test-key-1", "key_hex": ("ab" * 32)}]}))
    return key, str(kr)


def run_case(name, root, keyring_path):
    cr = _load("canonical_release", "canonical_release.py")
    os.environ["NEPSE_OPERATOR_KEYRING"] = keyring_path or ""
    out = cr.verify_release_gate_approval(Path(root))
    chain_errs, ctx = cr.verify_admission_chain(
        Path(root), Path(root) / "evidence" /
        "release_admission_2026-11-29.json")
    return {"case": name,
            "authenticated": out.get("authenticated"),
            "errors": out.get("errors"),
            "chain_errors": chain_errs,
            "admitted_keys": (len(cr.admitted_keys(Path(root), ctx)[0])
                              if ctx else None)}


def main():
    cr = _load("canonical_release", "canonical_release.py")
    results = []
    tier_sha = _sha(EVID / f"exception_admission_tiers_{SRC}.json")
    base_doc = {"kind": "release_gate_approval", "decision": "APPROVED",
                "request_sha256": tier_sha, "reviewer": "x",
                "decided_at": "2026-11-29T22:00:00+05:45",
                "rationale": "r"}
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        key, kr = make_keyring(tmp)

        # 1 absent
        r = tmp / "c1"; (r / "evidence").mkdir(parents=True)
        (r / "evidence" / "release_admission_2026-11-29.json").write_text(
            json.dumps({"kind": "release_admission",
                        "tier_report_sha256": "0" * 64}))
        results.append(run_case("approval_absent", r, kr))

        # 2 PENDING template
        pend = dict(base_doc, status="PENDING_HUMAN_APPROVAL",
                    approved=False, decision=None)
        results.append(run_case("pending_template",
                                build_root(tmp / "c2", pend), kr))

        # 3 plaintext APPROVED (real base-branch shape: no attestation)
        plain = dict(base_doc)
        results.append(run_case("plaintext_approved_no_attestation",
                                build_root(tmp / "c3", plain), kr))

        # 4 forged signature (valid-looking attestation, wrong key)
        forged_key = bytes.fromhex("cd" * 32)
        results.append(run_case("forged_signature",
                                build_root(tmp / "c4", base_doc,
                                           signed=True, key=forged_key),
                                kr))

        # 5 revoked
        results.append(run_case("revoked",
                                build_root(tmp / "c5", base_doc, signed=True,
                                           key=key, revoke=True), kr))

        # 6 expired
        results.append(run_case("expired",
                                build_root(tmp / "c6", base_doc, signed=True,
                                           key=key, expire_hours=-1), kr))

        # 7 valid synthetic authenticated
        results.append(run_case("valid_synthetic_authenticated",
                                build_root(tmp / "c7", base_doc, signed=True,
                                           key=key), kr))

        # 8 real repo state (base-branch artifacts post-merge)
        results.append(run_case("real_repo_current_state", ROOT, kr))

    out = {"artifact": "agent10_gate_approval_matrix_2026-12-02",
           "consumer": {"branch": "agent8/canonical-release",
                        "head": "298479f1a6fe793ffa5765038c41bbf115d9d10f",
                        "verifier": "verify_release_gate_approval + "
                                    "verify_admission_chain"},
           "results": results, "admitted_records": 0,
           "note": "all scratch artifacts synthetic; real_repo case reads "
                   "committed evidence only"}
    (EVID / "agent10_gate_approval_matrix_2026-12-02.json").write_text(
        json.dumps(out, indent=1))
    for r in results:
        print(r["case"], "->", "AUTH" if r["authenticated"] else "REJ",
              r["errors"][:3], "chain:", r["chain_errors"][:2],
              "keys:", r["admitted_keys"])


if __name__ == "__main__":
    main()
