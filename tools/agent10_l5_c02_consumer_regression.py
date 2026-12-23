#!/usr/bin/env python3
"""C02 — latest-head consumer regression.

Verifies that the vendored consumer snapshots are byte-identical to the
CURRENT upstream heads, then re-runs the targeted regression suite
against them:

  * Agent 8  PR #76 head ed9ef0c5983f4e41793c38fd4da330a6e99997e4
    (tests/vendor_agent8_ed9ef0c5/tools/)
  * Agent 3  scanner PR #564 head
    34a8eab8b880e16e2faf843a7a17bda004490899 — canonical_history_consumer.py
    blob is UNCHANGED since c2695417 (same git blob sha), vendored copy
    verified byte-identical to the new head
  * Agent 9  scanner PR #563 head c73ef4bcf496fe492d345b6ba004d6d073c3cf16
    (recorded; no correction-bundle consumer contract — see C05)
  * Agent 1  PR #75 head 95f25dee6ace89c27c72efdf56b0e5ebc57a32d6
    (recorded; producer/evidence branch — factual certification handoff)
  * Agent 7  PR #70 head adbea8433c520f52560f4cbb0941e2942d008eee
    (recorded; chronology/identity evidence branch)

Regression executed:
  1. byte-identity of every vendored file vs upstream raw at pinned SHA
  2. full canonical pipeline re-run via agent10_l5_production_consumers
     retargeted at the ed9ef0c5 vendor (schema, hash verification,
     certified-history loading, turnover sidecar, PIT restrictions,
     restricted isolation, activation/rollback, unauthorized rejection)
  3. Agent 3 certified-history consumer re-run (PIT cutoff, quarantine,
     tamper -> BLOCKED)
  4. Agent 8 bundle_contract.validate_bundle on the emitted staging
     bundle payload (positive + tamper-negative)
  5. verified_turnover on the real certified turnover sidecar

Evidence: evidence/agent10_l5_c02_consumer_regression_2026-12-03.json
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
OUT = EVID / f"agent10_l5_c02_consumer_regression_{STAMP}.json"

MD = "jaljala044/Nepse-master-data"
SC = "jaljala044/nepse-elite-ai-scanner-pro"

A8_SHA = "ed9ef0c5983f4e41793c38fd4da330a6e99997e4"
A3_SHA = "34a8eab8b880e16e2faf843a7a17bda004490899"
A9_SHA = "c73ef4bcf496fe492d345b6ba004d6d073c3cf16"
A1_SHA = "95f25dee6ace89c27c72efdf56b0e5ebc57a32d6"
A7_SHA = "adbea8433c520f52560f4cbb0941e2942d008eee"

V8 = ROOT / "tests" / "vendor_agent8_ed9ef0c5" / "tools"
V3 = ROOT / "tests" / "vendor_agent3_c2695417" / \
    "canonical_history_consumer.py"

A8_FILES = [
    "bundle_contract.py", "canonical_release.py", "operator_sign.py",
    "owner_decision_package.py", "p150_public_source_capture.py",
    "p154_capture_attestation.py", "p156_admission_verification.py",
    "p166_admission_integration.py", "release_gate.py",
    "verified_turnover.py", "verify_turnover_corroboration.py",
    "verify_turnover_sidecar.py",
]
UPSTREAM = [
    (MD, A8_SHA, f"tools/{f}", V8 / f) for f in A8_FILES
] + [
    (SC, A3_SHA, "backend/app/canonical_history_consumer.py", V3),
]


def _ssl_ctx():
    import ssl
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def fetch(url: str) -> bytes:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "a10"})
        return urllib.request.urlopen(req, timeout=30,
                                      context=_ssl_ctx()).read()
    except Exception:
        r = subprocess.run(["curl", "-sfL", url], capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(f"fetch_failed:{url}")
        return r.stdout


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def step_byte_identity():
    rows = []
    ok = True
    for repo, sha, path, local in UPSTREAM:
        url = (f"https://raw.githubusercontent.com/{repo}/{sha}/{path}")
        try:
            remote = fetch(url)
            rsha, lsha = sha256(remote), sha256(local.read_bytes())
            match = rsha == lsha
            ok &= match
            rows.append({"repo": repo, "sha": sha, "path": path,
                         "local": str(local.relative_to(ROOT)),
                         "remote_sha256": rsha, "local_sha256": lsha,
                         "identical": match})
        except Exception as e:
            ok = False
            rows.append({"repo": repo, "sha": sha, "path": path,
                         "local": str(local.relative_to(ROOT)),
                         "error": str(e)[:200], "identical": False})
    return ok, rows


def _run(env_extra, *args):
    env = dict(os.environ)
    env.update(env_extra)
    return subprocess.run([sys.executable, *[str(a) for a in args]],
                          capture_output=True, text=True, env=env,
                          cwd=ROOT)


def step_pipeline():
    env = {"AGENT10_VENDOR8": str(V8),
           "AGENT10_L5_OUT":
               f"agent10_l5_c02_production_consumers_{STAMP}.json"}
    r = _run(env, ROOT / "tools" / "agent10_l5_production_consumers.py")
    out = EVID / f"agent10_l5_c02_production_consumers_{STAMP}.json"
    ok = r.returncode == 0 and out.exists()
    detail = None
    if out.exists():
        d = json.loads(out.read_text())
        detail = {"all_checks_pass": d.get("all_checks_pass"),
                  "checks": d.get("checks")}
        ok = ok and d.get("all_checks_pass") is True
    else:
        detail = {"stderr": r.stderr[-800:]}
    return ok, detail


def step_agent3():
    env = {"AGENT10_VENDOR8": str(V8),
           "AGENT10_L5_OUT":
               f"agent10_l5_c02_agent3_consumer_{STAMP}.json"}
    r = _run(env, ROOT / "tools" / "agent10_l5_agent3_consumer.py")
    out = EVID / f"agent10_l5_c02_agent3_consumer_{STAMP}.json"
    ok = r.returncode == 0 and out.exists()
    detail = None
    if out.exists():
        d = json.loads(out.read_text())
        detail = {"inspect_status": (d.get("inspect") or {}).get("status"),
                  "all_pass": d.get("all_pass", d.get("all_checks_pass"))}
        ok = ok and detail["inspect_status"] == "ADMITTED_FOR_RESEARCH"
    else:
        detail = {"stderr": r.stderr[-800:]}
    return ok, detail


def step_bundle_contract():
    """Run Agent 8 bundle_contract.validate_bundle on a real emitted
    staging bundle: assemble the generation payload + certification
    payload into one dir, validate positive, then tamper one byte."""
    sys.path.insert(0, str(V8))
    import bundle_contract  # noqa: E402
    work = Path(tempfile.mkdtemp(prefix="a10c02_"))
    emit = work / "emit"
    r = subprocess.run(
        [sys.executable, str(V8 / "canonical_release.py"), "--root",
         str(ROOT), "rehearsal", "--emit", str(emit)],
        capture_output=True, text=True)
    if r.returncode != 0:
        return False, {"error": "rehearsal_failed",
                       "stderr": r.stderr[-500:]}
    bundles = sorted(emit.glob("staging_bundle_*.json"))
    if not bundles:
        return False, {"error": "no_bundle_emitted"}
    bman = bundles[-1]
    bundle = json.loads(bman.read_text())
    synth_root = emit / "work"  # payload_roots are root-relative
    gen_src = synth_root / bundle["payload_roots"]["generation"]
    cert_src = synth_root / bundle["payload_roots"]["certification"]
    payload = work / "payload"
    # assemble flattened payload: generation tree + certification tree
    shutil.copytree(gen_src, payload)
    if cert_src.exists():
        for f in cert_src.rglob("*"):
            if f.is_file():
                rel = f.relative_to(cert_src)
                dest = payload / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dest)
    pos = bundle_contract.validate_bundle(bman, payload)
    # tamper: flip one payload byte and re-validate
    victim = None
    for f in bundle.get("files", []):
        rel = f.get("path")
        fp = payload / rel
        if fp.is_file() and rel.endswith(".csv"):
            victim = fp
            break
    neg = None
    if victim is not None:
        orig = victim.read_bytes()
        victim.write_bytes(orig[:-1] + bytes([orig[-1] ^ 0xFF]))
        neg = bundle_contract.validate_bundle(bman, payload)
        victim.write_bytes(orig)
    ok = (pos.get("ok") is True and neg is not None
          and neg.get("ok") is False)
    return ok, {
        "bundle": bman.name,
        "positive_ok": pos.get("ok"),
        "positive_errors": (pos.get("errors") or [])[:5],
        "tamper_rejected": (neg or {}).get("ok") is False,
        "tamper_errors": ((neg or {}).get("errors") or [])[:5],
    }


def step_turnover_sidecar():
    sidecar = EVID / "canonical_record_turnover_v_agent8_6ce240a7.csv"
    vt = V8 / "verified_turnover.py"
    # compute real sha and require exact match argument
    full = sha256(sidecar.read_bytes())
    r = subprocess.run(
        [sys.executable, str(vt), "--sidecar", str(sidecar),
         "--expected-sha256", full],
        capture_output=True, text=True)
    ok = r.returncode == 0
    # negative: wrong expected sha must fail
    bad = subprocess.run(
        [sys.executable, str(vt), "--sidecar", str(sidecar),
         "--expected-sha256", "0" * 64],
        capture_output=True, text=True)
    return ok and bad.returncode != 0, {
        "sidecar_sha256": full,
        "positive_rc": r.returncode,
        "wrong_sha_rejected": bad.returncode != 0,
    }


def main():
    report = {"artifact":
              f"agent10_l5_c02_consumer_regression_{STAMP}",
              "upstream_heads": {
                  "agent8_pr76": A8_SHA,
                  "agent3_pr564": A3_SHA,
                  "agent9_pr563": A9_SHA,
                  "agent1_pr75": A1_SHA,
                  "agent7_pr70": A7_SHA},
              "notes": {
                  "agent3": ("PR #564 head advanced c2695417 -> "
                             "34a8eab8; canonical_history_consumer.py "
                             "git blob sha UNCHANGED "
                             "(6deec032a0ad) — vendored copy still "
                             "byte-identical to current head"),
                  "agent9": ("scanner/PWA integration branch; no "
                             "correction-bundle consumer contract — "
                             "handoff artifact delivered under C05"),
                  "agent1": ("evidence/certification producer branch "
                             "— factual certification handoff C05"),
                  "agent7": ("chronology/identity evidence branch — "
                             "handoff C05")},
              "admitted_records": 0,
              "research_only": True}

    ok, rows = step_byte_identity()
    report["byte_identity"] = {"all_identical": ok, "files": rows}

    ok2, d2 = step_pipeline()
    report["pipeline_regression_ed9ef0c5"] = {"ok": ok2, **(d2 or {})}

    ok3, d3 = step_agent3()
    report["agent3_consumer_regression"] = {"ok": ok3, **(d3 or {})}

    ok4, d4 = step_bundle_contract()
    report["bundle_contract"] = {"ok": ok4, **(d4 or {})}

    ok5, d5 = step_turnover_sidecar()
    report["turnover_sidecar"] = {"ok": ok5, **(d5 or {})}

    report["all_checks_pass"] = all(
        [ok, ok2, ok3, ok4, ok5])
    OUT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: v.get("ok", v.get("all_identical"))
                      for k, v in report.items()
                      if isinstance(v, dict)}, indent=1))
    print("ALL:", report["all_checks_pass"])


if __name__ == "__main__":
    main()
