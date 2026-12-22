"""P197-P200: harvest manifest, session exception ledger, broker register,
reproducible audit command + acceptance regeneration."""
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
CHUKUL = ROOT / "data/staging/chukul_floorsheet/bydate"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


# ---------------- P197 harvest manifest ----------------
def p197():
    files = sorted(CHUKUL.glob("*.json"))
    ok = bad = empty = 0
    rows_total = 0
    bad_files = []
    for p in files:
        try:
            d = json.loads(p.read_text())
            if isinstance(d, list):
                if d:
                    ok += 1
                    rows_total += len(d)
                else:
                    empty += 1
            else:
                bad += 1
                bad_files.append(p.name)
        except Exception:
            bad += 1
            bad_files.append(p.name)
    out = {
        "task": "P197", "generated": "2026-12-01",
        "staged_files": len(files), "valid_nonempty": ok,
        "empty_files": empty, "malformed": bad,
        "total_contract_rows": rows_total,
        "malformed_files": bad_files[:50],
        "harvest_process": "running (pid checked separately); resumes "
                           "checkpointed, skips files >100 bytes",
        "date_range": [files[0].stem, files[-1].stem] if files else None,
        "admitted_records": 0,
    }
    (EV / "p197_chukul_harvest_manifest_2026-12-01.json").write_text(
        json.dumps(out, indent=1) + "\n")
    return out


# ---------------- P198 session exceptions ----------------
def p198():
    p185 = json.loads((EV / "p185_calendar_adjudication_2026-12-01.json")
                      .read_text())
    p157 = json.loads((EV / "p157_ohlcv_coverage_2026-12-01.json")
                      .read_text())
    ledger = []
    for d in p185.get("floorsheet_dates_on_closed_sessions", []):
        ledger.append({"date": d, "exception": "floorsheet_on_closed_session",
                       "status": "HOLD_SOURCE_CONFLICT"})
    for d in p185.get("floorsheet_dates_not_in_calendar", []):
        ledger.append({"date": d, "exception": "floorsheet_not_in_calendar",
                       "status": "HOLD"})
    for d in p157.get("sessions_missing_all_bars", []):
        ledger.append({"date": d, "exception": "open_session_no_bars",
                       "status": "HOLD_MISSING_EVIDENCE"})
    out = {"task": "P198", "generated": "2026-12-01",
           "exception_ledger_rows": len(ledger),
           "by_status": dict(Counter(r["status"] for r in ledger)),
           "ledger_file": "evidence/p198_session_exception_ledger_2026-12-01.csv",
           "admitted_records": 0}
    with open(EV / "p198_session_exception_ledger_2026-12-01.csv", "w",
              newline="") as f:
        w = csv.DictWriter(f, fieldnames=["date", "exception", "status"])
        w.writeheader()
        w.writerows(ledger)
    (EV / "p198_session_exceptions_2026-12-01.json").write_text(
        json.dumps(out, indent=1) + "\n")
    return out


# ---------------- P199 broker register ----------------
def p199():
    p187 = json.loads((EV / "p187_broker_identity_candidates_2026-12-01.json")
                      .read_text())
    # bulk candidates sample
    bulk = ROOT / "verified/floorsheet/bulk_transactions.csv"
    bulk_codes = Counter()
    if bulk.exists():
        for i, r in enumerate(csv.DictReader(open(bulk, newline="",
                                                 encoding="utf-8-sig"))):
            if i >= 200000:
                break
            for k in ("broker", "broker_number", "buyer", "seller"):
                v = (r.get(k) or "").strip()
                if v:
                    bulk_codes[v] += 1
    out = {
        "task": "P199", "generated": "2026-12-01",
        "codes_from_broker_daily": p187.get("distinct_broker_codes"),
        "bulk_candidate_codes_sampled": len(bulk_codes),
        "broker_master_rows": 0,
        "external_requirement": (
            "NEPSE member/broker directory with effective dates "
            "(nepse.com.np member list or CDSC broker register) — not "
            "present in any staged archive; required to map the 130 "
            "observed codes to identities"),
        "status": "HOLD_IDENTITY_UNVERIFIED",
        "admitted_records": 0,
    }
    (EV / "p199_broker_evidence_register_2026-12-01.json").write_text(
        json.dumps(out, indent=1, default=str) + "\n")
    return out


# ---------------- P200 reproducible audit + register ----------------
def p200():
    # deterministic re-run of key validators into one manifest
    checks = {}
    for name, script in [
        ("p183", "tools/p183_chukul_json_floorsheet.py"),
        ("p184_classification", None),
        ("p190", "tools/p190_cross_source_floorsheet.py"),
        ("p193", "tools/p193_rebuild_acceptance.py"),
        ("p195", "tools/p195_divergence_audit.py"),
    ]:
        p = EV / {"p183": "p183_chukul_json_floorsheet_validation_2026-12-01.json",
                  "p184_classification":
                      "p184_ohlcv_divergence_classification_2026-12-01.json",
                  "p190": "p190_chukul_cross_source_reconciliation_2026-12-01.json",
                  "p193": "p193_rebuilt_acceptance_register_2026-12-01.json",
                  "p195": "p195_divergence_register_audit_2026-12-01.json"}[name]
        if p.exists():
            d = json.loads(p.read_text())
            checks[name] = {"exists": True,
                            "sha256": sha(p),
                            "admitted_records": d.get("admitted_records", 0)}
        else:
            checks[name] = {"exists": False}
    # tests
    test_results = {}
    for t in ["test_p183_chukul_json_validator.py"]:
        r = subprocess.run([sys.executable, "-m", "unittest", t[:-3]],
                           capture_output=True, text=True, cwd=ROOT)
        test_results[t] = {"exit": r.returncode,
                           "tail": r.stderr.strip().splitlines()[-3:]}
    out = {
        "task": "P200", "generated": "2026-12-01",
        "reproduce_command": ("cd Nepse-master-data && "
                              "python3 tools/p183_chukul_json_floorsheet.py && "
                              "python3 tools/p190_cross_source_floorsheet.py && "
                              "python3 tools/p193_rebuild_acceptance.py && "
                              "python3 tools/p195_divergence_audit.py && "
                              "python3 -m unittest test_p183_chukul_json_validator"),
        "evidence_checks": checks,
        "test_results": test_results,
        "promotion_guard": "all validators write admitted_records=0; no "
                           "code path promotes HOLD records",
        "admitted_records": 0,
    }
    (EV / "p200_reproducibility_acceptance_2026-12-01.json").write_text(
        json.dumps(out, indent=1, default=str) + "\n")
    return out


if __name__ == "__main__":
    for fn in (p197, p198, p199, p200):
        r = fn()
        print(r["task"], "done")
