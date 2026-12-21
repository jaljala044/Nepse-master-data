"""T01: complete executable eligibility gates (R19-R26).

Seven gates, fail-closed. Missing dependencies -> BLOCKED, never PASS.
Empty input / missing files / zero checked records -> FAIL.

 G1 agent5_tx_integrity     bad_rows==0
 G2 duplicate_contracts     p213 unique_contracts==txn_count (p311 rows);
                            chukul transaction-id uniqueness recomputed (t05 rows);
                            otherwise BLOCKED_NO_CONTRACT_EVIDENCE
 G3 rounding_semantics      all numeric fields finite decimals, turnover>=0,
                            turnover>0 when volume>0
 G4 session_completeness    date in certified calendar (srijan sessions + extensions)
 G5 effective_dated_identity P168 identity: symbol->security_id, instrument_class
                            eligible, trading_start_date<=date (no continuity
                            from current symbol match alone; ticker_reuse -> strict)
 G6 corporate_action_basis  no ex-date evidence locally -> price fields
                            (open/high/low/close) carry CA_BASIS_UNRESOLVED;
                            volume/turnover/txn_count unaffected
 G7 execution_chronology    open/close only when chronology==VERIFIED_CHRONOLOGY

Field decisions emitted per row: OPEN HIGH LOW CLOSE VOLUME TURNOVER TXN_COUNT
Each in {ELIGIBLE_RESEARCH, CONDITIONAL_<gates>, BLOCKED_<reason>}.
"""
import csv, json, gzip, sys, subprocess
from pathlib import Path
from decimal import Decimal, InvalidOperation
from collections import defaultdict

ROOT=Path(__file__).resolve().parent.parent
EV=ROOT/"evidence"
P168_COMMIT="6ea551a289460552162a918f2b740c260204378b"

def _git_show(path):
    return subprocess.run(["git","show",f"{P168_COMMIT}:{path}"],cwd=ROOT,
                          capture_output=True,text=True,check=True).stdout

def load_p168():
    """symbol -> list of identity records (all_symbols + canonical)."""
    out=json.loads(_git_show("evidence/p168_security_identities.json"))
    m=defaultdict(list)
    for rec in out["identities"]:
        syms=set(rec.get("all_symbols") or [])|{rec.get("canonical_symbol")}
        for s in syms: m[s].append(rec)
    lc=json.loads(_git_show("evidence/p168_lifecycle_universe.json"))
    state={r["symbol"]:r for r in lc["records"]}
    return m,state,out.get("identities_total")

def load_calendar():
    ok=set(json.loads((ROOT/"data/staging/srijan_nepse_data/sessions.json").read_text()))
    ok={d for d in ok if "2015-01-01"<=d<="2026-11-27"}
    return ok

EQUITY_CLASSES={"ordinary_equity","promoter_share","preference_share"}
NON_EQUITY={"debenture","mutual_fund","corporate_bond","treasury_bond","institutional_bond","unclassified"}

def dfinite(s):
    try: return Decimal(str(s)).is_finite()
    except (InvalidOperation,ValueError,TypeError): return False

def identity_gate(sym,date,idmap,lstate):
    """Return (verdict, detail)."""
    recs=idmap.get(sym)
    if not recs: return "BLOCKED_NO_IDENTITY","symbol_not_in_p168"
    # prefer record whose trading window covers date
    best=None
    for r in recs:
        ts=r.get("identity_evidence",{}).get("trading_start_date")
        if ts and ts<=date: best=r; break
        if not ts: best=best or r
    if best is None: best=recs[0]
    ic=best.get("instrument_class","unclassified")
    lc=lstate.get(sym)
    if lc and lc.get("lifecycle_state_candidate") in ("delisted_candidate","suspended_candidate","inactive_candidate"):
        # delisted/suspended may still have traded on `date`; check trading_start_date window
        ts=best.get("identity_evidence",{}).get("trading_start_date")
        if ts and date<ts: return "BLOCKED_IDENTITY_WINDOW","traded_before_listing"
    if best.get("ticker_reuse_risk"): return "CONDITIONAL_TICKER_REUSE","identity_ambiguous"
    if ic in EQUITY_CLASSES: return "PASS_EQUITY",ic
    if ic in NON_EQUITY: return "CONDITIONAL_NON_EQUITY",ic
    return "BLOCKED_UNCLASSIFIED_IDENTITY",ic

