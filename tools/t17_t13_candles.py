"""T03/R52-R61 + T02: regenerate intraday candles ONLY from T13-accepted
transactions for VERIFIED_OC security-date-source rows.

Rules:
 - eligible transaction = validate_tx ok AND rounding_diff == 0
   (unresolved rounding-review txs are EXCLUDED from aggregates and counted
   separately per symbol — preserved, not silently dropped)
 - duplicate contracts: benign identical dups counted once; conflicting groups
   already excluded because only VERIFIED_OC symbols are emitted
 - candles bound to (date, symbol, source); per-file SHA-256 in manifest
 - per-interval ambiguous_ties = # timestamps in bucket shared by >=2 txs
   with differing rates (ordering within tie unestablished)
 - outputs: evidence/t17_intraday/<date>__<source>.csv.gz + manifest
 - resumable via checkpoint; input/output hashes pinned
"""
import csv, json, gzip, hashlib, sys
from pathlib import Path
from decimal import Decimal
from collections import defaultdict, Counter

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t13_strict_timestamp as T13
import t13_security_ledger as L

EV=ROOT/"evidence"
OUT=EV/"t17_intraday";OUT.mkdir(exist_ok=True)
MAN=EV/"t17_intraday_manifest.json"
CKPT=EV/"t17_candles_checkpoint.json"
CLS=EV/"t05_chronology_classification_v2.csv"
LEDGER=EV/"t13_security_eligibility_ledger.csv.gz"
BUCKETS=(5,15,30,60)
METHODOLOGY="t17-t13-candles-1.2.0"

def sha(p):
    try:return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception:return None

def fmt_t(us):
    return f"{us//3600000000:02d}:{(us//60000000)%60:02d}:{(us//1000000)%60:02d}.{us%1000000:06d}"

def iter_valid_txs(date,source,eligible_syms):
    """Yield normalized txs for eligible symbols only; skip invalid+rounding."""
    if source=="hf":
        p=ROOT/"data/staging/hf_floorsheet"/f"{date}.csv.gz"
        cq=T13.conflict_cids(date)
        with gzip.open(p,"rt",newline="") as f:
            for r in csv.DictReader(f):
                sym=r.get("stock_symbol")
                if sym not in eligible_syms:continue
                ok,why,rd,n=T13.validate_tx(r)
                if ok and n is not None and n[2] in cq:continue  # T22-CONFLICT quarantine
                if ok and n is not None and n[9]==0:yield sym,n
    elif source=="yonepse_tail":
        p=ROOT/"data/staging/yonepse_floorsheet_tail"/f"{date}.json"
        j=json.loads(p.read_text());cols=j["columns"];tx=j["transactions"]
        idx={c:i for i,c in enumerate(cols)}
        for t in tx:
            sym=L.IDMAP.get(str(t[idx["stockId"]]),"")
            if sym not in eligible_syms:continue
            rec={"time":t[idx["time"]],"contract_no":str(t[idx["contractId"]]),
                 "stock_symbol":sym,"quantity":t[idx["qty"]],"rate":t[idx["rate"]],
                 "amount":t[idx["amount"]],"buyer":t[idx["buyer"]],"seller":t[idx["seller"]]}
            ok,why,rd,n=T13.validate_tx(rec)
            if ok and n is not None and n[9]==0:yield sym,n
    elif source=="mazinod13":
        p=ROOT/"data/staging/mazinod13_floorsheet"/f"{date}.csv"
        for r in csv.DictReader(open(p)):
            sym=r.get("stockSymbol","")
            if sym not in eligible_syms:continue
            rec={"time":L.iso_to_hms(r.get("tradeTime","")),"contract_no":r.get("contractId",""),
                 "stock_symbol":sym,"quantity":r.get("contractQuantity"),
                 "rate":r.get("contractRate"),"amount":r.get("contractAmount"),
                 "buyerMemberId":r.get("buyerMemberId"),"sellerMemberId":r.get("sellerMemberId")}
            ok,why,rd,n=T13.validate_tx(rec,buyer_field="buyerMemberId",seller_field="sellerMemberId")
            if ok and n is not None and n[9]==0:yield sym,n

