"""T04/R40 + R45-R48 + R52-R61: consumer fixtures v3 — T13 security-level
eligibility with certified decision timestamps and T13-regenerated candles.

Consumes:
 - t13_security_eligibility_ledger.csv.gz (per-security decisions)
 - t17_intraday/<date>__<source>.csv.gz (candles regenerated ONLY from
   T13-accepted transactions; rounding-review txs excluded; per-file SHA-256
   pinned in t17_intraday_manifest.json and VERIFIED on load)

Hard rules:
 - certified features REQUIRE an explicit timezone-aware decision timestamp
   (ISO-8601 with offset, e.g. 2026-08-26T15:30:00+05:45). Missing, malformed
   or future timestamps block certification.
 - timestamp_coverage must be finite and within [0,1].
 - conflicting ledger rows (same date+symbol+source, differing content)
   quarantine the key — never silent overwrite.
 - candles are bound to (date, symbol, source, interval file SHA-256).
 - legacy t06_intraday candles are NEVER assumed to satisfy T13 rules.
 - verdict is never unconditional: PASS only when all gates hold; ambiguous
   sequencing yields PASS_WITH_RESTRICTIONS.
"""
import csv, gzip, json, sys, hashlib, math, statistics, subprocess
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone
from collections import defaultdict, Counter

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t13_strict_timestamp as T13

EV=ROOT/"evidence"
T17=EV/"t17_intraday"
T17_MANIFEST=EV/"t17_intraday_manifest.json"
LEDGER=EV/"t13_security_eligibility_ledger.csv.gz"
T06_MANIFEST=EV/"t06_intraday_manifest.json"   # legacy — eligibility only, never candle source
SRC={"hf":ROOT/"data/staging/hf_floorsheet",
     "yonepse_tail":ROOT/"data/staging/yonepse_floorsheet_tail",
     "mazinod13":ROOT/"data/staging/mazinod13_floorsheet"}
NPT=timezone(__import__("datetime").timedelta(hours=5,minutes=45))

def d(s):
    try:
        v=Decimal(str(s))
        return v if v.is_finite() else None
    except Exception:return None

def sha(p):
    try:return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception:return None

# ---------------- decision timestamp ----------------
def parse_decision_ts(value,now=None):
    """Require explicit tz-aware ISO-8601. Returns (datetime_utc, npt_minutes)|error."""
    if value is None or not str(value).strip(): return None,"decision_timestamp_missing"
    try:
        dt=datetime.fromisoformat(str(value).replace("Z","+00:00"))
    except ValueError:
        return None,"decision_timestamp_malformed"
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None,"decision_timestamp_not_timezone_aware"
    dt=dt.astimezone(timezone.utc)
    now=now or datetime.now(timezone.utc)
    if dt>now: return None,"decision_timestamp_in_future"
    npt=dt.astimezone(NPT)
    return dt,int(npt.hour)*60+int(npt.minute)+npt.second/60.0

# ---------------- ledger ----------------
def load_ledger():
    """Returns (rows dict, conflicted key set). Conflicting duplicate rows for
    the same (date,symbol,source) quarantine the key."""
    led={};conf=set()
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            k=(r["date"],r["symbol"],r["source"])
            if k in led and led[k]!=r: conf.add(k)
            else: led[k]=r
    return led,conf

def t13_eligible(led,conf,date,symbol,source="hf"):
    k=(date,symbol,source)
    if k in conf: return False,"LEDGER_CONFLICT"
    r=led.get(k)
    if not r: return False,"NO_T13_ROW"
    if r["decision"]!="VERIFIED_OC": return False,f"T13_{r['decision']}"
    try:
        cov=float(r["timestamp_coverage"])
        if not math.isfinite(cov) or cov<0.0 or cov>1.0: return False,"T13_BAD_COVERAGE"
        if cov<0.99: return False,"T13_PARTIAL_COVERAGE"
    except (TypeError,ValueError): return False,"T13_BAD_COVERAGE"
    return True,"OK"

# ---------------- T17 candles ----------------
def load_t17_manifest():
    if not T17_MANIFEST.exists(): return None
    return json.loads(T17_MANIFEST.read_text())