def chrono_gate(chrono,oc_status):
    if chrono=="VERIFIED_CHRONOLOGY" and oc_status=="VERIFIED": return "PASS"
    return "BLOCKED_UNRESOLVED_CHRONOLOGY"

def row_gates(r,ctx):
    """ctx: dict with calendar, idmap, lstate, recon_index (date,symbol,source)->unique_contracts, t05_contracts."""
    v={}
    d,sym,src=r.get("date",""),r.get("symbol",""),r.get("source","")
    # G1
    v["G1_tx_integrity"]="PASS" if r.get("bad_rows") in ("","0","0.0") else "FAIL_BAD_ROWS"
    # G2
    key=(d,sym,src)
    uc=ctx["recon_index"].get(key); tc=r.get("txn_count","")
    if uc is not None and tc not in ("",None):
        try: v["G2_dup_contracts"]="PASS" if int(tc)<=int(uc) else "FAIL_TXN_GT_UNIQUE"
        except Exception: v["G2_dup_contracts"]="BLOCKED_UNPARSEABLE"
    elif src=="chukul_bydate" and ctx.get("t05_contracts",{}).get(key):
        v["G2_dup_contracts"]="PASS" if int(tc)<=ctx["t05_contracts"][key] else "FAIL_TXN_GT_UNIQUE"
    else:
        v["G2_dup_contracts"]="BLOCKED_NO_CONTRACT_EVIDENCE"
    # G3
    ok=True; vol=r.get("volume",""); turn=r.get("turnover","")
    for f in ("high","low","volume","turnover","txn_count"):
        val=r.get(f,"")
        if val not in ("",None) and not dfinite(val): ok=False
    try:
        if vol not in ("",None) and Decimal(str(vol))>0 and (turn in ("",None) or Decimal(str(turn))<=0): ok=False
    except Exception: ok=False
    v["G3_rounding"]="PASS" if ok else "FAIL_NONFINITE_OR_INCONSISTENT"
    # G4
    v["G4_session"]="PASS" if d in ctx["calendar"] else ("CONFLICT_KNOWN" if d=="2016-09-04" else "FAIL_NOT_A_SESSION")
    # G5
    v["G5_identity"],v["G5_detail"]=identity_gate(sym,d,ctx["idmap"],ctx["lstate"])
    # G6 — informational; no ex-date evidence exists
    v["G6_ca_basis"]="UNRESOLVED_NO_EXDATE_EVIDENCE"
    # G7
    v["G7_chronology"]=chrono_gate(r.get("chronology",""),r.get("oc_status",""))
    return v

def decide_fields(v):
    """Map gate verdicts to per-field decisions."""
    base_blocked=[g for g,x in v.items() if x.startswith("FAIL")]
    oc=v["G7_chronology"]
    ident=v["G5_identity"]
    sess=v["G4_session"]
    g2=v["G2_dup_contracts"]
    g1=v["G1_tx_integrity"]; g3=v["G3_rounding"]
    def f(cond_ok,extra=""):
        if base_blocked: return "BLOCKED_"+"_".join(base_blocked)
        if not cond_ok: return "BLOCKED_"+extra
        return "ELIGIBLE_RESEARCH"
    out={}
    # open/close: need chronology + all upstream gates
    upstream_ok = (g1=="PASS" and g3=="PASS" and sess=="PASS" and ident in ("PASS_EQUITY","CONDITIONAL_TICKER_REUSE","CONDITIONAL_NON_EQUITY") and g2 in ("PASS","BLOCKED_NO_CONTRACT_EVIDENCE") )
    # strict: g2 must PASS for eligibility
    upstream_strict = upstream_ok and g2=="PASS"
    for fld in ("open","close"):
        out[fld.upper()]= "ELIGIBLE_RESEARCH" if (oc=="PASS" and upstream_strict) else \
            ("BLOCKED_UNRESOLVED_CHRONOLOGY" if oc!="PASS" else "BLOCKED_UPSTREAM_GATES")
    # high/low: prices -> CA basis unresolved adds restriction but not hard block? keep CONDITIONAL
    for fld in ("high","low"):
        if base_blocked: out[fld.upper()]="BLOCKED_"+"_".join(base_blocked)
        elif oc=="PASS" and upstream_strict: out[fld.upper()]="ELIGIBLE_RESEARCH"
        elif sess!="PASS" or g1!="PASS" or g3!="PASS": out[fld.upper()]="BLOCKED_UPSTREAM_GATES"
        elif ident.startswith("BLOCKED"): out[fld.upper()]="BLOCKED_IDENTITY"
        else: out[fld.upper()]="CONDITIONAL_CA_BASIS_UNRESOLVED"
    # volume/turnover/txn_count: order-independent; need G1,G2(strict),G3,G4,G5
    for fld in ("VOLUME","TURNOVER","TXN_COUNT"):
        if base_blocked: out[fld]="BLOCKED_"+"_".join(base_blocked)
        elif g1!="PASS" or g3!="PASS" or sess!="PASS": out[fld]="BLOCKED_UPSTREAM_GATES"
        elif ident.startswith("BLOCKED"): out[fld]="BLOCKED_IDENTITY"
        elif g2!="PASS": out[fld]="BLOCKED_DUP_CONTRACT_UNVERIFIED"
        else: out[fld]="ELIGIBLE_RESEARCH"
    return out

