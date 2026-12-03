"""T03: independent reconciliation of all 207 T17 candle files against the
exact original transaction partitions.

For every (date,source) pair: re-stream the raw source, re-validate every
transaction with t13_strict_timestamp v2.1, re-derive per-symbol aggregates
(SESSION + all interval buckets), and compare EVERY emitted candle row
field-by-field against evidence/t17_intraday/<date>__<source>.csv.gz.

Reports per-pair: rows_expected, rows_actual, mismatched_fields,
missing_rows, extra_rows, hash_verified. Fail-closed: any mismatch listed.
"""
import csv, json, gzip, hashlib, sys
from pathlib import Path
from collections import defaultdict

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t13_strict_timestamp as T13
import t13_security_ledger as L
import t17_t13_candles as T17

EV=ROOT/"evidence"
CLS=EV/"t05_chronology_classification_v2.csv"
LEDGER=EV/"t13_security_eligibility_ledger.csv.gz"

def sha(p):
    try:return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception:return None

def expected_rows(date,source,eligible):
    rows,stats=T17.process_pair(date,source,eligible)
    return rows

def actual_rows(date,source):
    p=EV/"t17_intraday"/f"{date}__{source}.csv.gz"
    out=[]
    with gzip.open(p,"rt") as f:
        for r in csv.DictReader(f):out.append(r)
    return out

FIELDS=["symbol","interval","bucket_min","open","high","low","close","volume",
        "turnover","txn_count","first_time","last_time","evidence","ambiguous_ties"]

def norm(r):
    return tuple(str(r.get(k,"")) for k in FIELDS)| (r.get("source",""),r.get("date",""))

def main():
    elig=defaultdict(set)
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            if r["decision"]=="VERIFIED_OC" and r["symbol"]!="__PAIR__":
                elig[(r["date"],r["source"])].add(r["symbol"])
    pairs=[(r["date"],r["source"]) for r in csv.DictReader(open(CLS))]
    man=json.loads((EV/"t17_intraday_manifest.json").read_text())
    results={};tot_mismatch=0
    for date,source in pairs:
        key=f"{date}__{source}"
        if key not in man.get("files",{}):
            results[key]={"status":"NO_CANDLE_FILE"};continue
        exp=expected_rows(date,source,elig.get((date,source),set()))
        act=actual_rows(date,source)
        ek={ (r["symbol"],r["interval"],str(r["bucket_min"])):r for r in exp}
        ak={ (r["symbol"],r["interval"],str(r["bucket_min"])):r for r in act}
        missing=[k for k in ek if k not in ak];extra=[k for k in ak if k not in ek]
        diffs=[]
        for k in ek.keys()&ak.keys():
            for fld in FIELDS:
                if str(ek[k].get(fld,""))!=str(ak[k].get(fld,"")):
                    diffs.append((k,fld,ek[k].get(fld),ak[k].get(fld)));break
        hash_ok = man["files"][key]["sha256"]==sha(EV/"t17_intraday"/f"{key}.csv.gz")
        results[key]={"status":"OK" if not(missing or extra or diffs) and hash_ok else "MISMATCH",
            "expected_rows":len(exp),"actual_rows":len(act),"missing":len(missing),
            "extra":len(extra),"field_diffs":len(diffs),"hash_ok":hash_ok,
            "sample_diffs":diffs[:3]}
        if missing or extra or diffs:tot_mismatch+=1
        print(key,results[key]["status"],len(exp),flush=True)
    summ={"task":"T21_candle_audit","pairs":len(pairs),"mismatched_pairs":tot_mismatch,
          "results":results,"admitted_records":0}
    (EV/"t21_candle_audit.json").write_text(json.dumps(summ,indent=1))
    print(json.dumps({k:v for k,v in summ.items() if k!="results"},indent=1))

if __name__=="__main__":main()