def load_candles(date,symbol,source="hf",interval="15m",expected_sha=None):
    """Load T17-regenerated candles; VERIFY file sha256 against manifest.
    Missing manifest -> MANIFEST_MISSING (case R62-A)."""
    man=load_t17_manifest()
    if man is None: return None,"MANIFEST_MISSING"
    key=f"{date}__{source}"
    entry=man.get("files",{}).get(key)
    if entry is None: return None,"MANIFEST_ENTRY_MISSING"   # R69-A
    p=T17/f"{key}.csv.gz"
    if not p.exists(): return None,"MISSING_CANDLE_FILE"
    actual=sha(p)
    want=expected_sha or entry.get("sha256")
    if not want: return None,"MANIFEST_HASH_MISSING"          # R69-A
    if actual!=want: return None,"CANDLE_HASH_MISMATCH"
    # R70-B: also verify the ORIGINAL SOURCE bytes hash when the manifest pins it
    src_sha=entry.get("source_sha256")
    if src_sha:
        sp=SRC.get(source,Path("/nonexistent"))/ (f"{date}.csv.gz" if source=="hf" else f"{date}.json" if source=="yonepse_tail" else f"{date}.csv")
        if sha(sp)!=src_sha: return None,"SOURCE_HASH_MISMATCH"
    rows=[]
    with gzip.open(p,"rt") as f:
        for r in csv.DictReader(f):
            if r["symbol"]==symbol and r["interval"]==interval:
                rows.append(r)
    if not rows: return None,"NO_CANDLES_FOR_SYMBOL"
    return rows,None

def interval_width_min(interval):
    if interval=="SESSION": return 10**9
    return int(interval.rstrip("m"))

def candle_end_min(c):
    return int(c["bucket_min"])+interval_width_min(c["interval"])

def validate_candles(candles):
    """Authenticated order + geometry. Returns (ok, cleaned, reason).
    - sort by (bucket_min) authenticated chronological interval
    - reject duplicate (interval,bucket_min) rows
    - finite positive OHLC; geometry high>=max(o,c,l), low<=min(o,c,h)"""
    seen=set();clean=[]
    for c in candles:
        key=(c["interval"],c["bucket_min"])
        if key in seen: return False,None,"DUPLICATE_INTERVAL"
        seen.add(key)
        o,h,l,cl=(d(c[k]) for k in ("open","high","low","close"))
        if None in (o,h,l,cl) or min(o,h,l,cl)<=0: return False,None,"INVALID_OHLC"
        if h<l or h<max(o,cl) or l>min(o,cl): return False,None,"CANDLE_GEOMETRY"
        clean.append(c)
    clean.sort(key=lambda c:(int(c["bucket_min"]),c["interval"]))
    return True,clean,None

def contiguous_triples(candles,width_min):
    """Yield index i where candles[i-2..i] are contiguous (bucket step == width).
    Missing intermediate interval breaks contiguity -> no unsupported FVG."""
    for i in range(2,len(candles)):
        b=[int(candles[j]["bucket_min"]) for j in (i-2,i-1,i)]
        if b[1]-b[0]==width_min and b[2]-b[1]==width_min:
            yield i

def filter_before_decision(candles,decision_dt_npt):
    """R74-I: date-aware PIT. A candle is available iff its interval END
    instant (candle date + bucket end, NPT) is <= the decision instant.
    A decision on a LATER trading date keeps prior candles available — the
    intraday clock of the decision day must not truncate history."""
    out=[]
    for c in candles:
        w=interval_width_min(c["interval"])
        end_min=int(c["bucket_min"])+w
        hh,mm=divmod(end_min,60)
        end_dt=datetime.fromisoformat(c["date"]).replace(hour=hh%24,minute=mm%60,
            second=0,tzinfo=NPT) if w<10**8 else \
            datetime.fromisoformat(c["date"]).replace(hour=15,minute=15,tzinfo=NPT)
        if end_dt<=decision_dt_npt:out.append(c)
    return out

