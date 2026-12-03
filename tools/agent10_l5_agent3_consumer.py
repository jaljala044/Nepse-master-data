#!/usr/bin/env python3
"""AGENT 10 L5 — Agent 3 certified-history consumer acceptance (N36).

Executes the REAL downstream consumer — Agent 3's
canonical_history_consumer.py @c2695417 (scanner PR #564 head,
vendored byte-identical under tests/vendor_agent3_c2695417/) —
against a bundle
produced by Agent 8's canonical_release @6ce240a7 `rehearsal --emit`
(synthetic verified fixtures; the eligible bundle carries
eligible_records=1).

Assembles a synthetic consumer root satisfying the bundle's
payload_roots, then verifies:

  * inspect_release_bundle -> ADMITTED_FOR_RESEARCH, 15 payload files
    hash-verified, gate approval authenticated
  * load_certified_ohlcv_bars -> exactly the ELIGIBLE record emitted;
    non-eligible row quarantined
  * point-in-time cutoff: bars before available_at excluded
  * tampered payload byte -> BLOCKED payload_sha256_mismatch
  * production_promotion_allowed stays False throughout

Evidence: evidence/agent10_l5_agent3_consumer_2026-12-03.json
Synthetic fixtures only — no real production data touched.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR8 = Path(os.environ.get(
    "AGENT10_VENDOR8",
    ROOT / "tests" / "vendor_agent8_6ce240a7" / "tools"))
CANON = VENDOR8 / "canonical_release.py"
CHC = Path(os.environ.get(
    "AGENT10_CHC",
    ROOT / "tests" / "vendor_agent3_c2695417" /
    "canonical_history_consumer.py"))
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
OUT = EVID / os.environ.get(
    "AGENT10_L5_OUT",
    f"agent10_l5_agent3_consumer_{STAMP}.json")


def _load_chc():
    spec = importlib.util.spec_from_file_location(
        "canonical_history_consumer", CHC)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    work = Path(tempfile.mkdtemp(prefix="a10l5c_"))
    emit = work / "emit"
    p = subprocess.run(
        [sys.executable, str(CANON), "--root", str(ROOT),
         "rehearsal", "--emit", str(emit)],
        capture_output=True, text=True)
    assert p.returncode == 0, p.stderr[-2000:]

    # locate the eligible bundle manifest + its generation snapshot
    manifests = sorted(emit.glob("staging_bundle_*_2026-01-05d.json"))
    assert manifests, "no eligible bundle emitted"
    bman = manifests[0]
    env = json.loads(bman.read_text())
    gen_id = env["generation_id"]
    snaps = list(emit.glob(f"generation_{gen_id}_eligible_a"))
    assert snaps, f"no generation snapshot for {gen_id}"

    # assemble consumer root per payload_roots contract
    cons = work / "consumer"
    (cons / "evidence").mkdir(parents=True)
    (cons / "releases" / "generations").mkdir(parents=True)
    shutil.copy2(bman, cons / "evidence" / bman.name)
    stem = bman.name[:-5]  # strip .json
    # the payload_roots.certification value is
    # evidence/bundle_payload_staging_bundle_<bid-suffix>; find the
    # matching emitted dir by manifest content hash dir name
    cert_rel = env["payload_roots"]["certification"]
    cert_dirname = Path(cert_rel).name
    # pick the emitted payload dir that actually contains THIS bundle's
    # certification ledger (stamp-suffixed filename from the manifest)
    ledger_name = Path(
        env["record_eligibility"]["certification_ledger"]).name
    cert_src = None
    for cand in emit.glob("bundle_payload_*"):
        if (cand / "certification" / ledger_name).is_file():
            cert_src = cand
            break
    assert cert_src, "certification payload dir not found"
    shutil.copytree(cert_src, cons / "evidence" / cert_dirname)
    shutil.copytree(snaps[0],
                    cons / "releases" / "generations" / gen_id)
    # authenticated approval + external keyring for the consumer's own
    # p166.v1 verification (L5 consumer verifies signatures itself)
    # The rehearsal deletes release_gate_approval.json after its
    # no-approval negative test, so reconstruct the SAME synthetic
    # p166.v1 approval (same keyring key, same request binding) with an
    # early decided_at so point-in-time cutoffs remain meaningful.
    reh_ev = emit / "work" / "evidence"
    keyring = emit / "work" / "keyring_syn.json"
    ring = json.loads(keyring.read_text())
    key_hex = ring["keys"][0]["key_hex"]
    kid = ring["keys"][0]["key_id"]
    req = json.loads((reh_ev / "release_gate_request_syn.json")
                     .read_text())
    spec = importlib.util.spec_from_file_location(
        "p154_l5c", VENDOR8 / "p154_capture_attestation.py")
    p154 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(p154)
    payload = {
        "decision": "APPROVED",
        "request_sha256": req["tier_report_sha256"],
        "methodology_version": "release_gate.v1",
        "reviewer": "SYNTHETIC_REVIEWER",
        "decided_at": "2014-12-30T00:00:00+00:00",
        "rationale": "synthetic rehearsal (reconstructed for consumer)",
    }
    appr_doc = {"kind": "release_gate_approval",
                "attestation": {
                    "attestation_version": "p166.v1",
                    "signer_key_id": kid,
                    "payload": payload,
                    "signature": p154.sign(
                        payload, bytes.fromhex(key_hex))}}
    appr_path = cons / "evidence" / "release_gate_approval.json"
    appr_path.write_text(json.dumps(appr_doc))
    cutoff = "2015-01-02T00:00:00+00:00"

    chc = _load_chc()
    verdict = chc.inspect_release_bundle(
        cons / "evidence" / bman.name, repo_root=cons,
        approval_path=appr_path,
        keyring_path=keyring, decision_cutoff=cutoff)
    bars = chc.load_certified_ohlcv_bars(
        cons / "evidence" / bman.name, repo_root=cons,
        approval_path=appr_path,
        keyring_path=keyring, decision_cutoff=cutoff)
    # PIT cutoff before available_at
    pit = chc.load_certified_ohlcv_bars(
        cons / "evidence" / bman.name, repo_root=cons,
        approval_path=appr_path,
        keyring_path=keyring,
        decision_cutoff="2014-12-31T00:00:00+00:00")
    # tamper one payload byte -> must reject
    victim = cons / "releases" / "generations" / gen_id / \
        "canonical" / "ohlcv_2015.csv"
    orig = victim.read_bytes()
    victim.write_bytes(orig + b"x")
    tampered = chc.inspect_release_bundle(
        cons / "evidence" / bman.name, repo_root=cons,
        approval_path=appr_path,
        keyring_path=keyring, decision_cutoff=cutoff)
    victim.write_bytes(orig)

    report = {
        "artifact": f"agent10_l5_agent3_consumer_{STAMP}",
        "producer": f"Agent8 canonical_release {VENDOR8.parent.name} "
                    "(vendored byte-identical)",
        "consumer": f"Agent3 canonical_history_consumer "
                    f"{CHC.parent.name} (vendored byte-identical)",
        "bundle": bman.name,
        "bundle_sha256": __import__("hashlib").sha256(
            bman.read_bytes()).hexdigest(),
        "consumer_root": str(cons),
        "inspect": verdict,
        "bars": {"status": bars.get("status"),
                 "bar_count": bars.get("bar_count"),
                 "quarantined_rows": bars.get("quarantined_rows"),
                 "production_promotion_allowed":
                     bars.get("production_promotion_allowed")},
        "pit_cutoff_before_available_at": {
            "status": pit.get("status"),
            "bar_count": pit.get("bar_count"),
            "quarantined_rows": pit.get("quarantined_rows")},
        "tamper": {"status": tampered.get("status"),
                   "reasons": tampered.get("reasons")},
        "checks": {
            "bundle_admitted_for_research":
                verdict.get("status") == "ADMITTED_FOR_RESEARCH",
            "payload_files_verified":
                verdict.get("verified_payload_files") == 15,
            "gate_authenticated":
                verdict.get("gate_approval_authenticated") is True,
            "eligible_bar_emitted":
                bars.get("bar_count") == 1,
            "noneligible_quarantined":
                bars.get("quarantined_rows") == 1,
            "no_production_promotion":
                bars.get("production_promotion_allowed") is False,
            "pit_cutoff_excludes":
                pit.get("bar_count") == 0,
            "tamper_rejected":
                tampered.get("status") == "BLOCKED",
        },
        "admitted_records_real_repo": 0,
        "research_only": True,
        "note": ("synthetic rehearsal fixtures only; no real "
                 "production data activated"),
    }
    report["all_checks_pass"] = all(report["checks"].values())
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report["checks"], indent=1))
    print("all:", report["all_checks_pass"])


if __name__ == "__main__":
    main()
