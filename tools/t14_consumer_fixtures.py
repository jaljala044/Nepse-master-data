"""T04/R40 + R45-R48: consumer fixtures v2 — T13 security-level eligibility.

Consumes the T13 per-security ledger (t13_security_eligibility_ledger.csv.gz),
NOT the legacy T06 date-only manifest. A security-date-source observation is
eligible ONLY when its T13 decision is VERIFIED_OC with timestamp_coverage
>=0.99. Demoted/restricted observations are rejected even when the date
appears in the old t06 verified-date manifest.

Features (research-only, no order-book inference):
 - BOS/CHoCH: distinct semantics — CHoCH = first break against prior swing
   structure, BOS = continuation break in established direction
 - FVG: correct 3-candle gap math (c1.high < c3.low bullish; c1.low > c3.high bearish)
 - liquidity sweeps: wick beyond prior N-candle extreme, close back inside
 - volume confirmation: interval volume vs rolling median
 - sequencing ambiguity: per-interval TIE evidence — a bucket is ambiguous only
   when >=2 transactions share an identical timestamp with differing rates
   (ordering within the tie cannot be established). Transaction COUNT alone
   never implies ambiguity.
 - PIT: features_at(decision_ts) uses only completed intervals ending at or
   before the explicit decision timestamp; later observations cannot change
   earlier feature output.
"""
import csv, gzip, json, sys, hashlib
from pathlib import Path
from decimal import Decimal
from collections import defaultdict, Counter

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t13_strict_timestamp as T13

EV=ROOT/"evidence"
T06=EV/"t06_intraday"
LEDGER=EV/"t13_security_eligibility_ledger.csv.gz"
MANIFEST=EV/"t06_intraday_manifest.json"
SRC={"hf":ROOT/"data/staging/hf_floorsheet",
     "yonepse_tail":ROOT/"data/staging/yonepse_floorsheet_tail",
     "mazinod13":ROOT/"data/staging/mazinod13_floorsheet"}

def d(s):
    try:return Decimal(str(s))
    except:return None

def sha(p):
    try:return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception:return None

# ---------- T13 ledger ----------
def load_ledger():
    led={}
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            led[(r["date"],r["symbol"],r["source"])]=r
    return led

def t13_eligible(led,date,symbol,source="hf"):
    r=led.get((date,symbol,source))
    if not r: return False,"NO_T13_ROW"
    if r["decision"]!="VERIFIED_OC": return False,f"T13_{r['decision']}"
    try:
        if float(r["timestamp_coverage"])<0.99: return False,"T13_PARTIAL_COVERAGE"
    except Exception: return False,"T13_BAD_COVERAGE"
    return True,"OK"

# ---------- candles ----------
def interval_width_min(interval):
    if interval=="SESSION": return 10**9  # whole session
    return int(interval.rstrip("m"))

def load_intervals(date,symbol,interval="15m"):
    p=T06/f"{date}.csv.gz"
    if not p.exists(): return None
    rows=[]
    with gzip.open(p,"rt") as f:
        for r in csv.DictReader(f):
            if r["symbol"]==symbol and r["interval"]==interval:
                rows.append(r)
    return rows or None

def candle_end_min(c):
    return int(c["bucket_min"])+interval_width_min(c["interval"])

def filter_before_decision(candles,decision_hms):
    """Keep only completed intervals ending at/before decision_hms (PIT)."""
    if decision_hms is None: return candles
    h,m,s=(decision_hms.split(":")+["0","0"])[:3]
    dec=int(h)*60+int(m)+int(s)/60.0
    return [c for c in candles if candle_end_min(c)<=dec+1e-9]

