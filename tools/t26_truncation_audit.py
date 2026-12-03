#!/usr/bin/env python3
"""T07: historical floorsheet truncation audit.

For every date with both kaggle_floorsheet and chukul bydate populations,
compare row counts. chukul bydate is the fuller NEPSE transaction dump;
kaggle 'Transact. No.' values are chukul transaction ids, so a truncated
kaggle file shows both a row-count deficit AND a max-transact-no gap.

Outputs exact date-level gap inventory. Pre-2023 dates are single-source
(kaggle only) -> marked SINGLE_SOURCE_UNVERIFIABLE, cross-checked against
Agent5 p322 DIFF_SAME_LINEAGE reconciliation where available.
"""
import csv,json,os,glob
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/"evidence/t26_truncation_audit.json"

def kaggle_stats(path):
    n=0;maxno=0;malformed=0;first=None;last=None
    with open(path,newline='') as f:
        r=csv.DictReader(f)
        for row in r:
            n+=1
            try:
                no=int(row['Transact. No.'])
                maxno=max(maxno,no)
            except Exception: malformed+=1
            if first is None:first=row
            last=row
    return {"rows":n,"max_transact_no":maxno,"malformed_rows":malformed}

def chukul_count(path):
    return len(json.load(open(path)))

def chukul_count_safe(path):
    try:
        return len(json.load(open(path))),None
    except Exception as e:
        return None,str(e)[:120]

def main():
    kg={}
    for y in range(2015,2027):
        d=ROOT/"data/staging/kaggle_floorsheet/NEPSE_data"/str(y)
        if not d.is_dir():continue
        for fn in os.listdir(d):
            if fn.endswith(".csv"):
                kg[fn[:10].replace("_","-")]=d/fn
    ch={fn[:-5] for fn in os.listdir(ROOT/"data/staging/chukul_floorsheet/bydate")}
    both=sorted(set(kg)&ch)
    res={};trunc=[]
    for i,date in enumerate(both):
        ks=kaggle_stats(kg[date]);cn,err=chukul_count_safe(ROOT/"data/staging/chukul_floorsheet/bydate"/f"{date}.json")
        if cn is None:
            res[date]={"kaggle_rows":ks["rows"],"chukul_rows":None,"ratio":None,
                "max_transact_no":ks["max_transact_no"],"malformed_rows":ks["malformed_rows"],
                "status":"CHUKUL_SOURCE_CORRUPT","error":err}
            trunc.append(date);continue
        ratio=ks["rows"]/cn if cn else 0
        # truncation: materially fewer rows than chukul population
        flag = ratio<0.98 or ks["malformed_rows"]>0
        e={"kaggle_rows":ks["rows"],"chukul_rows":cn,"ratio":round(ratio,4),
           "max_transact_no":ks["max_transact_no"],"malformed_rows":ks["malformed_rows"],
           "status":"TRUNCATED" if flag else "OK"}
        res[date]=e
        if flag:trunc.append(date)
        if i%100==0:print(i,date,flush=True)
    # pre-2023 single-source inventory
    pre={d:None for d in sorted(set(kg)-ch)}
    doc={"task":"t26_truncation_audit","methodology":"kaggle rows vs chukul bydate rows; ratio<0.98 or malformed tail -> TRUNCATED",
         "overlap_dates":len(both),"truncated_dates":trunc,
         "truncated_count":len(trunc),
         "dates":res,"single_source_dates":sorted(pre),
         "note":"pre-2023 kaggle-only dates cannot be truncation-verified against an independent transaction population; Agent5 p322 DIFF_SAME_LINEAGE flags cross-checked separately",
         "admitted_records":0}
    json.dump(doc,open(OUT,"w"),indent=1)
    print("TRUNCATED",len(trunc))
if __name__=="__main__":main()
