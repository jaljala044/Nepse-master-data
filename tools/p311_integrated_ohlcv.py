"""P311/P312: Chronology-integrated OHLCV rebuild.
P306 classification CSV is the AUTHORITATIVE chronology input.
open/close ONLY for VERIFIED_CHRONOLOGY; everything else HOLD.
high/low/volume/turnover/txn_count always computed where inputs valid.
Output: evidence/p311_chronology_ohlcv/<date>.csv (new versioned dir; p296 preserved)."""
import csv, json, gzip
from datetime import datetime, timezone
from pathlib import Path
from decimal import Decimal
from collections import defaultdict

ROOT=Path("."); EV=ROOT/"evidence"; SD=ROOT/"data/staging"
RECON=EV/"p213_reconstructed_ohlcv_v2"
OUT=EV/"p311_chronology_ohlcv"
import hashlib
def _sha(p):
    try: return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception: return None
CLS_PATH=EV/"p306_chronology_classification.csv"
CLS_SHA=_sha(CLS_PATH)
CLS={}
for r in csv.DictReader(open(CLS_PATH)):
    CLS[(r["date"],r["source"])]=r["class"]

SOURCE_PATHS={
 "hf":lambda d: SD/"hf_floorsheet"/f"{d}.csv.gz",
 "chukul_bydate":lambda d: SD/"chukul_floorsheet"/"bydate"/f"{d}.json",
 "kaggle":lambda d: SD/"kaggle_floorsheet"/"NEPSE_data"/d[:4]/f"{d.replace('-','_')}_floorsheet.csv",
 "rajeevpaudel":lambda d: SD/"rajeevpaudel_floorsheet_raw"/"data"/"floorsheet"/d[:4]/f"{d}.csv",
}
def input_sha(date,source):
    fn=SOURCE_PATHS.get(source)
    if not fn: return None
    return _sha(fn(date))

def load_txs(date, source):
    out=[]
    try:
        if source=="hf":
            p=SD/"hf_floorsheet"/f"{date}.csv.gz"
            if not p.exists(): return None,"missing"
            with gzip.open(p,"rt",newline="") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("stock_symbol"),"rate":r.get("rate"),
                        "qty":r.get("quantity")})
        elif source=="chukul_bydate":
            p=SD/"chukul_floorsheet"/"bydate"/f"{date}.json"
            if not p.exists(): return None,"missing"
            j=json.loads(p.read_text()); tx=j if isinstance(j,list) else j.get("transactions",[])
            for t in tx:
                out.append({"symbol":t.get("symbol") or t.get("stock_symbol"),
                    "rate":t.get("rate") or t.get("price"),"qty":t.get("qty") or t.get("quantity")})
        elif source=="kaggle":
            p=SD/"kaggle_floorsheet"/"NEPSE_data"/date[:4]/f"{date.replace('-','_')}_floorsheet.csv"
            if not p.exists(): return None,"missing"
            with open(p,"rt",newline="",errors="replace") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("Symbol"),"rate":r.get("Rate"),"qty":r.get("Quantity")})
        elif source=="rajeevpaudel":
            p=SD/"rajeevpaudel_floorsheet_raw"/"data"/"floorsheet"/date[:4]/f"{date}.csv"
            if not p.exists(): return None,"missing"
            with open(p,"rt",newline="",errors="replace") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("symbol"),"rate":r.get("rate"),"qty":r.get("quantity")})
        elif source=="yonepse":
            found=False; last_err=None
            for base in [SD/"yonepse_floorsheet_tail",SD/"yonepse_floorsheet_gaps"]:
                if not base.exists(): continue
                for p in base.rglob(f"*{date}*"):
                    try:
                        j=json.loads(p.read_text())
                        tx=j if isinstance(j,list) else j.get("transactions",[])
                        for t in tx:
                            out.append({"symbol":t.get("symbol"),"rate":t.get("rate") or t.get("price"),
                                        "qty":t.get("qty") or t.get("quantity")})
                        found=True; break
                    except json.JSONDecodeError as e:
                        last_err=f"malformed_json:{p.name}:{e}"
                    except Exception as e:
                        last_err=f"parse_error:{p.name}:{type(e).__name__}"
                if found: break
            if not found:
                return None,("malformed:"+last_err) if last_err else "missing"
        else:
            return None,f"unsupported:{source}"
        return out,"ok"
    except FileNotFoundError:
        return None,"missing"
    except json.JSONDecodeError as e:
        return None,f"malformed_json:{e}"
    except csv.Error as e:
        return None,f"malformed_csv:{e}"
    except Exception as e:
        return None,f"parse_error:{type(e).__name__}:{e}"

