#!/usr/bin/env python3
"""Create a complete P301 date-level disposition ledger from pinned evidence.

The output reconciles 2,635 tested expected sessions + 941 missing reconstruction
sessions = 3,576 expected sessions. Nine extra reconstruction dates stay separate.
No reconstruction is rerun and no missing date is treated as a no-trade day.
"""
from __future__ import annotations
import argparse, csv, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
BASE_COMMIT = "64df8c6f5dc46e1542509661175e93cbd574ea3e"
PINNED_INPUT_BLOBS = {
    "p296_chronology_ohlcv_summary.json": "40f9370ccc4d00e0cb9a575cde8bb20580eb2149",
    "p297_pit_gate_v2.json": "1f3c15ae234fe966a4fd6d457d07bc7858596a6d",
    "p301_missing_sessions_ledger.csv": "ed15920f88701468b1ebb8bbc0f33670e78258bb",
    "p301_session_reconciliation.json": "23d3a35bea26641c59b6e2ffc705638e715af5f9",
    "p306_chronology_classification.csv": "c4969deedcac908447f16160cab49221edc99ea7",
}
OUT = EV / "p301_expected_session_disposition_2026-12-16.csv"
EXTRAS_OUT = EV / "p301_extra_reconciliation_dates_2026-12-16.csv"
SUMMARY_OUT = EV / "p301_expected_session_disposition_summary_2026-12-16.json"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LEDGER_FIELDS = ["date","expected_session","disposition","chronology_class","source",
                 "sources_found","source_paths","evidence_path","evidence_commit_sha",
                 "evidence_status","detail","reason"]
EXTRA_FIELDS = ["date","expected_session","disposition","chronology_class","source",
                "evidence_path","evidence_commit_sha","evidence_status","reason"]

def read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))

def git_blob_sha1(path):
    data = path.read_bytes()
    import hashlib
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def build_rows(p296_paths, p306_rows, missing_rows, extra_dates,
               expected_sessions, expected_tested, expected_missing, expected_extras,
               evidence_commit_sha=BASE_COMMIT):
    p296 = {}
    for path in p296_paths:
        date = Path(path).stem
        if not DATE_RE.fullmatch(date) or date in p296:
            raise ValueError(f"invalid or duplicate P296 date: {date}")
        p296[date] = Path(path)
    classes = {}
    for row in p306_rows:
        date = row.get("date","")
        if not DATE_RE.fullmatch(date) or date in classes:
            raise ValueError(f"invalid or duplicate P306 date: {date}")
        classes[date] = row
    if set(classes) != set(p296):
        raise ValueError("P306 classification dates do not match P296 output dates")
    missing = {}
    for row in missing_rows:
        date = row.get("date","")
        if not DATE_RE.fullmatch(date) or date in missing:
            raise ValueError(f"invalid or duplicate missing-ledger date: {date}")
        if row.get("classification") != "MISSING_RECON_OUTPUT":
            raise ValueError(f"unexpected missing-ledger classification: {date}")
        missing[date] = row
    extras = set(extra_dates)
    if len(extras) != len(extra_dates) or not extras <= set(p296):
        raise ValueError("P297 extra dates are duplicated or absent from P296")
    tested = set(p296) - extras
    missing_dates = set(missing)
    if tested & missing_dates:
        raise ValueError("date appears as both tested and missing")
    if extras & missing_dates:
        raise ValueError("extra date also appears in missing ledger")
    expected = tested | missing_dates
    if (len(p296), len(tested), len(missing_dates), len(extras), len(expected)) != (
        expected_tested + expected_extras, expected_tested, expected_missing,
        expected_extras, expected_sessions
    ):
        raise ValueError("P301 denominator mismatch")
    rows = []
    for date in sorted(tested):
        c = classes[date]
        path = p296[date]
        rows.append({
            "date":date, "expected_session":"true", "disposition":"RECON_OUTPUT_PRESENT",
            "chronology_class":c.get("class",""), "source":c.get("source",""),
            "sources_found":"1", "source_paths":str(path), "evidence_path":str(path),
            "evidence_commit_sha":evidence_commit_sha, "evidence_status":"PINNED_IN_GIT",
            "detail":c.get("detail",""),
            "reason":"P296 output present; P306 chronology classification retained; no admission implied."
        })
    for date in sorted(missing_dates):
        m = missing[date]
        rows.append({
            "date":date, "expected_session":"true", "disposition":"MISSING_RECON_OUTPUT",
            "chronology_class":"", "source":"P301_MISSING_SESSION_LEDGER",
            "sources_found":m.get("sources_found",""), "source_paths":m.get("source_paths",""),
            "evidence_path":"", "evidence_commit_sha":"",
            "evidence_status":"REFERENCE_ONLY_NOT_REHASHED",
            "detail":m.get("classification",""),
            "reason":"No P296 reconstruction output. Referenced source presence is not a reconstructed bar or proof of zero trades."
        })
    rows.sort(key=lambda r:r["date"])
    extra_rows = []
    for date in sorted(extras):
        c = classes[date]
        path = p296[date]
        extra_rows.append({
            "date":date, "expected_session":"false", "disposition":"EXTRA_RECON_DATE",
            "chronology_class":c.get("class",""), "source":c.get("source",""),
            "evidence_path":str(path), "evidence_commit_sha":evidence_commit_sha,
            "evidence_status":"PINNED_IN_GIT",
            "reason":"P296 output exists but P297 excludes this date from the expected-session denominator; retained separately."
        })
    counts = {
        "expected_sessions":len(rows),
        "tested_expected_sessions":sum(r["disposition"]=="RECON_OUTPUT_PRESENT" for r in rows),
        "missing_reconstruction_sessions":sum(r["disposition"]=="MISSING_RECON_OUTPUT" for r in rows),
        "extra_reconciliation_dates":len(extra_rows),
        "unique_expected_dates":len({r["date"] for r in rows}),
        "duplicate_expected_dates":len(rows)-len({r["date"] for r in rows}),
        "overlap_with_extra_dates":len({r["date"] for r in rows}&{r["date"] for r in extra_rows}),
    }
    return rows, extra_rows, counts

