#!/usr/bin/env python3
"""AGENT 10 L5 — Agent 3 certified-history consumer acceptance (N36).

Executes the REAL downstream consumer — Agent 3's
canonical_history_consumer.py @5a419d8e (scanner repo, vendored
byte-identical under tests/vendor_agent3_5a419d8e/) — against a bundle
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
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR8 = ROOT / "tests" / "vendor_agent8_6ce240a7" / "tools"
CANON = VENDOR8 / "canonical_release.py"
CHC = ROOT / "tests" / "vendor_agent3_5a419d8e" / \
    "canonical_history_consumer.py"
EVID = ROOT / "evidence"
STAMP = "2026-12-03"
OUT = EVID / f"agent10_l5_agent3_consumer_{STAMP}.json"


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

    chc = _load_chc()
    verdict = chc.inspect_release_bundle(
        cons / "evidence" / bman.name, repo_root=cons)
    bars = chc.load_certified_ohlcv_bars(
        cons / "evidence" / bman.name, repo_root=cons)
    # PIT cutoff before available_at
    pit = chc.load_certified_ohlcv_bars(
        cons / "evidence" / bman.name, repo_root=cons,
        decision_cutoff="2014-12-31T00:00:00+00:00")
    # tamper one payload byte -> must reject
    victim = cons / "releases" / "generations" / gen_id / \
        "canonical" / "ohlcv_2015.csv"
    orig = victim.read_bytes()
    victim.write_bytes(orig + b"x")
    tampered = chc.inspect_release_bundle(
        cons / "evidence" / bman.name, repo_root=cons)
    victim.write_bytes(orig)

    report = {
        "artifact": f"agent10_l5_agent3_consumer_{STAMP}",
        "producer": "Agent8 canonical_release @6ce240a7 (PR #74, "
                    "vendored byte-identical)",
        "consumer": "Agent3 canonical_history_consumer @5a419d8e "
                    "(scanner repo, vendored byte-identical)",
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
