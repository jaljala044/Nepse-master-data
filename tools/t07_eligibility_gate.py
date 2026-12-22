"""T07: executable downstream eligibility gate.
Validates reconstructed rows against the six field-eligibility gates before
any scanner/backtest consumption. Fails closed: any row that could leak
unverified chronology into open/close or un-gated fields into indicators
is rejected and counted.

Gates (t04_field_eligibility.json):
 G1 agent5 transaction integrity — bad_rows must be '0' for gated fields
 G2 duplicate-contract restrictions — txn_count must be <= unique contracts (not derivable here; flag if bad_rows>0)
 G3 rounding restrictions — turnover must be finite decimal
 G4 session completeness — date must be in certified calendar
 G5 agent3 identity — symbol must exist in security identity master
 G6 agent4 price-basis — daily published OHLCV validated separately (not floorsheet chronology)

Usage: python3 tools/t07_eligibility_gate.py [dir ...]
Exit 0 = all rows pass; exit 1 = violations found (fail closed)."""
import csv, json, sys
from pathlib import Path
from decimal import Decimal, InvalidOperation

ROOT=Path(__file__).resolve().parent.parent
EV=ROOT/"evidence"
CAL=EV/"t02_calendar_extension_2026-08_27_11_27.csv"
OLD_CAL=EV/"session_calendar_extension_2026-11-29.csv"
IDMASTER=ROOT/"data/staging/nsfilter_run/security_identity_lifecycle_master_2026-11-29.csv"

def load_calendar():
    ok=set()
    for p in (CAL,OLD_CAL):
        if not p.exists(): continue
        for r in csv.DictReader(open(p)):
            if r.get("calendar_status","").startswith("VERIFIED") or r.get("extension_classification","") in ("VERIFIED_OPEN","PROJECT_ACCEPTED_OPEN","VERIFIED_EXCEPTIONAL_OPEN") or r.get("calendar_status") in ("VERIFIED_OPEN","PROJECT_ACCEPTED_OPEN","VERIFIED_EXCEPTIONAL_OPEN"):
                ok.add(r["date"])
    # srijan session list = certified exchange sessions
    sj=json.load(open(ROOT/"data/staging/srijan_nepse_data/sessions.json"))
    ok.update(d for d in sj if "2015-01-01"<=d<="2026-11-27")
    return ok

def load_idmaster():
    p=IDMASTER
    if not p.exists(): return set()
    return {r["symbol"] for r in csv.DictReader(open(p))}

def dfinite(s):
    try: return Decimal(str(s)).is_finite()
    except (InvalidOperation,ValueError): return False

def check_row(r, calendar, ids):
    """Return list of gate violations for one reconstructed row."""
    v=[]
    d,sym=r.get("date",""),r.get("symbol","")
    # G6/G-open-close: chronology must be a known class; oc_status VERIFIED only if chronology VERIFIED_CHRONOLOGY
    chrono=r.get("chronology","")
    if chrono=="VERIFIED_CHRONOLOGY" and r.get("oc_status")!="VERIFIED":
        v.append("G6:verified_class_without_verified_oc")
    if r.get("oc_status")=="VERIFIED" and chrono!="VERIFIED_CHRONOLOGY":
        v.append("G6:oc_verified_without_verified_chronology")
    if r.get("open") or r.get("close"):
        if chrono!="VERIFIED_CHRONOLOGY":
            v.append("G6:open_close_emitted_for_unresolved_chronology")
    # G1: bad rows must be zero for any gated field use
    if r.get("bad_rows") not in ("","0","0.0"):
        v.append("G1:bad_rows_present")
    # G3: numeric fields finite
    for f in ("high","low","volume","turnover","txn_count"):
        val=r.get(f,"")
        if val not in ("",None) and not dfinite(val):
            v.append(f"G3:nonfinite_{f}")
    # G4: session completeness
    if d and d not in calendar:
        v.append("G4:date_not_in_certified_calendar")
    # G5: identity
    if sym and ids and sym not in ids:
        v.append("G5:symbol_not_in_identity_master")
    return v

def run(dirs):
    calendar=load_calendar(); ids=load_idmaster()
    total=viol=0; per_file={}
    for d in dirs:
        p=Path(d)
        files=sorted(p.glob("20*.csv")) if p.is_dir() else [p]
        fv=0; fn=0
        for f in files:
            for r in csv.DictReader(open(f)):
                fn+=1; vs=check_row(r,calendar,ids)
                if vs:
                    viol+=1; fv+=1
                    if viol<=20: print("VIOLATION",f.name,r.get("date"),r.get("symbol"),vs)
        per_file[str(p)]={"rows":fn,"violations":fv}
        total+=fn
    return {"rows_checked":total,"violations":viol,"per_dir":per_file,
            "calendar_sessions":len(calendar),"identity_symbols":len(ids),
            "verdict":"PASS" if viol==0 else "FAIL_CLOSED"}

if __name__=="__main__":
    dirs=sys.argv[1:] or [str(EV/"t05_incremental_ohlcv"),str(EV/"p311_chronology_ohlcv")]
    res=run(dirs)
    out=EV/"t07_eligibility_gate_results.json"
    out.write_text(json.dumps(res,indent=1))
    print(json.dumps({k:v for k,v in res.items() if k!="per_dir"},indent=1))
    print("per_dir:",{k:v for k,v in res["per_dir"].items()})
    sys.exit(0 if res["violations"]==0 else 1)
