#!/usr/bin/env python3
"""Validate the pinned SocrateAI OHLCV-only candidate ledger; never admit floorsheets."""
from __future__ import annotations
import argparse,csv,json,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CSV=ROOT/"evidence/p269_socrateai_ohlcv_candidates_2026-12-16.csv"
JSON=ROOT/"evidence/p269_socrateai_ohlcv_candidates_2026-12-16.json"
EXPECTED={"2016-02-21":59,"2016-04-05":66,"2016-08-10":79,"2016-09-04":79,"2016-11-30":79}
def validate(source_root=None):
    rows=list(csv.DictReader(CSV.open(newline="",encoding="utf-8")))
    report=json.loads(JSON.read_text(encoding="utf-8"))
    if {r["trade_date"]:int(r["data_rows"]) for r in rows}!=EXPECTED: raise ValueError("date/row-count mismatch")
    if len(rows)!=5 or len({r["trade_date"] for r in rows})!=5: raise ValueError("duplicate or missing date")
    for r in rows:
        if r["candidate_role"]!="OHLCV_ONLY_NOT_FLOORSHEET": raise ValueError("incorrect candidate role")
        if r["floorsheet_transaction_rows"]!="0" or r["admitted_records"]!="0": raise ValueError("floor-sheet/admission guard")
        if r["local_log_sha256_match"]!="true": raise ValueError("local archive SHA-256 comparison failed")
        if int(r["duplicate_symbol_rows"]) or int(r["date_mismatch_rows"]) or int(r["ohlc_geometry_errors"]) or int(r["nonfinite_numeric_rows"]) or int(r["negative_volume_rows"]): raise ValueError("row integrity defect")
        if len(r["sha256"])!=64 or len(r["git_blob_sha1"])!=40: raise ValueError("missing immutable content pin")
        if source_root:
            p=Path(source_root)/r["source_path"]
            if not p.is_file(): raise FileNotFoundError(p)
            if hashlib.sha256(p.read_bytes()).hexdigest()!=r["sha256"]: raise ValueError(f"source hash mismatch: {p}")
    if report["floorsheet_rows_recovered"]!=0 or report["admitted_records"]!=0 or report["production_activation"] is not False: raise ValueError("safety guard mismatch")
    return {"status":"PASS","candidate_files":len(rows),"data_rows":sum(int(r["data_rows"]) for r in rows),"floorsheet_rows_recovered":0,"admitted_records":0}
def main():
    p=argparse.ArgumentParser();p.add_argument("--source-root");a=p.parse_args();print(json.dumps(validate(a.source_root),sort_keys=True))
if __name__=="__main__":main()