# ---------------- features (corrected math) ----------------
def bos_choch(candles):
    """Distinct BOS/CHoCH vs most recent CONFIRMED swing; no repeated break on
    an already-broken level; initial break = CHoCH (structure establishment,
    not BOS). Future-confirmed swings (confirm index > current) unused."""
    n=len(candles)
    if n<7:return [],[]
    events=[];restrictions=[]
    swings=[]  # (sid, confirm_idx, price, 'H'/'L') — sid = structure identity
    sid=0
    for i in range(2,n-2):
        h,l=d(candles[i]["high"]),d(candles[i]["low"])
        if h is None or l is None:continue
        if all(h>d(candles[j]["high"]) for j in (i-2,i-1,i+1,i+2)):swings.append((sid,i+2,h,"H"));sid+=1
        if all(l<d(candles[j]["low"]) for j in (i-2,i-1,i+1,i+2)):swings.append((sid,i+2,l,"L"));sid+=1
    # R74-H: structure IDENTITY determines eligibility — a newer swing at the
    # same price is a different structure and may be broken again.
    trend=None;broken_hi_id=None;broken_lo_id=None
    last_hi=None;last_hi_id=None;last_lo=None;last_lo_id=None
    for i in range(n):
        c=d(candles[i]["close"])
        if c is None:continue
        for s_id,ci,p,k in swings:
            if ci<=i:  # only swings confirmed at or before this candle
                if k=="H": last_hi,last_hi_id=p,s_id
                if k=="L": last_lo,last_lo_id=p,s_id
        bull=last_hi is not None and c>last_hi
        bear=last_lo is not None and c<last_lo
        if bull and last_hi_id!=broken_hi_id:
            kind="BOS_BULL" if trend=="BULL" else "CHoCH_BULL"
            events.append((kind,int(candles[i]["bucket_min"])))
            broken_hi_id=last_hi_id;trend="BULL"
        elif bear and last_lo_id!=broken_lo_id:
            kind="BOS_BEAR" if trend=="BEAR" else "CHoCH_BEAR"
            events.append((kind,int(candles[i]["bucket_min"])))
            broken_lo_id=last_lo_id;trend="BEAR"
    return events,restrictions

def fvg(candles,width_min):
    """Correct 3-candle FVG over CONTIGUOUS intervals only.
    Bullish: c1.high < c3.low -> zone (c1.high, c3.low).
    Bearish: c1.low  > c3.high -> zone (c3.high, c1.low)."""
    ev=[]
    for i in contiguous_triples(candles,width_min):
        c1,c3=candles[i-2],candles[i]
        h1,l1=d(c1["high"]),d(c1["low"]);h3,l3=d(c3["high"]),d(c3["low"])
        if None in (h1,l1,h3,l3):continue
        if h1<l3: ev.append({"type":"FVG_BULL","zone_low":str(h1),"zone_high":str(l3),
                             "at_bucket":c3["bucket_min"]})
        if l1>h3: ev.append({"type":"FVG_BEAR","zone_low":str(h3),"zone_high":str(l1),
                             "at_bucket":c3["bucket_min"]})
    return ev

def liquidity_sweeps(candles,n=20):
    ev=[]
    for i in range(n,len(candles)):
        window=candles[i-n:i]
        if len(window)<n:continue
        prior_hi=max(d(c["high"]) for c in window);prior_lo=min(d(c["low"]) for c in window)
        h,l,cl=d(candles[i]["high"]),d(candles[i]["low"]),d(candles[i]["close"])
        if None in (h,l,cl,prior_hi,prior_lo):continue
        if h>prior_hi and cl<prior_hi: ev.append(("SWEEP_HIGH",int(candles[i]["bucket_min"])))
        if l<prior_lo and cl>prior_lo: ev.append(("SWEEP_LOW",int(candles[i]["bucket_min"])))
    return ev

def volume_confirmation(candles):
    """Actual rolling median of last 20 interval volumes; missing volume ->
    feature UNAVAILABLE (not zero)."""
    vols=[d(c.get("volume")) for c in candles[-20:]]
    if len(vols)<20 or any(v is None for v in vols): return "UNAVAILABLE"
    med=statistics.median(vols[:-1]) if len(vols)>1 else vols[0]
    last=vols[-1]
    return [("VOL_SPIKE",int(candles[-1]["bucket_min"]))] if med>0 and last>med*2 else []