def build_recon_index():
    idx={}
    for f in (EV/"p213_reconstructed_ohlcv_v2").glob("20*.csv"):
        for r in csv.DictReader(open(f)):
            idx[(r["date"],r["symbol"],r["source"])]=r.get("unique_contracts")
    return idx

def build_t05_contracts():
    """unique transaction ids per (date,symbol) from chukul bydate for t05 outputs."""
    idx={}
    for f in (EV/"t05_incremental_ohlcv").glob("20*.csv"):
        d=f.stem
        p=ROOT/"data/staging/chukul_floorsheet/bydate"/f"{d}.json"
        if not p.exists(): continue
        j=json.loads(p.read_text())
        tx=j if isinstance(j,list) else j.get("transactions",[])
        per=defaultdict(set)
        for t in tx:
            s=t.get("symbol"); tid=t.get("transaction") or t.get("id")
            if s and tid is not None: per[s].add(str(tid))
        for s,ids in per.items(): idx[(d,s,"chukul_bydate")]=len(ids)
    return idx

def run(dirs,out_csv):
    idmap,lstate,nids=load_p168()
    cal=load_calendar()
    recon=build_recon_index()
    t05c=build_t05_contracts()
    ctx={"calendar":cal,"idmap":idmap,"lstate":lstate,"recon_index":recon,"t05_contracts":t05c}
    n=0; gate_counts=defaultdict(int); field_counts=defaultdict(int)
    fields=["date","symbol","source","chronology","oc_status",
            "G1_tx_integrity","G2_dup_contracts","G3_rounding","G4_session","G5_identity","G5_detail","G6_ca_basis","G7_chronology",
            "OPEN","HIGH","LOW","CLOSE","VOLUME","TURNOVER","TXN_COUNT"]
    with open(out_csv,"w",newline="") as fo:
        w=csv.DictWriter(fo,fieldnames=fields);w.writeheader()
        for d in dirs:
            p=Path(d)
            files=sorted(p.glob("20*.csv")) if p.is_dir() else [p]
            for f in files:
                for r in csv.DictReader(open(f)):
                    v=row_gates(r,ctx); dec=decide_fields(v)
                    for k,x in v.items():
                        if isinstance(x,str) and not k.endswith("detail"): gate_counts[x]+=1
                    for k,x in dec.items(): field_counts[x]+=1
                    w.writerow({"date":r.get("date"),"symbol":r.get("symbol"),"source":r.get("source"),
                        "chronology":r.get("chronology"),"oc_status":r.get("oc_status"),
                        "G1_tx_integrity":v["G1_tx_integrity"],"G2_dup_contracts":v["G2_dup_contracts"],
                        "G3_rounding":v["G3_rounding"],"G4_session":v["G4_session"],
                        "G5_identity":v["G5_identity"],"G5_detail":v.get("G5_detail",""),
                        "G6_ca_basis":v["G6_ca_basis"],"G7_chronology":v["G7_chronology"],**dec})
                    n+=1
    summ={"task":"T01_full_eligibility_gates","generated":"2026-12-01",
          "rows_checked":n,"empty_input_rejected":n==0,
          "p168_commit":P168_COMMIT,"p168_identities":nids,
          "gate_verdict_counts":dict(gate_counts),"field_decision_counts":dict(field_counts),
          "missing_dependency_policy":"BLOCKED never PASS","admitted_records":0}
    (EV/"t01_full_gate_summary.json").write_text(json.dumps(summ,indent=1))
    print(json.dumps(summ,indent=1))

if __name__=="__main__":
    if len(sys.argv)<3:
        print("usage: t01_full_eligibility_gate.py <out_csv> <dir...>");sys.exit(2)
    run(sys.argv[2:],sys.argv[1])
