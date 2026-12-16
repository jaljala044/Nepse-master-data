#!/usr/bin/env python3
"""Validate pinned SocrateAI third-source OHLCV cross-check evidence."""
from __future__ import annotations
import argparse,csv,hashlib,json
from collections import Counter
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MANIFEST=ROOT/"evidence/p309_socrateai_source_manifest_2026-12-16.csv"
CROSS=ROOT/"evidence/p309_socrateai_candidate_crosscheck_2026-12-16.csv"
SUMMARY=ROOT/"evidence/p309_socrateai_candidate_crosscheck_2026-12-16.json"
def validate(source_root=None):
    with MANIFEST.open(newline="",encoding="utf-8") as f:
        mf=list(csv.DictReader(f))
    with CROSS.open(newline="",encoding="utf-8") as f:
        cf=list(csv.DictReader(f))
    summary=json.loads(SUMMARY.read_text(encoding="utf-8"))
    if len(mf)!=9 or len({r["trade_date"] for r in mf})!=9: raise ValueError("source manifest date count")
    if len(cf)!=16 or len({r["gap_id"]+"|"+r["field"] for r in cf})!=16: raise ValueError("candidate field count")
    m={r["trade_date"]:r for r in mf}
    expected_dates={"2015-08-06","2015-11-03","2015-11-29","2016-01-17","2016-05-12","2016-06-09","2016-07-04","2016-07-25","2016-11-08"}
    if set(m)!=expected_dates: raise ValueError("unexpected source date set")
    for r in mf:
        if r["source_role"]!="THIRD_PARTY_OHLCV_ONLY" or r["lineage_independence"]!="NOT_ESTABLISHED" or r["vote_eligible"]!="false": raise ValueError("source vote gate")
        if int(r["data_rows"])!=int(r["unique_symbols"]) or int(r["duplicate_symbol_rows"]) or int(r["date_mismatch_rows"]) or int(r["ohlc_geometry_errors"]) or int(r["nonfinite_numeric_rows"]) or int(r["negative_volume_rows"]): raise ValueError("source row integrity")
        if len(r["sha256"])!=64 or len(r["git_blob_sha1"])!=40: raise ValueError("source content pin")
        if source_root:
            p=Path(source_root)/r["source_path"]
            if hashlib.sha256(p.read_bytes()).hexdigest()!=r["sha256"]: raise ValueError("source SHA-256 mismatch")
    match=Counter()
    mismatch=0
    for r in cf:
        src=m.get(r["trade_date"])
        if not src or r["socrateai_source_path"]!=src["source_path"] or r["socrateai_sha256"]!=src["sha256"] or r["source_commit_sha"]!=src["source_commit_sha"]: raise ValueError("candidate source binding")
        if r["lineage_independence"]!="NOT_ESTABLISHED" or r["vote_eligible"]!="false" or r["admitted_records"]!="0": raise ValueError("candidate vote/admission gate")
        val=Decimal(r["socrateai_value"])
        comparisons=[("RECON","recon_value"),("CONTROL","control_value"),("SRIJAN","srijan_value"),("PROPOSAL","p306_proposed_value")]
        matches=[name for name,key in comparisons if val==Decimal(r[key])]
        actual="|".join(matches) or "NEITHER"
        if actual!=r["socrateai_matches"]: raise ValueError("field comparison mismatch")
        match[actual]+=1
        vals=[Decimal(r[k+"_value"]) for k in ("recon","control","srijan")]
        freq=Counter(vals); majority,count=freq.most_common(1)[0]
        if count>=2 and Decimal(r["p306_proposed_value"])!=majority: mismatch+=1
    if len(set(r["gap_id"] for r in cf))!=14: raise ValueError("selected gap ID count")
    if mismatch!=10 or match["NEITHER"]!=1 or sum(v for k,v in match.items() if "RECON" in k)!=13 or sum(v for k,v in match.items() if "CONTROL" in k)!=2 or sum(v for k,v in match.items() if "SRIJAN" in k)!=12 or sum(v for k,v in match.items() if "PROPOSAL" in k)!=2: raise ValueError("cross-check outcome counts")
    if summary.get("counts",{}).get("source_data_rows")!=603 or summary.get("counts",{}).get("selected_field_rows")!=16 or summary.get("counts",{}).get("proposal_mismatches_vs_p306_majority")!=10: raise ValueError("summary count mismatch")
    if summary.get("admitted_records")!=0 or summary.get("vote_eligible") is not False: raise ValueError("summary admission gate")
    return {"status":"PASS","source_files":len(mf),"candidate_fields":len(cf),"proposal_mismatches":mismatch,"admitted_records":0}
def main():
    p=argparse.ArgumentParser();p.add_argument("--source-root");a=p.parse_args();print(json.dumps(validate(a.source_root),sort_keys=True))
if __name__=="__main__":main()