def compute_features(candles,interval,tie_stats=None):
    """candles must be pre-validated (sorted, geometry-ok, PIT-filtered)."""
    w=interval_width_min(interval)
    events,restr=bos_choch(candles)
    amb=interval_ambiguity(candles,tie_stats)
    seq_restricted={b for b,_ in amb}
    # sequencing-dependent signals restricted where ambiguity present
    sweeps=liquidity_sweeps(candles)
    if amb:
        # R62-D: sweeps inside ambiguous intervals are REMOVED — an empty
        # result is correct, never fall back to unrestricted signals.
        sweeps=[s for s in sweeps if int(s[1]) not in seq_restricted]
    return {"bos_choch":events,"fvg":fvg(candles,w),"sweeps":sweeps,
            "volume_confirmation":volume_confirmation(candles),
            "ambiguous_intervals":amb,
            "sequencing_restricted_features":["liquidity_sweeps"] if amb else [],
            "note":"interval OHLC does not prove intra-interval transaction sequence; no order-book depth inferred"}

def interval_ambiguity(candles,tie_stats=None):
    out=[]
    for c in candles:
        if c["interval"]=="SESSION":continue
        if tie_stats is None:
            out.append((int(c["bucket_min"]),"AMBIGUITY_UNKNOWN"));continue
        w=interval_width_min(c["interval"]);start=int(c["bucket_min"])//5
        end=(int(c["bucket_min"])+w+4)//5;hit=None
        for bk5 in range(start,end):
            st=tie_stats.get(("5m",bk5))
            if st and st.get("ambiguous"):hit="AMBIGUOUS_TIMESTAMP_TIES";break
            if st is None:hit=hit or "AMBIGUITY_UNKNOWN"
        if hit:out.append((int(c["bucket_min"]),hit))
    return out

# ---------------- fixture runner ----------------
def _git_head():
    try:return subprocess.run(["git","-C",str(ROOT),"rev-parse","HEAD"],capture_output=True,text=True).stdout.strip()
    except Exception:return ""

GIT_HEAD=_git_head()

def run_fixture(date="2026-08-26",symbol="NABIL",decision_ts=None,source="hf",
                interval="15m",expected_sha=None):
    led,conf=load_ledger()
    res={"producer_sha":GIT_HEAD,"consumer_sha":GIT_HEAD,
         "consumer":"t14_consumer_fixtures_v3","date":date,"symbol":symbol,
         "source":source,"interval":interval,"decision_ts":decision_ts}
    # A: decision timestamp REQUIRED and authenticated
    dt,dec_or_err=parse_decision_ts(decision_ts)
    if dt is None:
        res["verdict"]=f"REJECTED_{dec_or_err.upper()}";return res
    res["decision_ts_utc"]=dt.isoformat()
    # R62-B: decision must not precede the candle's trading date (NPT)
    npt_date=dt.astimezone(NPT).date().isoformat()
    if npt_date<date:
        res["verdict"]="REJECTED_DECISION_BEFORE_SESSION";return res
    ok,why=t13_eligible(led,conf,date,symbol,source)
    if not ok:
        res["verdict"]=f"REJECTED_{why}";return res
    candles,err=load_candles(date,symbol,source,interval,expected_sha)
    if err:
        res["verdict"]=f"REJECTED_{err}";return res
    candles=[c for c in candles if c.get("evidence")!="LEGACY_T06"]
    ok2,clean,reason=validate_candles(candles)
    if not ok2:
        res["verdict"]=f"REJECTED_{reason}";return res
    pre=filter_before_decision(clean,dt.astimezone(NPT))
    if len(pre)<3:
        res["verdict"]="REJECTED_INSUFFICIENT_COMPLETED_INTERVALS";return res
    ties=None
    if interval!="SESSION":
        ties=compute_tie_stats(date,symbol,source)  # may be {} -> unknown
    feat=compute_features(pre,interval,ties)
    res.update({"intervals":len(pre),"features":feat,
                "ledger_sha256":sha(LEDGER),
                "producer_module_sha256":sha(ROOT/"tools/t17_t13_candles.py"),
                "consumer_module_sha256":sha(ROOT/"tools/t14_consumer_fixtures.py"),
                "candle_file_sha256":sha(T17/f"{date}__{source}.csv.gz")})
    if feat["ambiguous_intervals"]:
        res["verdict"]="PASS_WITH_RESTRICTIONS"
    else:
        res["verdict"]="PASS"
    return res

