"""T03/R51: actual cross-repository consumer execution.

Executes Agent 3's real eligibility consumer
(nepse-elite-ai-scanner-pro PR#545 @ recorded SHA,
backend/app/historical_segment_eligibility.py::evaluate_historical_segment)
against research observations derived from the T13 VERIFIED_OC ledger.

Cases:
 A. eligible-path fixture (SYNTHETIC rights approval — mechanics test only)
 B. real research rows with unverified rights -> must BLOCK
 C. lookahead available_at after decision cutoff -> must BLOCK
 D. missing bar -> must BLOCK

Records producer SHA, consumer SHA, artifact hashes, commands and results.
No admission, no backtest claims.
"""
import csv, gzip, json, hashlib, sys, importlib.util, subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
EV=ROOT/"evidence"
LEDGER=EV/"t13_security_eligibility_ledger.csv.gz"
CONSUMER_REPO="/tmp/wt-545/backend"   # scanner PR#545 worktree

def sha(p):
    try:return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception:return None

def git_sha(repo):
    try:return subprocess.run(["git","-C",repo,"rev-parse","HEAD"],capture_output=True,text=True).stdout.strip()
    except Exception:return None

def load_module(path):
    spec=importlib.util.spec_from_file_location("hse",path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def ledger_bars(symbol,source="hf",decision="VERIFIED_OC"):
    bars={}
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            if r["symbol"]==symbol and r["source"]==source and r["decision"]==decision \
               and r["open"] and r["high"] and r["low"] and r["close"] and r["volume"]:
                bars[r["date"]]={"session_date":r["date"],"symbol":symbol,
                    "security_id":r["security_id"],"open":r["open"],"high":r["high"],
                    "low":r["low"],"close":r["close"],"volume":r["volume"],
                    "turnover":r["turnover"],"adjustment_basis":"raw",
                    "rights_status":"unverified","evidence_sha256":sha(LEDGER)[:0] or "",
                    "available_at":r["date"]+"T18:00:00+05:45"}
    return bars

def run():
    hse_path=Path(CONSUMER_REPO)/"app/historical_segment_eligibility.py"
    if not hse_path.exists():
        return {"status":"BLOCKED_EXTERNAL","reason":f"consumer worktree missing: {hse_path}"}
    hse=load_module(hse_path)
    consumer_sha=git_sha(CONSUMER_REPO)
    bars=ledger_bars("NABIL")
    dates=sorted(bars)[-12:]
    expected=dates
    base_segment={"symbol":"NABIL","security_id":next(iter([r for r in []]),"") or "",
        "identity_verified":True,"boundary_reviewed":True,"suspension_overlap":False,
        "merger_or_successor_boundary":False,"adjustment_basis":"raw",
        "effective_from":dates[0],"effective_to":dates[-1],"minimum_warmup_sessions":1}
    # security_id from ledger row
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            if r["symbol"]=="NABIL" and r["decision"]=="VERIFIED_OC":
                base_segment["security_id"]=r["security_id"];break
    statuses={d_:"traded" for d_ in expected}
    cutoff="2026-12-01T00:00:00+05:45"
    results={}
    def case(name,records,cutoff_=cutoff):
        return hse.evaluate_historical_segment(segment=base_segment,
            expected_sessions=expected,session_statuses=statuses,
            records=records,required_sessions=len(expected),
            available_warmup_sessions=len(expected),decision_cutoff=cutoff_)
    # fix evidence hash: real sha256 of ledger file per bar
    led_sha=sha(LEDGER)
    for d_,b in bars.items(): b["evidence_sha256"]=led_sha
    recs=[bars[d_] for d_ in dates]
    # A: synthetic rights approval (mechanics only)
    recsA=[dict(b,rights_status="approved") for b in recs]
    results["A_eligible_path_synthetic_rights"]=case("A",recsA)
    # B: real rights unverified
    results["B_real_unverified_rights"]=case("B",recs)
    # C: lookahead — last bar available after cutoff
    recsC=[dict(b,rights_status="approved") for b in recs];recsC[-1]["available_at"]="2027-01-01T00:00:00+05:45"
    results["C_lookahead_available_at"]=case("C",recsC)
    # D: missing bar (approved rights so the ONLY defect is the missing bar)
    results["D_missing_bar"]=case("D",[dict(b,rights_status="approved") for b in recs[:-1]])
    summ={"task":"T03_cross_repo_integration","generated":"2026-12-02",
        "producer":{"repo":"jaljala044/Nepse-master-data","branch":"t04_t08-incremental-acquisition",
                    "ledger":"evidence/t13_security_eligibility_ledger.csv.gz","ledger_sha256":led_sha},
        "consumer":{"repo":"jaljala044/nepse-elite-ai-scanner-pro","pr":545,
                    "module":"backend/app/historical_segment_eligibility.py","head":consumer_sha},
        "command":"python3 tools/t16_cross_repo_integration.py (imports consumer module by path)",
        "segment":{"symbol":"NABIL","sessions":len(expected),"first":dates[0],"last":dates[-1]},
        "cases":{k:{"status":v["status"],"eligible":v["exploratory_replay_eligible"],
                    "non_rights_reasons":[r for r in v["reasons"] if "rights" not in r],
                    "rights_blocked_count":sum(1 for r in v["reasons"] if "rights" in r),
                    "reason_count":len(v["reasons"])} for k,v in results.items()},
        "note":"open/close are FIRST/LAST EXECUTED prices (T13 semantics), not official exchange OC; rights_status 'approved' only in synthetic case A to exercise consumer mechanics — no admission implied",
        "admitted_records":0}
    (EV/"t16_integration_results.json").write_text(json.dumps(summ,indent=1))
    return summ

if __name__=="__main__":
    out=run()
    print(json.dumps(out.get("cases",out),indent=1)[:3000])
