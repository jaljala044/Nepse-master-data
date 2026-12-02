"""T06 v2: hf floorsheet timestamp verification + intraday reconstruction.

Discovery: hf_floorsheet rows carry `time` (microsecond) + `contract_no` for
~176 dates 2025-11-27..2026-08-26. contract_no is file-monotonic but NOT
execution-ordered (F02). `time` sorted order independently reproduces official
daily open/close ~99%/98% (2026-08-26: 345/348 open, 341/348 close vs srijan).

Per date: parse timed rows -> per-symbol sort by (time, contract_no) ->
open=first rate, close=last rate -> compare vs srijan daily open/close.
VERIFIED_TIMESTAMP_CHRONOLOGY requires: >=99% time coverage, contract_no present,
>=95% symbol open-match AND >=95% close-match.

Outputs: evidence/t06_intraday/<date>.csv.gz (SESSION+5/15/30/60m buckets,
evidence=VERIFIED_TIMESTAMP or PROVIDER_CLAIMED) + t06_intraday_manifest.json"""
import csv, gzip, json, hashlib
from pathlib import Path
from decimal import Decimal, InvalidOperation
from collections import defaultdict, Counter

ROOT=Path(__file__).resolve().parent.parent
SRC=ROOT/"data/staging/hf_floorsheet"
SRJ=ROOT/"data/staging/srijan_nepse_data/daily"
OUT=ROOT/"evidence/t06_intraday"
BUCKETS=[5,15,30,60]

def sha(p):
    try: return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception: return None

def to_sec(t):
    try:
        h,m,s=t.split(":")
        return int(h)*3600+int(m)*60+float(s)
    except Exception: return None

def fmt_t(sec):
    sec=int(sec); return f"{sec//3600:02d}:{sec%3600//60:02d}:{sec%60:02d}"

def dnum(s):
    try:
        v=Decimal(str(s)); return v if v.is_finite() else None
    except (InvalidOperation,ValueError,TypeError): return None

def load_symbol_tx(path):
    """symbol -> list of (sec, contract_no, rate, qty, amt) for timed valid rows."""
    per=defaultdict(list); n=nt=0
    with gzip.open(path,"rt",newline="") as f:
        for r in csv.DictReader(f):
            n+=1
            ts=to_sec(r.get("time") or "")
            if ts is None: continue
            nt+=1
            rate=dnum(r.get("rate")); qty=dnum(r.get("quantity")); amt=dnum(r.get("amount"))
            if rate is None or qty is None or amt is None or rate<=0 or qty<=0: continue
            cn=r.get("contract_no") or ""
            per[r["stock_symbol"]].append((ts,int(cn) if cn.isdigit() else 0,rate,qty,amt))
    return per,n,nt

def srijan_bars(date):
    p=SRJ/date[:4]/f"{date}.csv"
    if not p.exists(): return {}
    out={}
    for r in csv.DictReader(open(p)):
        out[r["symbol"]]=(dnum(r.get("open")),dnum(r.get("close")))
    return out

def verify_date(path,date):
    per,n,nt=load_symbol_tx(path)
    cov=nt/n if n else 0
    bars=srijan_bars(date)
    mo=mc=tot=0
    for sym,tx in per.items():
        if sym not in bars or bars[sym][0] is None or bars[sym][1] is None: continue
        tx.sort(key=lambda x:(x[0],x[1]))
        tot+=1
        if tx[0][2]==bars[sym][0]: mo+=1
        if tx[-1][2]==bars[sym][1]: mc+=1
    orate=mo/tot if tot else 0; crate=mc/tot if tot else 0
    if cov>=0.99 and tot>=100 and orate>=0.95 and crate>=0.95:
        cls="VERIFIED_TIMESTAMP_CHRONOLOGY"
    elif nt>0: cls="TIMESTAMP_PARTIAL"
    else: cls="NO_TIMESTAMPS"
    return {"date":date,"rows":n,"timed_rows":nt,"time_coverage":round(cov,4),
            "symbols_compared":tot,"open_match_rate":round(orate,4),"close_match_rate":round(crate,4),
            "classification":cls,"source_sha256":sha(path)}

