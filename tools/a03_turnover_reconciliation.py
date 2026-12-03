#!/usr/bin/env python3
"""A03 — Agent-8 turnover reconciliation against ORIGINAL source bytes.

  1. Binds the EXACT canonical_record_turnover_v.csv version:
     agent8 repo blob + commit + full sha256.
  2. For every one of the 8,947 P341 corroboration rows, independently
     re-derives turnover from the ORIGINAL raw NEPSE payload bytes
     (raw/nepse_official_today_price/<date>.json, totalTradedValue)
     and requires Decimal-exact agreement with BOTH the Agent-8
     sidecar value AND the official candidate value, plus the
     declared evidence sha256 == actual payload sha256.
     Agreement inside one export is NOT accepted as corroboration —
     the source bytes are the authority.
  3. Re-runs the P340 odd-lot adjudication to reproduce the
     2,152 / 33 / 119 discrepancy counts.

Research-only: admitted_records=0.
"""
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STG = Path(os.environ.get("NEPSE_STAGING_ROOT",
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/"
    "data/staging/continuous_ingest")) if False else Path(
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/"
    "data/staging/continuous_ingest")
A8 = Path("/Users/mac/Desktop/Nepse Elite V3.01/md-agent8-release")
CORR = ROOT / "evidence/p341_agent8_turnover_corroboration_2026-12-03.csv"
SIDECAR = A8 / "evidence/canonical_record_turnover_v.csv"
OUT = ROOT / "evidence/a03_turnover_reconciliation_2026-12-03.json"
import os


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def dec(x):
    return Decimal(str(x))


def main():
    # --- 1. exact sidecar version ---
    last_commit = subprocess.check_output(
        ["git", "-C", str(A8), "log", "-1", "--format=%H",
         "--", "evidence/canonical_record_turnover_v.csv"],
        text=True).strip()
    blob = subprocess.check_output(
        ["git", "-C", str(A8), "rev-parse",
         "HEAD:evidence/canonical_record_turnover_v.csv"],
        text=True).strip()
    sidecar_sha = sha(SIDECAR)

    # sidecar keyed lookup
    sc = {}
    with open(SIDECAR) as f:
        for r in csv.DictReader(f):
            sc[(r["symbol"], r["trade_date"])] = r

    # --- 2. reproduce 8,947 vs source bytes ---
    payload_cache = {}
    problems = []
    verdicts = Counter()
    checked = 0
    with open(CORR) as f:
        for r in csv.DictReader(f):
            checked += 1
            day, sym = r["trade_date"], r["symbol"]
            # raw payload
            pp = STG / "raw" / "nepse_official_today_price" / \
                f"{day}.json"
            if day not in payload_cache:
                payload_cache[day] = json.loads(pp.read_text()) \
                    if pp.exists() else None
            payload = payload_cache[day]
            rec = None
            if payload:
                for it in payload.get("content", []):
                    if it.get("symbol") == sym:
                        rec = it
                        break
            ok = True
            why = []
            if rec is None:
                ok = False; why.append("symbol_absent_in_source")
            else:
                src_turn = dec(rec["totalTradedValue"])
                if src_turn != dec(r["official_turnover"]):
                    ok = False; why.append("official_mismatch")
                if src_turn != dec(r["agent8_source_turnover"]):
                    ok = False; why.append("sidecar_mismatch")
            # evidence sha binding
            actual_sha = sha(pp) if pp.exists() else None
            if actual_sha != r["official_evidence_sha256"]:
                ok = False; why.append("evidence_sha_mismatch")
            # sidecar row agreement (independent join)
            srow = sc.get((sym, day))
            if srow is None:
                ok = False; why.append("sidecar_row_missing")
            elif dec(srow["turnover"]) != dec(r["agent8_source_turnover"]):
                ok = False; why.append("sidecar_value_differs")
            verdicts["OK" if ok else "FAIL:" + ",".join(why)] += 1
            if not ok:
                problems.append({"symbol": sym, "date": day,
                                 "reasons": why})

    # --- 3. reproduce p340 counts ---
    p340 = json.loads((ROOT / "evidence/p340_discrepancy_packages_"
                       "2026-12-03.json").read_text())
    ov = p340["odd_lot_validation"]
    p340_counts = {
        "explained": ov["explained_observations"],
        "equity_verified": ov["equity_semantics_verified"],
        "non_equity": ov["non_equity_or_unlisted_empirical_only"],
        "residual": (p340["residual_hl_conflicts"]["observations"]
                     if isinstance(p340["residual_hl_conflicts"], dict)
                     else len(p340["residual_hl_conflicts"]))}
    # independent recount from p333 detail + security master
    detail = json.loads((ROOT / "evidence/"
                         "p333_chukul_field_adjudication_detail_"
                         "2026-12-03.json").read_text())
    sm = {r["symbol"] for r in csv.DictReader(
        open(ROOT / "security_master" / "security_master.csv"))}
    obs = detail["observations"]
    explained = [r for r in obs if r[-1] == "EXPLAINED_ODDLOT"]
    unexplained = [r for r in obs if r[-1] == "UNEXPLAINED"]
    eq = sum(1 for r in explained if r[1] in sm)
    neq = len(explained) - eq
    recount = {"explained": len(explained), "equity_verified": eq,
               "non_equity": neq, "residual": len(unexplained)}

    out = {
        "artifact": "a03_agent8_turnover_reconciliation",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "sidecar_version": {
            "path": "evidence/canonical_record_turnover_v.csv",
            "repo": "md-agent8-release",
            "last_commit": last_commit,
            "git_blob": blob,
            "sha256": sidecar_sha,
            "rows": sum(1 for _ in open(SIDECAR)) - 1},
        "corroboration_reproduction": {
            "input_csv": CORR.name,
            "input_sha256": sha(CORR),
            "rows_checked": checked,
            "verdicts": dict(verdicts),
            "problems": problems[:50],
            "method": ("turnover re-derived from original raw "
                       "nepse_official_today_price payload bytes "
                       "(totalTradedValue), Decimal-exact vs both "
                       "exports + evidence sha256 + sidecar join")},
        "p340_counts": {
            "artifact_claimed": p340_counts,
            "independent_recount": recount,
            "match": p340_counts == recount},
        "measurement_basis": ("totalTradedValue = official exchange "
                              "turnover; security identity via "
                              "symbol+securityId; same basis both "
                              "exports"),
        "financial": {"budget_usd": 0, "paid_services": "NONE"},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    OUT.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"checked": checked, "verdicts": dict(verdicts),
                      "p340_match": p340_counts == recount,
                      "sidecar_sha": sidecar_sha[:16]}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