def write_csv(path, fields, rows):
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

def load_and_build(root=ROOT):
    ev=root/"evidence"
    p296=sorted((ev/"p296_chronology_ohlcv").glob("????-??-??.csv"))
    p306=read_csv(ev/"p306_chronology_classification.csv")
    missing=read_csv(ev/"p301_missing_sessions_ledger.csv")
    p297=json.loads((ev/"p297_pit_gate_v2.json").read_text())
    p301=json.loads((ev/"p301_session_reconciliation.json").read_text())
    if p297.get("expected_open_sessions")!=3576 or p297.get("missing_count")!=941 or p297.get("extra_count")!=9:
        raise ValueError("P297 pinned denominator changed")
    if p301.get("expected_sessions")!=3576 or p301.get("missing")!=941 or p301.get("extra")!=9:
        raise ValueError("P301 pinned denominator changed")
    for name, expected in PINNED_INPUT_BLOBS.items():
        if git_blob_sha1(ev/name)!=expected:
            raise ValueError(f"pinned input blob mismatch: {name}")
    return build_rows(p296,p306,missing,p297["extra_recon"],3576,2635,941,9)

def run(root=ROOT):
    rows, extras, counts=load_and_build(root)
    ev=root/"evidence"
    write_csv(ev/OUT.name,LEDGER_FIELDS,rows)
    write_csv(ev/EXTRAS_OUT.name,EXTRA_FIELDS,extras)
    summary={
        "artifact":"P301_COMPLETE_EXPECTED_SESSION_DISPOSITION",
        "source_commit_sha":BASE_COMMIT,
        "pinned_input_git_blob_sha1":PINNED_INPUT_BLOBS,
        "counts":counts,
        "set_equation":"2,635 tested expected dates + 941 missing reconstruction dates = 3,576 expected sessions; 9 extra dates are separate",
        "set_basis":"Expected dates are reconciled from P296 output dates minus P297 extras, unioned with the P301 missing ledger. This is denominator reconciliation, not independent calendar recertification.",
        "constraints":["missing output is not interpreted as zero trades or a closed session",
                       "P306 chronology classes are preserved without promotion",
                       "nine extras are separate from the expected-session denominator",
                       "no OHLCV values are changed, admitted, or promoted"],
        "admitted_records":0,"production_activation":False
    }
    (ev/SUMMARY_OUT.name).write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps({"status":"GENERATED","counts":counts},indent=2))

def validate(root=ROOT):
    rows,extras,counts=load_and_build(root)
    ev=root/"evidence"
    if read_csv(ev/OUT.name)!=rows: raise ValueError("expected-session ledger differs from pinned inputs")
    if read_csv(ev/EXTRAS_OUT.name)!=extras: raise ValueError("extra-date ledger differs from pinned inputs")
    summary=json.loads((ev/SUMMARY_OUT.name).read_text())
    if summary.get("counts")!=counts or summary.get("admitted_records")!=0:
        raise ValueError("summary mismatch or admission guard")
    print(json.dumps({"status":"PASS","counts":counts},indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("command",choices=("run","validate")); a=p.parse_args()
    run() if a.command=="run" else validate()