def compute_tie_stats(date,symbol,source="hf"):
    """Per-5m-bucket timestamp-tie evidence from T13-accepted transactions only.
    {} means NO tie evidence -> consumers must treat sequencing as unknown."""
    if source!="hf":return {}
    p=SRC[source]/f"{date}.csv.gz"
    if not p.exists():return {}
    per_ts=defaultdict(set);tx_per_bucket=Counter();ts_per_bucket=defaultdict(set)
    with gzip.open(p,"rt",newline="") as f:
        for r in csv.DictReader(f):
            if r.get("stock_symbol")!=symbol:continue
            ok,why,rd,n=T13.validate_tx(r)
            if not ok or n is None or rd:continue   # exclude rounding-review
            us=n[0];bk=(us//1_000_000)//300
            per_ts[(bk,us)].add(str(n[5]))
            tx_per_bucket[bk]+=1;ts_per_bucket[bk].add(us)
    amb=Counter()
    for (bk,us),rates in per_ts.items():
        if len(rates)>1:amb[bk]+=1
    out={}
    for bk,tx in tx_per_bucket.items():
        out[("5m",bk)]={"tx":tx,"distinct_ts":len(ts_per_bucket[bk]),
            "ambiguous_ts":amb.get(bk,0),"ambiguous":amb.get(bk,0)>0}
    return out

def negative_fixtures():
    out=[]
    led,conf=load_ledger()
    # restricted-by-T13 symbol (dynamic) -> must reject even with valid decision ts
    target=None
    for (dt,sym,src),r in led.items():
        if r["decision"].startswith("RESTRICTED_") and sym!="__PAIR__":
            target=(dt,sym,src);break
    if target:
        dt,sym,src=target
        r=run_fixture(date=dt,symbol=sym,source=src,decision_ts=dt+"T18:00:00+05:45")
        out.append({"case":"t13_restricted_symbol","verdict":r["verdict"],"symbol":sym,"date":dt})
    cases=[("missing_decision_ts",dict(decision_ts=None)),
           ("malformed_decision_ts",dict(decision_ts="not-a-date")),
           ("naive_decision_ts",dict(decision_ts="2026-08-26T15:30:00")),
           ("future_decision_ts",dict(decision_ts="2999-01-01T00:00:00+05:45")),
           ("unverified_date",dict(date="2024-01-02",decision_ts="2024-01-02T18:00:00+05:45")),
           ("missing_symbol",dict(symbol="ZZZZNOPE",decision_ts="2026-08-26T18:00:00+05:45"))]
    for name,kw in cases:
        r=run_fixture(**kw);out.append({"case":name,"verdict":r["verdict"]})
    r=run_fixture(decision_ts="2026-08-26T18:00:00+05:45")
    out.append({"case":"verified_nabil","verdict":r["verdict"],"intervals":r.get("intervals")})
    return out

if __name__=="__main__":
    results=[]
    for sym in ("NABIL","ADBL"):
        for d_ in ("2026-08-26","2026-06-26"):
            results.append(run_fixture(d_,sym,decision_ts=d_+"T18:00:00+05:45"))
    neg=negative_fixtures()
    summ={"task":"T04_consumer_fixtures_v3","generated":"2026-12-02",
          "consumes":["t13_security_eligibility_ledger.csv.gz","t17_intraday/ + t17_intraday_manifest.json"],
          "fixtures":results,"negative":neg,
          "status":"PARTIAL","admitted_records":0}
    (EV/"t04_consumer_fixtures_v3.json").write_text(json.dumps(summ,indent=1,default=str))
    print(json.dumps({k:v for k,v in summ.items() if k not in("fixtures",)},indent=1,default=str))
    for r in results:print(r["date"],r["symbol"],r["verdict"],r.get("intervals"))