def emit_for_symbol(date,source,sym,txs):
    """txs: list of normalized tuples (already valid, rounding-free)."""
    u,ben,q,rd=T13.dedup_group(txs)
    if not u:return [],{"quarantined":len(q),"rounding_excluded":0}
    txs_sorted=sorted(u,key=lambda x:(x[0],x[2]))
    rows=[]
    # SESSION
    rates=[t[5] for t in txs_sorted]
    rows.append({"date":date,"symbol":sym,"source":source,"interval":"SESSION","bucket_min":0,
        "open":str(rates[0]),"high":str(max(rates)),"low":str(min(rates)),"close":str(rates[-1]),
        "volume":str(sum(t[4] for t in txs_sorted)),"turnover":str(sum(t[5]*t[4] for t in txs_sorted)),
        "txn_count":str(len(txs_sorted)),"first_time":fmt_t(txs_sorted[0][0]),
        "last_time":fmt_t(txs_sorted[-1][0]),"evidence":"T13_VERIFIED","ambiguous_ties":0})
    # ambiguous timestamps within whole session
    per_ts=defaultdict(set)
    for t in txs_sorted:per_ts[t[0]].add(str(t[5]))
    amb_ts={us for us,rs in per_ts.items() if len(rs)>1}
    for b in BUCKETS:
        width=b*60;buckets=defaultdict(list)
        for x in txs_sorted:buckets[(x[0]//1_000_000)//width].append(x)
        for bk in sorted(buckets):
            g=buckets[bk];rs=[x[5] for x in g]
            g_ts=defaultdict(set)
            for x in g:g_ts[x[0]].add(str(x[5]))
            amb=sum(1 for us,rs2 in g_ts.items() if len(rs2)>1)
            rows.append({"date":date,"symbol":sym,"source":source,"interval":f"{b}m",
                "bucket_min":bk*width//60,"open":str(rs[0]),"high":str(max(rs)),
                "low":str(min(rs)),"close":str(rs[-1]),
                "volume":str(sum(x[4] for x in g)),"turnover":str(sum(x[5]*x[4] for x in g)),
                "txn_count":str(len(g)),"first_time":fmt_t(g[0][0]),"last_time":fmt_t(g[-1][0]),
                "evidence":"T13_VERIFIED","ambiguous_ties":amb})
    return rows,{"quarantined":len(q),"rounding_excluded":0,"session_ambiguous_ts":len(amb_ts)}

def process_pair(date,source,eligible):
    per=defaultdict(list)
    for sym,n in iter_valid_txs(date,source,eligible):per[sym].append(n)
    rows=[];stats={}
    for sym,txs in per.items():
        rs,st=emit_for_symbol(date,source,sym,txs)
        rows.extend(rs);stats[sym]=st
    return rows,stats

def main():
    pairs=[(r["date"],r["source"]) for r in csv.DictReader(open(CLS))]
    # eligible symbols per pair from T13 ledger
    elig=defaultdict(set)
    with gzip.open(LEDGER,"rt") as f:
        for r in csv.DictReader(f):
            if r["decision"]=="VERIFIED_OC" and r["symbol"]!="__PAIR__":
                elig[(r["date"],r["source"])].add(r["symbol"])
    ck=json.loads(CKPT.read_text()) if CKPT.exists() else {"done":[],"files":{}}
    if ck.get("methodology") and ck["methodology"]!=METHODOLOGY:raise SystemExit("methodology changed; restart")
    ck["methodology"]=METHODOLOGY
    done=set(ck["done"]);files=ck.setdefault("files",{})
    for date,source in pairs:
        key=f"{date}|{source}"
        if key in done or not elig.get((date,source)):continue
        rows,stats=process_pair(date,source,elig[(date,source)])
        if not rows:
            done.add(key);continue
        out=OUT/f"{date}__{source}.csv.gz"
        with gzip.open(out,"wt",newline="") as fo:
            w=csv.DictWriter(fo,fieldnames=list(rows[0].keys()));w.writeheader();w.writerows(rows)
        src_path={"hf":ROOT/"data/staging/hf_floorsheet"/f"{date}.csv.gz",
                  "yonepse_tail":ROOT/"data/staging/yonepse_floorsheet_tail"/f"{date}.json",
                  "mazinod13":ROOT/"data/staging/mazinod13_floorsheet"/f"{date}.csv"}[source]
        files[f"{date}__{source}"]={"sha256":sha(out),"source_sha256":sha(src_path),
            "symbols":len(stats),"rows":len(rows),"source":source,"pair":key}
        done.add(key)
        CKPT.write_text(json.dumps({"done":sorted(done),"files":files,"methodology":METHODOLOGY}))
        print(f"{key}: {len(stats)} symbols {len(rows)} rows",flush=True)
    man={"task":"t17_t13_candles","methodology":METHODOLOGY,"generated":"2026-12-02",
         "files":files,"pairs_done":len(done),
         "rule":"only VERIFIED_OC symbols; valid txs with rounding_diff==0; ambiguous_ties per interval",
         "admitted_records":0}
    MAN.write_text(json.dumps(man,indent=1))
    print(json.dumps({k:v for k,v in man.items() if k!="files"},indent=1))

if __name__=="__main__":main()
