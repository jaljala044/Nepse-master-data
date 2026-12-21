#!/usr/bin/env python3
"""AGENT 10 — synthetic authenticated consumer integration (N30).

Executes Agent 8's REAL pipeline (@7291ce41, vendored snapshot
already proven byte-identical) end-to-end in an isolated synthetic
root, using REAL corrected values from correction ledger v5:

  release_gate request -> operator_sign keygen/sign-gate (synthetic
  key, external keyring) -> release_gate apply ->
  canonical_release build/verify -> assert corrected OHLCV lands in
  canonical output ONLY for admitted intended keys.

Controls prove scope isolation:
  * unchanged admitted record passes through untouched
  * 2011-2014 record -> excluded_window (never canonical)
  * pre-2011 record  -> archive_pre2011 partition
  * non-admitted corrected key -> not_admitted (never canonical)

No production approval is created or implied; admitted_records=0 in
the real repo is unchanged. Evidence:
evidence/agent10_v5_synthetic_integration_2026-12-03.json
"""
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent10_downstream_consumer_v3 as C  # noqa: E402
import agent10_integrity_audit as A  # noqa: E402

EVID = ROOT / "evidence"
VENDOR = ROOT / "tests" / "vendor_agent8_ce766ce1" / "tools"
GATE = VENDOR / "release_gate.py"
SIGN = VENDOR / "operator_sign.py"
CANON = ROOT / "tools" / "agent10_canonical_release_7291.py"
STAMP = "2026-12-03"
OUT = EVID / f"agent10_v5_synthetic_integration_{STAMP}.json"

OHLCV = ("open", "high", "low", "close", "volume")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _run(*args, env=None):
    e = dict(__import__("os").environ)
    e.pop("NEPSE_OPERATOR_KEYRING", None)
    if env:
        e.update(env)
    return subprocess.run([sys.executable, *[str(a) for a in args]],
                          capture_output=True, text=True, env=e)


def raw_ohlcv(feed, symbol, date):
    """Full OHLCV from the raw staging artifact (incl. volume)."""
    if feed == "sharesansar_history":
        p = ROOT / "data/staging/sharesansar_history" / f"{symbol}.json"
        if not p.exists():
            return None
        doc = json.loads(p.read_text())
        idx = {c: i for i, c in enumerate(doc["cols"])}
        for row in doc["rows"]:
            if row[idx["d"]] == date:
                return {"open": row[idx["o"]], "high": row[idx["h"]],
                        "low": row[idx["l"]], "close": row[idx["c"]],
                        "volume": row[idx["vol"]]}
    if feed == "chukul_history":
        p = ROOT / "data/staging/chukul_historydata" / f"{symbol}.json"
        if not p.exists():
            return None
        doc = json.loads(p.read_text())
        from datetime import datetime, timedelta, timezone
        for i in range(len(doc["t"])):
            dd = (datetime.fromtimestamp(doc["t"][i], tz=timezone.utc)
                  + timedelta(days=1)).date().isoformat()
            if dd == date:
                return {"open": doc["o"][i], "high": doc["h"][i],
                        "low": doc["l"][i], "close": doc["c"][i],
                        "volume": doc.get("vol", [None] * len(doc["t"]))[i]}
    return None


def select_corrections(n=6):
    """Pick staged correction keys whose ORIGINAL raw feed carries real
    volume, dates VERIFIED_OPEN and >=2015."""
    rows = list(csv.DictReader(
        (EVID / "agent10_correction_request_ledger_v5_2026-12-03.csv")
        .open()))
    candles = C.original_candles()
    disp, _, _ = C.evaluate(rows, candles)
    by = defaultdict(dict)
    feeds = {}
    for r in rows:
        k = (r["symbol"], r["trade_date"], r["affected_field"])
        if disp[k] != "STAGED_PENDING_APPROVAL":
            continue
        if r["affected_field"] not in OHLCV:
            continue
        sym, date = r["symbol"], r["trade_date"]
        if date < "2015-01-01" or \
                r["calendar_status"] not in C.VERIFIED:
            continue
        feed = C._orig_feed(r) or "exception_ledger"
        feeds[(sym, date)] = feed
        by[(sym, date)][r["affected_field"]] = r["proposed_value"]
    picked = []
    seen_sym = set()
    for (sym, date), props in sorted(by.items()):
        feed = feeds[(sym, date)]
        if feed == "exception_ledger":
            continue  # no volume in raw feed
        base = raw_ohlcv(feed, sym, date)
        if base is None or base.get("volume") in (None, ""):
            continue
        c = dict(base)
        for f, v in props.items():
            c[f] = C._num(v)
        o, h, l, cl = (c.get(f) for f in ("open", "high", "low", "close"))
        if None in (o, h, l, cl):
            continue
        if h < l or h > max(o, cl) or l > min(o, cl):
            continue
        sid = next(r["security_id"] for r in rows
                   if r["symbol"] == sym and r["trade_date"] == date)
        picked.append({
            "security_id": sid, "symbol": sym, "trade_date": date,
            "feed": feed, "fields": sorted(props),
            "corrected": {f: str(c[f]) for f in OHLCV},
        })
        seen_sym.add(sym)
        if len(picked) >= n:
            break
    return picked