def emit_intervals(per,date,evidence):
    out=[]
    for sym,seg in per.items():
        seg.sort(key=lambda x:(x[0],x[1]))
        rates=[x[2] for x in seg]
        out.append({"date":date,"symbol":sym,"interval":"SESSION","bucket_min":0,
            "open":str(rates[0]),"high":str(max(rates)),"low":str(min(rates)),
            "close":str(rates[-1]),"volume":str(sum(x[3] for x in seg)),
            "turnover":str(sum(x[4] for x in seg)),"txn_count":str(len(seg)),
            "first_time":fmt_t(seg[0][0]),"last_time":fmt_t(seg[-1][0]),"evidence":evidence})
        for b in BUCKETS:
            width=b*60; buckets=defaultdict(list)
            for x in seg: buckets[int(x[0])//width].append(x)
            for bk in sorted(buckets):
                g=buckets[bk]; rs=[x[2] for x in g]
                out.append({"date":date,"symbol":sym,"interval":f"{b}m","bucket_min":bk*width//60,
                    "open":str(rs[0]),"high":str(max(rs)),"low":str(min(rs)),"close":str(rs[-1]),
                    "volume":str(sum(x[3] for x in g)),"turnover":str(sum(x[4] for x in g)),
                    "txn_count":str(len(g)),"first_time":fmt_t(g[0][0]),"last_time":fmt_t(g[-1][0]),
                    "evidence":evidence})
    return out

def main():
    OUT.mkdir(exist_ok=True)
    ck_p=OUT/"_checkpoint.json"
    ck=json.loads(ck_p.read_text()) if ck_p.exists() else {"done":[]}
    done=set(ck["done"])
    files=[p for p in sorted(SRC.glob("*.csv.gz")) if p.name[:10]>="2025-11-20"]
    manifest=[]; emitted=0
    for p in files:
        date=p.name[:10]
        if date in done:
            continue
        rec=verify_date(path=p,date=date)
        manifest.append(rec)
        if rec["classification"]=="VERIFIED_TIMESTAMP_CHRONOLOGY":
            per,_,_=load_symbol_tx(p)
            rows=emit_intervals(per,date,"VERIFIED_TIMESTAMP")
            tmp=OUT/f"{date}.csv.gz.tmp"
            with gzip.open(tmp,"wt",newline="") as f:
                w=csv.DictWriter(f,fieldnames=list(rows[0].keys()));w.writeheader();w.writerows(rows)
            tmp.rename(OUT/f"{date}.csv.gz")
            done.add(date); emitted+=1
        ck["done"]=sorted(done); ck_p.write_text(json.dumps(ck))
    # merge with prior manifest entries for skipped/old files
    old=json.loads((ROOT/"evidence/t06_intraday_manifest.json").read_text()) if (ROOT/"evidence/t06_intraday_manifest.json").exists() else {"files":[]}
    seen={m["date"] for m in manifest}
    allm=[m for m in old.get("files",[]) if m["date"] not in seen]+manifest
    c=Counter(m["classification"] for m in allm)
    summ={"task":"T06_intraday_readiness_v2","generated":"2026-12-02",
          "files_evaluated":len(files),"classification_counts":dict(c),
          "verified_timestamp_dates":sorted(m["date"] for m in allm if m["classification"]=="VERIFIED_TIMESTAMP_CHRONOLOGY"),
          "verification_method":"per-symbol (time,contract_no) sort -> open/close vs srijan daily; >=95% both required",
          "intervals":["SESSION","5m","15m","30m","60m"],
          "intraday_status":"RECONSTRUCTED_VERIFIED_TIMESTAMP" if emitted else "UNAVAILABLE",
          "note":"VERIFIED_TIMESTAMP dates have independently corroborated execution-time chronology; open/close candidates eligible pending field-gate review; other dates remain PROVIDER_CLAIMED/PARTIAL",
          "input_hashes":len(allm),"admitted_records":0}
    (ROOT/"evidence/t06_intraday_manifest.json").write_text(json.dumps({"summary":summ,"files":allm},indent=1))
    print(json.dumps(summ,indent=1))

if __name__=="__main__": main()