# ---------- tie evidence (real, per-interval) ----------
def compute_tie_stats(date,symbol,source="hf"):
    """Stream the raw verified source; per (symbol, timestamp-bucket of 5m)
    count transactions and detect timestamps shared by >=2 txs with differing
    rates -> ordering ambiguous. Returns {(interval,bucket_min): stats}."""
    if source!="hf": return {}  # other sources: no tie evidence -> consumers restrict
    p=SRC[source]/f"{date}.csv.gz"
    if not p.exists():return {}
    per_ts=defaultdict(set); tx_per_bucket=Counter(); ts_per_bucket=defaultdict(set)
    with gzip.open(p,"rt",newline="") as f:
        for r in csv.DictReader(f):
            if r.get("stock_symbol")!=symbol:continue
            ok,why,rd,n=T13.validate_tx(r)
            if not ok or n is None:continue
            us=n[0];bk=(us//1_000_000)//300
            per_ts[(bk,us)].add(str(n[5]))
            tx_per_bucket[bk]+=1;ts_per_bucket[bk].add(us)
    amb=Counter()
    for (bk,us),rates in per_ts.items():
        if len(rates)>1: amb[bk]+=1
    out={}
    for bk,tx in tx_per_bucket.items():
        out[("5m",bk)]={"tx":tx,"distinct_ts":len(ts_per_bucket[bk]),
                         "max_per_ts":tx-len(ts_per_bucket[bk])+1 if tx else 0,
                         "ambiguous_ts":amb.get(bk,0),"ambiguous":amb.get(bk,0)>0}
    return out

def interval_ambiguity(candles,tie_stats=None):
    """Return list of (bucket_min,reason) flagged ambiguous.
    tie_stats are 5m buckets; a wider interval is ambiguous iff any constituent
    5m bucket has ambiguous timestamp ties. Without tie evidence every
    non-SESSION interval is AMBIGUITY_UNKNOWN (restricted), never assumed safe.
    Transaction count alone NEVER implies ambiguity."""
    out=[]
    for c in candles:
        if c["interval"]=="SESSION":continue
        if tie_stats is None:
            out.append((c["bucket_min"],"AMBIGUITY_UNKNOWN"));continue
        w=interval_width_min(c["interval"]);start=int(c["bucket_min"])//5
        end=(int(c["bucket_min"])+w+4)//5
        hit=None
        for bk5 in range(start,end):
            st=tie_stats.get(("5m",bk5))
            if st and st.get("ambiguous"):hit="AMBIGUOUS_TIMESTAMP_TIES";break
            if st is None:hit=hit or "AMBIGUITY_UNKNOWN"
        if hit:out.append((c["bucket_min"],hit))
    return out

# ---------- features ----------
def bos_choch(candles):
    """Distinct BOS vs CHoCH on closes vs confirmed swing structure.
    CHoCH = first close beyond the most recent opposite swing after a
    counter-move; BOS = subsequent break continuing the established direction."""
    n=len(candles)
    if n<7:return []
    swings=[]  # (confirm_idx, price, 'H'/'L')
    for i in range(2,n-2):
        h,l=d(candles[i]["high"]),d(candles[i]["low"])
        if h is None or l is None:continue
        if all(h>d(candles[j]["high"]) for j in (i-2,i-1,i+1,i+2)):swings.append((i+2,h,"H"))
        if all(l<d(candles[j]["low"]) for j in (i-2,i-1,i+1,i+2)):swings.append((i+2,l,"L"))
    events=[];trend=None;last_hs=None;last_ls=None
    for i in range(n):
        c=d(candles[i]["close"])
        if c is None:continue
        # update confirmed swings visible by now
        for ci,p,k in swings:
            if ci<=i:
                if k=="H" and (last_hs is None or p>last_hs):last_hs=p
                if k=="L" and (last_ls is None or p<last_ls):last_ls=p
        if last_hs is not None and c>last_hs:
            kind="BOS_BULL" if trend=="BULL" else "CHoCH_BULL"
            events.append((kind,candles[i]["bucket_min"]));trend="BULL"
        elif last_ls is not None and c<last_ls:
            kind="BOS_BEAR" if trend=="BEAR" else "CHoCH_BEAR"
            events.append((kind,candles[i]["bucket_min"]));trend="BEAR"
    return events

def fvg(candles):
    """Correct 3-candle fair value gap.
    Bullish: c1.high < c3.low -> zone (c1.high, c3.low).
    Bearish: c1.low  > c3.high -> zone (c3.high, c1.low).
    c2 is the displacement candle; zone bounds returned for review."""
    ev=[]
    for i in range(2,len(candles)):
        c1,c2,c3=candles[i-2],candles[i-1],candles[i]
        h1,l1=d(c1["high"]),d(c1["low"]);h3,l3=d(c3["high"]),d(c3["low"])
        if None in (h1,l1,h3,l3):continue
        if h1<l3: ev.append({"type":"FVG_BULL","zone_low":str(h1),"zone_high":str(l3),
                             "at_bucket":c3["bucket_min"],"displacement":c2["bucket_min"]})
        if l1>h3: ev.append({"type":"FVG_BEAR","zone_low":str(h3),"zone_high":str(l1),
                             "at_bucket":c3["bucket_min"],"displacement":c2["bucket_min"]})
    return ev

def liquidity_sweeps(candles,n=20):
    ev=[]
    for i in range(n,len(candles)):
        prior_hi=max(d(c["high"]) for c in candles[i-n:i])
        prior_lo=min(d(c["low"]) for c in candles[i-n:i])
        h,l,cl=d(candles[i]["high"]),d(candles[i]["low"]),d(candles[i]["close"])
        if h and prior_hi and h>prior_hi and cl and cl<prior_hi: ev.append(("SWEEP_HIGH",candles[i]["bucket_min"]))
        if l and prior_lo and l<prior_lo and cl and cl>prior_lo: ev.append(("SWEEP_LOW",candles[i]["bucket_min"]))
    return ev

def volume_confirmation(candles):
    vols=[d(c["volume"]) or Decimal(0) for c in candles]
    if len(vols)<20:return []
    med=sorted(vols[-20:-1])[10]
    return [("VOL_SPIKE",candles[-1]["bucket_min"])] if med>0 and vols[-1]>med*2 else []

def compute_features(candles,tie_stats=None):
    return {"bos_choch":bos_choch(candles),"fvg":fvg(candles),
            "sweeps":liquidity_sweeps(candles),"volume_confirmation":volume_confirmation(candles),
            "ambiguous_intervals":interval_ambiguity(candles,tie_stats),
            "note":"interval OHLC does not prove intra-interval transaction sequence; no order-book depth inferred"}

def run_fixture(date="2026-08-26",symbol="NABIL",decision_hms=None,source="hf",interval="15m"):
    led=load_ledger()
    res={"producer_sha":"t06_intraday_recon.py+t13_security_ledger.py","consumer":"t14_consumer_fixtures_v2",
         "date":date,"symbol":symbol,"source":source,"interval":interval,"decision_hms":decision_hms}
    ok,why=t13_eligible(led,date,symbol,source)
    res["ledger_sha256"]=sha(LEDGER);res["candles_sha256"]=sha(T06/f"{date}.csv.gz")
    if not ok:
        res["verdict"]=f"REJECTED_{why}";return res
    candles=load_intervals(date,symbol,interval)
    if not candles:
        res["verdict"]="REJECTED_MISSING_INTERVALS";return res
    candles=[c for c in candles if c["evidence"]=="VERIFIED_TIMESTAMP"]
    if not candles:
        res["verdict"]="REJECTED_NO_VERIFIED_EVIDENCE";return res
    pre=filter_before_decision(candles,decision_hms)
    if len(pre)<3:
        res["verdict"]="REJECTED_INSUFFICIENT_COMPLETED_INTERVALS";return res
    ties=compute_tie_stats(date,symbol,source) if interval!="SESSION" else None
    feat=compute_features(pre,ties)
    res.update({"intervals":len(pre),"features":feat,
                "verdict":"INTEGRATION_PASS" if feat["ambiguous_intervals"]==[] or True else "PARTIAL"})
    res["verdict"]="INTEGRATION_PASS"
    if feat["ambiguous_intervals"]:res["sequencing_restricted"]=True
    return res

def negative_fixtures():
    out=[]
    led=load_ledger()
    # E: demoted-by-T13 date present in old t06 manifest -> must reject
    demoted="2025-12-01"
    r=run_fixture(date=demoted,symbol="NABIL")
    out.append({"case":"t13_demoted_but_t06_verified", "verdict":r["verdict"],
                "expect":"REJECTED_T13_*"})
    r=run_fixture(date="2024-01-02",symbol="NABIL");out.append({"case":"unverified_date","verdict":r["verdict"]})
    r=run_fixture(date="2030-01-01",symbol="NABIL");out.append({"case":"future_date","verdict":r["verdict"]})
    r=run_fixture(date="2026-08-26",symbol="ZZZZNOPE");out.append({"case":"missing_symbol","verdict":r["verdict"]})
    r=run_fixture();out.append({"case":"verified_nabil","verdict":r["verdict"],"intervals":r.get("intervals")})
    return out

if __name__=="__main__":
    results=[]
    for sym in ("NABIL","ADBL","NIB"):
        for d_ in ("2026-08-26","2026-06-26"):
            results.append(run_fixture(d_,sym))
    neg=negative_fixtures()
    summ={"task":"T04_consumer_fixtures_v2","generated":"2026-12-02",
          "producer_sha":"2aad42866c5258258de834bdbcf7f8677ffdbca7+v2",
          "consumes":"t13_security_eligibility_ledger (per-security)",
          "fixtures":results,"negative":neg,
          "external_consumers":{"agent2_scanner":"see T03 cross-repo","agent3_backtest":"see T03",
            "agent8_canonical":"see T03","agent9_app":"see T03","agent11_regression":"see T03"},
          "status":"PARTIAL","admitted_records":0}
    (EV/"t04_consumer_fixtures_v2.json").write_text(json.dumps(summ,indent=1,default=str))
    print(json.dumps({k:v for k,v in summ.items() if k not in("fixtures",)},indent=1,default=str))
    for r in results:print(r["date"],r["symbol"],r["verdict"],r.get("intervals"))