def main():
    work = Path(tempfile.mkdtemp(prefix="a10v5int_"))
    root = work / "root"
    (root / "evidence").mkdir(parents=True)
    (root / "calendar").mkdir()
    (root / "security_master").mkdir()
    keys_dir = work / "keys"
    keys_dir.mkdir()

    corrections = select_corrections(6)
    assert len(corrections) >= 3, "not enough staged corrections"

    # controls: unchanged admitted record, excluded-window, pre-2011,
    # and a corrected-but-NOT-admitted key
    dates = sorted({c["trade_date"] for c in corrections})
    cal_rows = [{"date": d, "status": "verified_open"} for d in dates]
    # add control dates
    ctrl = {
        "unchanged": {"security_id": "999001", "symbol": "CTRL",
                      "trade_date": "2026-01-05"},
        "excluded": {"security_id": "999002", "symbol": "EXCL",
                     "trade_date": "2012-06-06"},
        "archive": {"security_id": "999003", "symbol": "ARCH",
                    "trade_date": "2010-06-06"},
        "not_admitted": dict(corrections[0], admitted=False),
    }
    for k in ("unchanged", "excluded", "archive"):
        cal_rows.append({"date": ctrl[k]["trade_date"],
                         "status": "verified_open"})
    with open(root / "calendar" / "trading_calendar.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "status"])
        w.writeheader()
        w.writerows(cal_rows)

    master_rows = []
    for c in corrections:
        master_rows.append({"security_id": c["security_id"],
                            "symbol": c["symbol"],
                            "lifecycle_valid_from": "2015-01-01",
                            "lifecycle_valid_to": "",
                            "first_executed_trade_date": "2015-01-01"})
    for k in ("unchanged", "excluded", "archive"):
        master_rows.append({"security_id": ctrl[k]["security_id"],
                            "symbol": ctrl[k]["symbol"],
                            "lifecycle_valid_from": "2000-01-01",
                            "lifecycle_valid_to": "",
                            "first_executed_trade_date": "2000-01-01"})
    with open(root / "security_master" / "security_master.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(master_rows[0].keys()))
        w.writeheader()
        w.writerows(master_rows)

    # candidate rows: corrected values for admitted keys; unchanged
    # control uses same (uncorrected) values; excluded/archive rows
    # carry plausible OHLCV
    cand_rows = []
    # corrections[0] stays candidate-present but NOT tier-admitted
    admitted = [c for c in corrections[1:]]
    na_cand = corrections[0]
    for c in admitted:
        cand_rows.append({
            "candidate_set": "synthetic_v5", "security_id": c["security_id"],
            "symbol": c["symbol"], "trade_date": c["trade_date"],
            "price_basis": "raw", **c["corrected"],
            "source_id": "agent10_ledger_v5", "source_record": "r5",
            "captured_at": "2026-12-03T00:00:00+00:00",
            "available_at": "2026-12-03T00:00:00+00:00",
            "provenance_ref": "ledger_v5"})
    # unchanged control
    cand_rows.append({
        "candidate_set": "synthetic_v5", "security_id": "999001",
        "symbol": "CTRL", "trade_date": "2026-01-05", "price_basis": "raw",
        "open": "100", "high": "110", "low": "95", "close": "108",
        "volume": "1000", "source_id": "ctrl", "source_record": "c1",
        "captured_at": "2026-12-03T00:00:00+00:00",
        "available_at": "2026-12-03T00:00:00+00:00",
        "provenance_ref": "ctrl"})
    # excluded window + archive + not-admitted corrected key
    cand_rows.append({
        "candidate_set": "synthetic_v5", "security_id": "999002",
        "symbol": "EXCL", "trade_date": "2012-06-06", "price_basis": "raw",
        "open": "50", "high": "55", "low": "48", "close": "52",
        "volume": "500", "source_id": "x", "source_record": "x1",
        "captured_at": "2026-12-03T00:00:00+00:00",
        "available_at": "2026-12-03T00:00:00+00:00",
        "provenance_ref": "x"})
    cand_rows.append({
        "candidate_set": "synthetic_v5", "security_id": "999003",
        "symbol": "ARCH", "trade_date": "2010-06-06", "price_basis": "raw",
        "open": "40", "high": "45", "low": "38", "close": "42",
        "volume": "300", "source_id": "a", "source_record": "a1",
        "captured_at": "2026-12-03T00:00:00+00:00",
        "available_at": "2026-12-03T00:00:00+00:00",
        "provenance_ref": "a"})
    na = ctrl["not_admitted"]
    cand_rows.append({
        "candidate_set": "synthetic_v5", "security_id": na["security_id"],
        "symbol": na["symbol"], "trade_date": na["trade_date"],
        "price_basis": "raw", **na["corrected"],
        "source_id": "agent10_ledger_v5", "source_record": "r5",
        "captured_at": "2026-12-03T00:00:00+00:00",
        "available_at": "2026-12-03T00:00:00+00:00",
        "provenance_ref": "ledger_v5"})
    with open(root / "evidence" / "admission_candidates_synth.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cand_rows[0].keys()))
        w.writeheader()
        w.writerows(cand_rows)

    # tier report: admitted keys = corrections minus not_admitted + ctrl
    records = [{"key": [c["security_id"], c["trade_date"], "raw"],
                "tier": "A_VERIFIED_PENDING_RELEASE",
                "symbol": c["symbol"]} for c in admitted]
    records.append({"key": ["999001", "2026-01-05", "raw"],
                    "tier": "A_VERIFIED_PENDING_RELEASE",
                    "symbol": "CTRL"})
    records.append({"key": ["999002", "2012-06-06", "raw"],
                    "tier": "A_VERIFIED_PENDING_RELEASE",
                    "symbol": "EXCL"})
    records.append({"key": ["999003", "2010-06-06", "raw"],
                    "tier": "A_VERIFIED_PENDING_RELEASE",
                    "symbol": "ARCH"})
    # a tier-B record that must never admit
    records.append({"key": ["777777", "2026-01-06", "raw"],
                    "tier": "B_CROSS_SOURCE_VALIDATED_RESEARCH",
                    "symbol": "TIERB"})
    tiers = {"reviewed": len(records), "admitted": 0,
             "tiers": {"A_VERIFIED_PENDING_RELEASE": len(admitted) + 3,
                       "B_CROSS_SOURCE_VALIDATED_RESEARCH": 1},
             "records": records}
    (root / "evidence" / "exception_admission_tiers_synth.json"
     ).write_text(json.dumps(tiers, indent=1) + "\n")
    # minimal dependency registry (one informational dep; required
    # deps are a production concern, not part of this synthetic scope)
    (root / "evidence" / "release_dependency_registry_synth.json"
     ).write_text(json.dumps({"dependencies": {
        "synthetic_placeholder": {
            "head_sha": "0" * 40,
            "acceptance_status": "informational",
            "required": False}}}, indent=1) + "\n")

    # 1. request
    p = _run(GATE, "request", "--root", root, "--stamp", STAMP,
             "--tiers", root / "evidence" /
             "exception_admission_tiers_synth.json")
    assert p.returncode == 0, p.stderr + p.stdout
    # 2. keygen + sign-gate (synthetic)
    p = _run(SIGN, "keygen", "--out-dir", keys_dir,
             "--signer", "synthetic-owner",
             "--scope", "release_gate_approval")
    assert p.returncode == 0, p.stderr + p.stdout
    ring = keys_dir / "keyring.json"
    key = keys_dir / "synthetic-owner.key"
    future = "2030-01-01T00:00:00+00:00"
    p = _run(SIGN, "sign-gate", "--root", root, "--key-file", key,
             "--keyring", ring, "--reviewer", "synthetic",
             "--rationale", "synthetic v5 integration",
             "--expires-at", future)
    assert p.returncode == 0, p.stderr + p.stdout
    # 3. apply
    p = _run(GATE, "apply", "--root", root, "--stamp", STAMP,
             "--trusted-keys", ring)
    assert p.returncode == 0, p.stderr + p.stdout
    adm = json.loads(p.stdout)
    # 4. canonical build + verify
    rel_out = work / "releases"
    p = _run(CANON, "--root", root, "build", "--admission",
             root / "evidence" / f"release_admission_{STAMP}.json",
             "--out", rel_out, "--stamp", STAMP)
    build = json.loads(p.stdout)
    gen = rel_out / "generations" / f"rel-{STAMP}"
    verify = _run(CANON, "--root", root, "verify", gen)
    ver = json.loads(verify.stdout)

    # assertions on canonical output
    canon_rows = []
    for cf in sorted((gen / "canonical").glob("ohlcv_*.csv")):
        canon_rows += list(csv.DictReader(cf.open()))
    canon_keys = {(r["security_id"], r["trade_date"]): r
                  for r in canon_rows}
    checks = {}
    ok_corr = 0
    for c in admitted:
        r = canon_keys.get((c["security_id"], c["trade_date"]))
        if r and all(Decimal(str(r[f])) == Decimal(c["corrected"][f])
                     for f in OHLCV):
            ok_corr += 1
    checks["corrected_values_in_canonical"] = ok_corr
    checks["corrected_expected"] = len(admitted)
    na_key = (ctrl["not_admitted"]["security_id"],
              ctrl["not_admitted"]["trade_date"])
    checks["not_admitted_excluded"] = na_key not in canon_keys
    checks["unchanged_control_present"] = (
        "999001", "2026-01-05") in canon_keys
    excl_in_canon = any(r["trade_date"] == "2012-06-06"
                        for r in canon_rows)
    canon_by_key = {(r["security_id"], r["trade_date"]): r
                    for r in canon_rows}
    arch = rel_out / "generations" / f"rel-{STAMP}" / \
        "archive_pre2011" / "ohlcv_pre2011.csv"
    arch_rows = list(csv.DictReader(arch.open())) if arch.exists() else []
    checks["excluded_window_not_canonical"] = not excl_in_canon
    checks["pre2011_in_archive"] = any(
        r["symbol"] == "ARCH" for r in arch_rows)
    checks["tier_b_not_admitted"] = not any(
        r["security_id"] == "777777" for r in canon_rows)

    report = {
        "artifact": f"agent10_v5_synthetic_integration_{STAMP}",
        "consumer": "Agent8 canonical_release @7291ce41 + release_gate "
                    "p166.v1 (vendored byte-identical)",
        "synthetic_root": str(work),
        "corrections_integrated": len(admitted),
        "correction_keys": [{"symbol": c["symbol"],
                             "date": c["trade_date"],
                             "fields": c["fields"]}
                            for c in admitted],
        "gate": {"admitted": adm.get("admitted"),
                 "release_state": adm.get("release_state")},
        "build": {"ok": build.get("ok"),
                  "errors": build.get("errors"),
                  "counts": build.get("counts")},
        "verify": {"ok": ver.get("ok"), "errors": ver.get("errors")},
        "checks": checks,
        "all_checks_pass": all([
            ok_corr == len(admitted),
            checks["not_admitted_excluded"],
            checks["unchanged_control_present"],
            checks["excluded_window_not_canonical"],
            checks["pre2011_in_archive"],
            checks["tier_b_not_admitted"]]),
        "admitted_records_real_repo": 0,
        "note": ("synthetic authorization only; no production approval; "
                 "real repo admitted_records remains 0"),
        "research_only": True,
    }
    OUT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report["checks"], indent=1))
    print("gate admitted:", adm.get("admitted"),
          "| build ok:", build.get("ok"),
          "| all:", report["all_checks_pass"])


if __name__ == "__main__":
    main()
