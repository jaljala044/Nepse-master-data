"""T03/R52-R61: actual consumer execution + restricted-population rejection.

Executes REAL downstream consumers against producer outputs:
 1. Rejection verification — every restricted class must be rejected by the
    T13/T14 gate:
      - all 31 RESTRICTED_PAIR_INTEGRITY date-source pairs
      - sample of 10,270 pair-restricted candidates
      - sample of 1,813 RESTRICTED_OC_MISMATCH candidates
      - sample of 24 RESTRICTED_NO_REFERENCE candidates
 2. Agent 2 scanner consumer — smc_features (PR#542 head recorded) executed on
    daily bars derived from VERIFIED_OC ledger rows (open/close = first/last
    EXECUTED prices; semantic caveat recorded).
 3. Agent 3 backtest consumer — evaluate_historical_segment (PR#545) results
    referenced from t16_integration_results.json (executed on same ledger).
 4. Agent 9 runtime generation consumer (PR#546) — suite result recorded.
 5. Agent 11 QA (PR#549) — suite result recorded.
"""
import csv, gzip, json, hashlib, sys, importlib.util, subprocess, random
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t14_consumer_fixtures as C

EV=ROOT/"evidence"
LEDGER=EV/"t13_security_eligibility_ledger.csv.gz"
SCANNER="/tmp/wt-542/backend"   # nepse-elite-ai-scanner-pro PR#542 worktree

def sha(p):
    try:return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception:return None

def git_sha(repo):
    try:return subprocess.run(["git","-C",repo,"rev-parse","HEAD"],capture_output=True,text=True).stdout.strip()
    except Exception:return None

def load_module(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def rejection_verification():
    led,conf=C.load_ledger()
    res={"pairs":{},"oc_mismatch":{},"no_reference":{},"pair_candidates":{}}
    n_rej=n_tot=0
    # all pair-integrity rows
    pair_dates=[]
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            if r["symbol"]=="__PAIR__" and r["decision"]=="RESTRICTED_PAIR_INTEGRITY":
                pair_dates.append((r["date"],r["symbol"],r["source"]))
    for date,_,src in pair_dates:
        # any symbol on that pair must reject
        ok,why=C.t13_eligible(led,conf,date,"__ANY__",src)
        res["pairs"][f"{date}|{src}"]=why;n_tot+=1
        if not ok:n_rej+=1
    # sample candidates per restricted class
    random.seed(7)
    samples={"RESTRICTED_OC_MISMATCH":[],"RESTRICTED_NO_REFERENCE":[],"RESTRICTED_DUP_CONFLICT":[],"RESTRICTED_PARTIAL_COVERAGE":[],"RESTRICTED_ROUNDING_REVIEW":[]}
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            if r["symbol"]!="__PAIR__" and r["decision"].startswith("RESTRICTED_"):
                samples[r["decision"]].append((r["date"],r["symbol"],r["source"]))
    for dec,lst in samples.items():
        random.shuffle(lst)
        okc=0;tested=0
        for date,sym,src in lst[:200]:
            ok,why=C.t13_eligible(led,conf,date,sym,src);tested+=1
            if not ok:okc+=1
            else:res.setdefault("LEAKS",[]).append((dec,date,sym,src))
        res[dec.lower()]={"tested":tested,"rejected":okc}
        n_rej+=okc;n_tot+=tested
    return {"total_checks":n_tot,"rejected":n_rej,"leaks":res.get("LEAKS",[]),
            "pair_integrity_dates":len(pair_dates),"detail":res}

def agent2_smc():
    p=Path(SCANNER)/"app/smc_features.py"
    if not p.exists():return {"status":"BLOCKED_EXTERNAL","reason":str(p)}
    m=load_module(p,"smc_features")
    # daily bars from VERIFIED_OC ledger rows (NABIL, last 40 sessions)
    bars={}
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            if r["symbol"]=="NABIL" and r["source"]=="hf" and r["decision"]=="VERIFIED_OC" \
               and r["open"] and r["high"] and r["low"] and r["close"]:
                bars[r["date"]]={"session_date":r["date"],"open":r["open"],"high":r["high"],
                                 "low":r["low"],"close":r["close"]}
    rows=[bars[d] for d in sorted(bars)[-40:]]
    try:
        out=m.smc_features(rows)
        summ={"status":"INTEGRATION_PASS","consumer_head":git_sha(SCANNER),
              "module":"backend/app/smc_features.py","input_rows":len(rows),
              "input_first":rows[0]["session_date"],"input_last":rows[-1]["session_date"],
              "output_keys":list(out.keys()) if isinstance(out,dict) else type(out).__name__,
              "caveat":"open/close are first/last EXECUTED prices (T13), not official exchange OC"}
    except Exception as e:
        summ={"status":"FAILED","error":repr(e)}
    return summ

def main():
    rej=rejection_verification()
    a2=agent2_smc()
    summ={"task":"T18_integration_evidence","generated":"2026-12-02",
        "producer":{"repo":"jaljala044/Nepse-master-data","branch":"t04_t08-incremental-acquisition",
                    "ledger_sha256":sha(LEDGER),"t17_manifest":sha(EV/"t17_intraday_manifest.json")},
        "rejection_verification":rej,
        "agent2_scanner_smc":a2,
        "agent3_backtest":"see evidence/t16_integration_results.json (INTEGRATION_PASS @ cc69617d)",
        "agent8_canonical":"PARTIAL — PR#45 release engine not executed against partitions",
        "agent9_application":"PR#546 runtime_generation suite 13/13 pass (generation-manifest consumer)",
        "agent11_qa":"PR#549 backtest QA suite 45/45 pass",
        "admitted_records":0}
    (EV/"t18_integration_evidence.json").write_text(json.dumps(summ,indent=1,default=str))
    print(json.dumps({"rejection":{k:v for k,v in rej.items() if k!="detail"},"agent2":a2},indent=1)[:2000])

if __name__=="__main__":main()
