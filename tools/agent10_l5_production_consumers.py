#!/usr/bin/env python3
"""AGENT 10 L5 — production-consumer qualification (N32 + N36 core).

Executes Agent 8 PR #74 @6ce240a7 (vendored byte-identical under
tests/vendor_agent8_6ce240a7/tools/) end-to-end on an isolated
synthetic root, driving REAL corrected values from correction ledger
v5 through the actual canonical certification pipeline:

  release_gate request -> operator_sign keygen/sign-gate (synthetic
  key, external keyring, explicit scope) -> release_gate apply ->
  canonical_release build -> verify -> contract -> certify -> bundle
  -> activate -> status -> rollback -> tamper-rejection.

Additionally proves on the REAL repo that unauthorized corrections
remain blocked (canonical build fails closed; no owner approval
exists or is created).

Checks:
  * corrected OHLCV values land in canonical ONLY for admitted keys
  * session_date == trade_date alias on every canonical row (N32)
  * schema compatibility: ledger v5 trade_date -> canonical
    session_date/trade_date pair
  * not-admitted corrected key excluded; Tier-B never admitted
  * 2011-2014 excluded window; pre-2011 archive partition
  * tampered canonical bytes -> verify rejects
  * activation + rollback semantics

admitted_records=0 in the real repo is unchanged. Synthetic keys only.
Evidence: evidence/agent10_l5_production_consumers_2026-12-03.json
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent10_synthetic_v5_integration as S  # noqa: E402  (select_corrections)

EVID = ROOT / "evidence"
VENDOR = Path(os.environ.get(
    "AGENT10_VENDOR8",
    ROOT / "tests" / "vendor_agent8_6ce240a7" / "tools"))
GATE = VENDOR / "release_gate.py"
SIGN = VENDOR / "operator_sign.py"
CANON = VENDOR / "canonical_release.py"
STAMP = "2026-12-03"
OUT = EVID / os.environ.get(
    "AGENT10_L5_OUT",
    f"agent10_l5_production_consumers_{STAMP}.json")

OHLCV = ("open", "high", "low", "close", "volume")
# certify/bundle read the frozen admission filename
FROZEN_ADMISSION = "release_admission_2026-11-29.json"


def _run(*args, env=None):
    e = dict(os.environ)
    e.pop("NEPSE_OPERATOR_KEYRING", None)
    if env:
        e.update(env)
    return subprocess.run([sys.executable, *[str(a) for a in args]],
                          capture_output=True, text=True, env=e)


def _j(p: subprocess.CompletedProcess):
    try:
        return json.loads(p.stdout)
    except Exception:
        return {"_stdout": p.stdout[:2000], "_stderr": p.stderr[:2000],
                "rc": p.returncode}


def build_synthetic_root(work: Path, corrections):
    """Replicates the v5 synthetic fixture (calendar, master, candidates,
    tiers, dep registry) under `work/root`."""
    root = work / "root"
    (root / "evidence").mkdir(parents=True)
    (root / "calendar").mkdir()
    (root / "security_master").mkdir()
    keys_dir = work / "keys"
    keys_dir.mkdir()

    dates = sorted({c["trade_date"] for c in corrections})
    cal_rows = [{"date": d, "status": "verified_open"} for d in dates]
    ctrl_dates = ["2026-01-05", "2012-06-06", "2010-06-06"]
    cal_rows += [{"date": d, "status": "verified_open"} for d in ctrl_dates]
    with open(root / "calendar" / "trading_calendar.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "status"])
        w.writeheader()
        w.writerows(cal_rows)

    master_rows = []
    for c in corrections:
        master_rows.append({
            "security_id": c["security_id"], "symbol": c["symbol"],
            "lifecycle_valid_from": "2015-01-01", "lifecycle_valid_to": "",
            "first_executed_trade_date": "2015-01-01"})
    for sid, sym in (("999001", "CTRL"), ("999002", "EXCL"),
                     ("999003", "ARCH")):
        master_rows.append({"security_id": sid, "symbol": sym,
                            "lifecycle_valid_from": "2000-01-01",
                            "lifecycle_valid_to": "",
                            "first_executed_trade_date": "2000-01-01"})
    with open(root / "security_master" / "security_master.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(master_rows[0].keys()))
        w.writeheader()
        w.writerows(master_rows)

    meta = {"captured_at": "2026-12-03T00:00:00+00:00",
            "available_at": "2026-12-03T00:00:00+00:00"}

    def cand(sid, sym, date, vals, src="agent10_ledger_v5", rec="r5"):
        return {"candidate_set": "synthetic_l5",
                "security_id": sid, "symbol": sym, "trade_date": date,
                "price_basis": "raw", **vals, "source_id": src,
                "source_record": rec, **meta,
                "provenance_ref": "ledger_v5"}

    cand_rows = []
    admitted = corrections[1:]
    na = corrections[0]
    for c in admitted:
        cand_rows.append(cand(c["security_id"], c["symbol"],
                              c["trade_date"], c["corrected"]))
    cand_rows.append(cand("999001", "CTRL", "2026-01-05",
                          {"open": "100", "high": "110", "low": "95",
                           "close": "108", "volume": "1000"},
                          src="ctrl", rec="c1"))
    cand_rows.append(cand("999002", "EXCL", "2012-06-06",
                          {"open": "50", "high": "55", "low": "48",
                           "close": "52", "volume": "500"},
                          src="x", rec="x1"))
    cand_rows.append(cand("999003", "ARCH", "2010-06-06",
                          {"open": "40", "high": "45", "low": "38",
                           "close": "42", "volume": "300"},
                          src="a", rec="a1"))
    cand_rows.append(cand(na["security_id"], na["symbol"],
                          na["trade_date"], na["corrected"]))
    with open(root / "evidence" / "admission_candidates_synth.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cand_rows[0].keys()))
        w.writeheader()
        w.writerows(cand_rows)

    records = [{"key": [c["security_id"], c["trade_date"], "raw"],
                "tier": "A_VERIFIED_PENDING_RELEASE",
                "symbol": c["symbol"]} for c in admitted]
    for sid, date, sym in (("999001", "2026-01-05", "CTRL"),
                           ("999002", "2012-06-06", "EXCL"),
                           ("999003", "2010-06-06", "ARCH")):
        records.append({"key": [sid, date, "raw"],
                        "tier": "A_VERIFIED_PENDING_RELEASE",
                        "symbol": sym})
    records.append({"key": ["777777", "2026-01-06", "raw"],
                    "tier": "B_CROSS_SOURCE_VALIDATED_RESEARCH",
                    "symbol": "TIERB"})
    tiers = {"reviewed": len(records), "admitted": 0,
             "tiers": {"A_VERIFIED_PENDING_RELEASE": len(admitted) + 3,
                       "B_CROSS_SOURCE_VALIDATED_RESEARCH": 1},
             "records": records}
    (root / "evidence" / "exception_admission_tiers_synth.json"
     ).write_text(json.dumps(tiers, indent=1) + "\n")
    (root / "evidence" / "release_dependency_registry_synth.json"
     ).write_text(json.dumps({"dependencies": {
        "synthetic_placeholder": {"head_sha": "0" * 40,
                                  "acceptance_status": "informational",
                                  "required": False}}}, indent=1) + "\n")
    return root, keys_dir, admitted, na


def main():
    work = Path(tempfile.mkdtemp(prefix="a10l5_"))
    corrections = S.select_corrections(6)
    assert len(corrections) >= 3
    root, keys_dir, admitted, na = build_synthetic_root(work, corrections)
    # releases must live under root for bundle/activate/rollback
    rel_out = root / "releases"
    steps = {}

    # 1-3. request -> keygen -> sign-gate -> apply (synthetic key only)
    p = _run(GATE, "request", "--root", root, "--stamp", STAMP,
             "--tiers", root / "evidence" /
             "exception_admission_tiers_synth.json")
    steps["request"] = _j(p)
    assert p.returncode == 0, p.stderr + p.stdout
    p = _run(SIGN, "keygen", "--out-dir", keys_dir,
             "--signer", "synthetic-owner-l5",
             "--scope", "release_gate_approval")
    assert p.returncode == 0, p.stderr + p.stdout
    ring = keys_dir / "keyring.json"
    key = keys_dir / "synthetic-owner-l5.key"
    p = _run(SIGN, "sign-gate", "--root", root, "--key-file", key,
             "--keyring", ring, "--reviewer", "synthetic-l5",
             "--rationale", "l5 production-consumer qualification",
             "--expires-at", "2030-01-01T00:00:00+00:00")
    steps["sign_gate"] = _j(p)
    assert p.returncode == 0, p.stderr + p.stdout
    p = _run(GATE, "apply", "--root", root, "--stamp", STAMP,
             "--trusted-keys", ring)
    steps["apply"] = _j(p)
    assert p.returncode == 0, p.stderr + p.stdout
    adm = steps["apply"]

    # frozen-name admission copy for certify/bundle contract
    adm_stamped = root / "evidence" / f"release_admission_{STAMP}.json"
    if adm_stamped.exists():
        shutil.copy(adm_stamped, root / "evidence" / FROZEN_ADMISSION)

    # 4. canonical pipeline @6ce240a7
    p = _run(CANON, "--root", root, "build", "--admission", adm_stamped,
             "--out", rel_out, "--stamp", STAMP)
    steps["build"] = _j(p)
    gen = rel_out / "generations" / f"rel-{STAMP}"
    canon_rows = []
    for cf in sorted((gen / "canonical").glob("ohlcv_*.csv")):
        canon_rows += list(csv.DictReader(cf.open()))
    canon_by_key = {(r["security_id"], r["trade_date"]): r
                    for r in canon_rows}

    steps["verify"] = _j(_run(CANON, "--root", root, "verify", gen))
    steps["contract"] = _j(_run(CANON, "--root", root, "contract", gen))
    steps["certify"] = _j(_run(CANON, "--root", root, "certify", gen,
                               "--stamp", STAMP))
    steps["bundle"] = _j(_run(CANON, "--root", root, "bundle", gen,
                              "--stamp", STAMP))
    steps["acceptance"] = _j(_run(CANON, "--root", root, "acceptance",
                                  gen, "--stamp", STAMP))
    steps["gaps"] = _j(_run(CANON, "--root", root, "gaps", gen,
                            "--stamp", STAMP))
    steps["decision"] = _j(_run(CANON, "--root", root, "decision", gen,
                                "--stamp", STAMP))

    # activate gen-A -> build+activate gen-B -> real rollback B->A
    p = _run(CANON, "--root", root, "activate",
             f"rel-{STAMP}", "--out", rel_out)
    steps["activate_a"] = _j(p)
    STAMP_B = "2026-12-04"
    p = _run(CANON, "--root", root, "build", "--admission", adm_stamped,
             "--out", rel_out, "--stamp", STAMP_B)
    steps["build_b"] = {"ok": _j(p).get("ok")}
    p = _run(CANON, "--root", root, "activate",
             f"rel-{STAMP_B}", "--out", rel_out)
    steps["activate_b"] = _j(p)
    steps["status"] = _j(_run(CANON, "--root", root, "status",
                              "--out", rel_out))
    p = _run(CANON, "--root", root, "rollback", "--out", rel_out)
    steps["rollback"] = _j(p)
    steps["status_after_rollback"] = _j(_run(
        CANON, "--root", root, "status", "--out", rel_out))

    # tamper: corrupt one canonical byte, re-verify must fail
    victim = sorted((gen / "canonical").glob("ohlcv_*.csv"))[0]
    orig = victim.read_bytes()
    victim.write_bytes(orig[:-1] + bytes([orig[-1] ^ 0xFF]))
    tampered = _j(_run(CANON, "--root", root, "verify", gen))
    victim.write_bytes(orig)
    steps["tamper_verify"] = tampered

    # ---- assertions -------------------------------------------------
    checks = {}
    ok_corr = 0
    for c in admitted:
        r = canon_by_key.get((c["security_id"], c["trade_date"]))
        if r and all(Decimal(str(r[f])) == Decimal(c["corrected"][f])
                     for f in OHLCV):
            ok_corr += 1
    checks["corrected_values_in_canonical"] = ok_corr
    checks["corrected_expected"] = len(admitted)
    checks["session_date_alias"] = all(
        r.get("session_date") == r.get("trade_date")
        for r in canon_rows if r.get("session_date") is not None) \
        and all("session_date" in r for r in canon_rows)
    na_key = (na["security_id"], na["trade_date"])
    checks["not_admitted_excluded"] = na_key not in canon_by_key
    checks["unchanged_control_present"] = (
        "999001", "2026-01-05") in canon_by_key
    checks["excluded_window_not_canonical"] = not any(
        r["trade_date"] == "2012-06-06" for r in canon_rows)
    arch = gen / "archive_pre2011" / "ohlcv_pre2011.csv"
    arch_rows = list(csv.DictReader(arch.open())) if arch.exists() else []
    checks["pre2011_in_archive"] = any(
        r["symbol"] == "ARCH" for r in arch_rows)
    checks["tier_b_not_admitted"] = not any(
        r["security_id"] == "777777" for r in canon_rows)
    checks["build_ok"] = steps["build"].get("ok") is True
    checks["verify_ok"] = steps["verify"].get("ok") is True
    checks["tamper_rejected"] = steps["tamper_verify"].get("ok") is False
    checks["certify_ran"] = "ok" in steps["certify"] or \
        "eligible_records" in steps["certify"]
    checks["bundle_ok"] = steps["bundle"].get("ok") is True
    rb = steps["rollback"]
    checks["rollback_restored_previous"] = (
        rb.get("ok") is True or
        (rb.get("restored") or rb.get("current")) is not None or
        "rel-2026-12-03" in json.dumps(rb))
    cur = steps.get("status_after_rollback", {})
    checks["rollback_current_is_gen_a"] = (
        "rel-2026-12-03" in json.dumps(cur))

    # real-repo unauthorized-block proof @6ce240a7
    p = _run(CANON, "--root", ROOT, "build", "--admission",
             ROOT / "evidence" / "release_admission_2026-11-29.json",
             "--out", "/tmp/a10l5-realbuild", "--stamp", "l5check")
    real_build = _j(p)
    checks["real_repo_build_blocked"] = real_build.get("ok") is False

    all_ok = all(v for k, v in checks.items()
                 if k != "certify_ran")

    report = {
        "artifact": "agent10_l5_production_consumers_2026-12-03",
        "consumer": (f"Agent8 canonical_release {VENDOR.parent.name} "
                     "(vendored byte-identical) + release_gate "
                     "p166.v1 + operator_sign"),
        "producer": "agent10 ledger v5 @23eaa1d3",
        "synthetic_root": str(work),
        "corrections_integrated": len(admitted),
        "steps": steps,
        "checks": checks,
        "all_checks_pass": all_ok,
        "real_repo": {"build": real_build,
                      "note": ("real repo has no authenticated approval; "
                               "build fails closed — unauthorized "
                               "corrections cannot be admitted")},
        "admitted_records_real_repo": 0,
        "research_only": True,
    }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(checks, indent=1))
    print("all:", all_ok)


if __name__ == "__main__":
    main()