def aggregate(txs, chrono):
    agg=defaultdict(lambda:{"rates":[],"qty":Decimal(0),"turn":Decimal(0),"n":0,"bad":0})
    for t in txs:
        sym=t.get("symbol")
        if not sym: continue
        try:
            rate=Decimal(str(t["rate"])); qty=Decimal(str(t["qty"]))
            if not (rate.is_finite() and qty.is_finite()): raise ValueError("nonfinite")
        except Exception: agg[sym]["bad"]+=1; continue
        if rate<=0 or qty<=0: agg[sym]["bad"]+=1; continue
        a=agg[sym]; a["rates"].append(rate); a["qty"]+=qty; a["turn"]+=rate*qty; a["n"]+=1
    out={}
    verified=chrono=="VERIFIED_CHRONOLOGY"
    for sym,a in agg.items():
        rec={"high":str(max(a["rates"])) if a["rates"] else "",
             "low":str(min(a["rates"])) if a["rates"] else "",
             "volume":str(a["qty"]),"turnover":str(a["turn"]),"txn_count":str(a["n"]),
             "bad_rows":str(a["bad"]),"open":"","close":"",
             "chronology":chrono,"oc_status":"VERIFIED" if verified else "HOLD_UNRESOLVED_ORDER"}
        if verified:
            rec["open"]=str(a["rates"][0]); rec["close"]=str(a["rates"][-1])
        out[sym]=rec
    return out

def _stats_from_output(path):
    st=defaultdict(int)
    if not path.exists(): return st
    for r in csv.DictReader(open(path)):
        st[f"class_{r.get('chronology','')}"]+=1
        st["oc_eligible" if r.get("oc_status")=="VERIFIED" else "oc_ineligible"]+=1
    return st

def main():
    OUT.mkdir(exist_ok=True)
    ckpt=OUT/"_checkpoint.json"
    ckpt_data=json.loads(ckpt.read_text()) if ckpt.exists() else {}
    done=set(ckpt_data.get("completed",[]))
    # refuse resume if classification artifact changed
    if ckpt_data.get("cls_sha256") and ckpt_data["cls_sha256"]!=CLS_SHA:
        raise SystemExit("FATAL: p306 classification hash changed; restart required")
    # verify recorded input hashes still match (fail closed on mutation)
    old_hashes=ckpt_data.get("input_hashes",{})
    bad=[]
    for key,h in old_hashes.items():
        if key=="p306_classification_sha256": continue
        d,src=key.split("|",1)
        cur=input_sha(d,src)
        if cur!=h: bad.append(key)
    if bad:
        raise SystemExit(f"FATAL: {len(bad)} consumed inputs changed; restart required: {bad[:5]}")
    dates=sorted(f.stem for f in RECON.glob("20*.csv"))
    stats=defaultdict(int)
    # rebuild cumulative stats from existing outputs for idempotent reruns
    for d in done:
        for k,v in _stats_from_output(OUT/f"{d}.csv").items(): stats[k]+=v
    input_hashes=dict(ckpt_data.get("input_hashes",{}))
    input_hashes["p306_classification_sha256"]=CLS_SHA
    for d in dates:
        if d in done: continue
        rows=list(csv.DictReader(open(RECON/f"{d}.csv")))
        by_src=defaultdict(list)
        for r in rows: by_src[r["source"]].append(r)
        out_rows=[]
        for src,srows in by_src.items():
            chrono=CLS.get((d,src),"UNCLASSIFIED")
            stats[f"class_{chrono}"]+=len(srows)
            txs,st=load_txs(d,src)
            if txs is None:
                stats[st.split(":")[0] if isinstance(st,str) else "unavailable"]+=len(srows); continue
            mine=aggregate(txs,chrono)
            for r in srows:
                m=mine.get(r["symbol"])
                if m is None: stats["excluded_no_tx"]+=1; continue
                out_rows.append({"date":d,"symbol":r["symbol"],"source":src,
                    "open":m["open"],"high":m["high"],"low":m["low"],"close":m["close"],
                    "volume":m["volume"],"turnover":m["turnover"],"txn_count":m["txn_count"],
                    "chronology":chrono,"oc_status":m["oc_status"],"bad_rows":m["bad_rows"]})
                if m["oc_status"]=="VERIFIED": stats["oc_eligible"]+=1
                else: stats["oc_ineligible"]+=1
        tmp=OUT/f"{d}.csv.tmp"
        fields=["date","symbol","source","open","high","low","close","volume","turnover","txn_count","chronology","oc_status","bad_rows"]
        with open(tmp,"w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(out_rows)
        tmp.rename(OUT/f"{d}.csv")
        done.add(d)
        # pin every consumed source file hash for this date
        for src in by_src:
            h=input_sha(d,src)
            if h: input_hashes[f"{d}|{src}"]=h
        ckpt.write_text(json.dumps({"completed":sorted(done),
            "cls_sha256":CLS_SHA,"input_hashes":input_hashes,
            "stats":dict(stats)}))
    summ={"task":"P311_P312","generated":datetime.now(timezone.utc).isoformat(),
          "dates":len(dates),"stats":dict(stats),"admitted_records":0}
    (EV/"p311_integrated_ohlcv_summary.json").write_text(json.dumps(summ,indent=1))
    print(json.dumps(summ,indent=1))

if __name__=="__main__": main()
