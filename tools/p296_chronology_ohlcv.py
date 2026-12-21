"""P296: Chronology-aware OHLC reconstruction (v3).
Never sorts by contract ID. Chronology per source/date:
- chukul: file order + monotonic `id` => VERIFIED_CHRONOLOGY (validated per date)
- hf: `id`=YYYYMMDD+serial monotonic => VERIFIED_CHRONOLOGY if monotonic else FILE_ORDER_ONLY
- kaggle/rajeevpaudel/yonepse/others: FILE_ORDER_ONLY (no verified chronology)
open/close emitted ONLY for VERIFIED_CHRONOLOGY; high/low/volume/turnover/txn_count
always computed (order-independent). Unresolved => open/close blank + HOLD."""
import csv, json, gzip
from pathlib import Path
from decimal import Decimal
from collections import defaultdict

ROOT=Path("."); EV=ROOT/"evidence"; SD=ROOT/"data/staging"
RECON=EV/"p213_reconstructed_ohlcv_v2"
OUT=EV/"p296_chronology_ohlcv"

def load_txs(date, source):
    out=[]
    try:
        if source=="hf":
            p=SD/"hf_floorsheet"/f"{date}.csv.gz"
            if not p.exists(): return None,"missing"
            with gzip.open(p,"rt",newline="") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("stock_symbol"),"rate":r.get("rate"),
                        "qty":r.get("quantity"),"seq":r.get("id")})
            # chronology: hf id numeric monotonic in file order?
            seqs=[t["seq"] for t in out if t.get("seq")]
            try:
                nums=[int(s) for s in seqs]
                chrono="VERIFIED_CHRONOLOGY" if all(nums[i]<nums[i+1] for i in range(len(nums)-1)) else "FILE_ORDER_ONLY"
            except Exception: chrono="FILE_ORDER_ONLY"
            return out,chrono
        if source=="chukul_bydate":
            p=SD/"chukul_floorsheet"/"bydate"/f"{date}.json"
            if not p.exists(): return None,"missing"
            j=json.loads(p.read_text()); tx=j if isinstance(j,list) else j.get("transactions",[])
            for t in tx:
                out.append({"symbol":t.get("symbol") or t.get("stock_symbol"),
                    "rate":t.get("rate") or t.get("price"),"qty":t.get("qty") or t.get("quantity"),
                    "seq":t.get("id")})
            seqs=[t["seq"] for t in out if t.get("seq") is not None]
            chrono="VERIFIED_CHRONOLOGY" if all(seqs[i]<seqs[i+1] for i in range(len(seqs)-1)) else "MIXED_ORDER"
            return out,chrono
        if source=="kaggle":
            p=SD/"kaggle_floorsheet"/"NEPSE_data"/date[:4]/f"{date.replace('-','_')}_floorsheet.csv"
            if not p.exists(): return None,"missing"
            with open(p,"rt",newline="",errors="replace") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("Symbol"),"rate":r.get("Rate"),
                        "qty":r.get("Quantity"),"seq":r.get("#")})
            return out,"FILE_ORDER_ONLY"
        if source=="rajeevpaudel":
            p=SD/"rajeevpaudel_floorsheet_raw"/"data"/"floorsheet"/date[:4]/f"{date}.csv"
            if not p.exists(): return None,"missing"
            with open(p,"rt",newline="",errors="replace") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("symbol"),"rate":r.get("rate"),
                        "qty":r.get("quantity"),"seq":None})
            return out,"FILE_ORDER_ONLY"
        return None,f"unsupported:{source}"
    except Exception as e:
        return None,f"malformed:{type(e).__name__}"

def aggregate(txs, chrono):
    """high/low/volume/turnover/txn_count always; open/close only if VERIFIED."""
    agg=defaultdict(lambda:{"rates":[],"qty":Decimal(0),"turn":Decimal(0),"n":0,"bad":0})
    for t in txs:
        sym=t.get("symbol")
        if not sym: continue
        try: rate=Decimal(str(t["rate"])); qty=Decimal(str(t["qty"]))
        except Exception: agg[sym]["bad"]+=1; continue
        if rate<=0 or qty<=0: agg[sym]["bad"]+=1; continue
        a=agg[sym]; a["rates"].append(rate); a["qty"]+=qty; a["turn"]+=rate*qty; a["n"]+=1
    out={}
    verified = chrono=="VERIFIED_CHRONOLOGY"
    for sym,a in agg.items():
        rec={"high":str(max(a["rates"])) if a["rates"] else "",
             "low":str(min(a["rates"])) if a["rates"] else "",
             "volume":str(a["qty"]),"turnover":str(a["turn"]),
             "txn_count":str(a["n"]),"bad_rows":str(a["bad"]),
             "open":"","close":"","chronology":chrono,
             "oc_status":"VERIFIED" if verified else "HOLD_UNRESOLVED_ORDER"}
        if verified:
            rec["open"]=str(a["rates"][0]); rec["close"]=str(a["rates"][-1])
            rec["oc_status"]="VERIFIED"
        out[sym]=rec
    return out

def main():
    OUT.mkdir(exist_ok=True)
    dates=sorted(f.stem for f in RECON.glob("20*.csv"))
    stats=defaultdict(int); ckpt=OUT/"_checkpoint.json"
    done=set()
    if ckpt.exists():
        done=set(json.loads(ckpt.read_text()).get("completed",[]))
    for d in dates:
        if d in done: continue
        rows=list(csv.DictReader(open(RECON/f"{d}.csv")))
        by_src=defaultdict(list)
        for r in rows: by_src[r["source"]].append(r)
        out_rows=[]
        for src,srows in by_src.items():
            txs,st=load_txs(d,src)
            if txs is None:
                stats[st.split(":")[0] if isinstance(st,str) else "unavailable"]+=len(srows); continue
            chrono = st if isinstance(st,str) else "FILE_ORDER_ONLY"
            # load_txs returns (out, chrono) — second element is class
            mine=aggregate(txs, chrono)
            stats[f"chronology_{chrono}"]+=len(srows)
            for r in srows:
                m=mine.get(r["symbol"])
                if m is None:
                    stats["excluded_no_tx"]+=1; continue
                out_rows.append({"date":d,"symbol":r["symbol"],"source":src,
                    "open":m["open"],"high":m["high"],"low":m["low"],"close":m["close"],
                    "volume":m["volume"],"turnover":m["turnover"],"txn_count":m["txn_count"],
                    "chronology":chrono,"oc_status":m["oc_status"],"bad_rows":m["bad_rows"]})
        tmp=OUT/f"{d}.csv.tmp"
        with open(tmp,"w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(out_rows[0].keys()) if out_rows else
                ["date","symbol","source","open","high","low","close","volume","turnover","txn_count","chronology","oc_status","bad_rows"])
            w.writeheader(); w.writerows(out_rows)
        tmp.rename(OUT/f"{d}.csv")
        done.add(d)
        ckpt.write_text(json.dumps({"completed":sorted(done)}))
    summ={"task":"P296","dates":len(dates),"stats":dict(stats),"admitted_records":0}
    (EV/"p296_chronology_ohlcv_summary.json").write_text(json.dumps(summ,indent=1))
    print(json.dumps(summ,indent=1))

if __name__=="__main__": main()
