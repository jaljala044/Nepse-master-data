"""P276: OHLCV independent reconstruction audit — list-returning loaders."""
import csv, json, gzip, hashlib, random
from pathlib import Path
from decimal import Decimal
from collections import defaultdict

ROOT=Path("."); EV=ROOT/"evidence"; SD=ROOT/"data/staging"
RECON=EV/"p213_reconstructed_ohlcv_v2"

def load_source(date, source):
    """Return (txs, status): txs=list of dicts or None; status ok/missing/malformed/unsupported."""
    out=[]
    try:
        if source=="hf":
            p=SD/"hf_floorsheet"/f"{date}.csv.gz"
            if not p.exists(): return None,"missing"
            with gzip.open(p,"rt",newline="") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("stock_symbol"),"rate":r.get("rate"),
                                "qty":r.get("quantity"),"contract":r.get("contract_no") or r.get("id")})
        elif source=="chukul_bydate":
            p=SD/"chukul_floorsheet"/"bydate"/f"{date}.json"
            if not p.exists(): return None,"missing"
            j=json.loads(p.read_text())
            tx=j if isinstance(j,list) else j.get("transactions",[])
            for t in tx:
                out.append({"symbol":t.get("symbol") or t.get("stock_symbol"),
                            "rate":t.get("rate") or t.get("price"),
                            "qty":t.get("qty") or t.get("quantity"),
                            "contract":t.get("contract_id") or t.get("contractId") or t.get("id")})
        elif source=="kaggle":
            p=SD/"kaggle_floorsheet"/"NEPSE_data"/date[:4]/f"{date.replace('-','_')}_floorsheet.csv"
            if not p.exists(): return None,"missing"
            with open(p,"rt",newline="",errors="replace") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("Symbol"),"rate":r.get("Rate"),
                                "qty":r.get("Quantity"),"contract":r.get("Transact. No.")})
        elif source=="rajeevpaudel":
            p=SD/"rajeevpaudel_floorsheet_raw"/"data"/"floorsheet"/date[:4]/f"{date}.csv"
            if not p.exists(): return None,"missing"
            with open(p,"rt",newline="",errors="replace") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("symbol"),"rate":r.get("rate"),
                                "qty":r.get("quantity"),"contract":r.get("transaction_no")})
        else:
            return None,f"unsupported:{source}"
        return out,"ok"
    except Exception as e:
        return None,f"malformed:{type(e).__name__}:{e}"

def recompute(txs):
    txs=sorted(txs,key=lambda t:str(t.get("contract") or ""))
    agg=defaultdict(lambda:{"rates":[],"qty":Decimal(0),"turn":Decimal(0),"contracts":set()})
    for t in txs:
        sym=t.get("symbol")
        if not sym: continue
        try: rate=Decimal(str(t["rate"])); qty=Decimal(str(t["qty"]))
        except Exception: continue
        if rate<=0 or qty<=0: continue
        a=agg[sym]; a["rates"].append(rate); a["qty"]+=qty; a["turn"]+=rate*qty
        if t.get("contract"): a["contracts"].add(str(t["contract"]))
    out={}
    for sym,a in agg.items():
        out[sym]={"open":str(a["rates"][0]),"high":str(max(a["rates"])),
                  "low":str(min(a["rates"])),"close":str(a["rates"][-1]),
                  "volume":str(a["qty"]),"turnover":str(a["turn"]),
                  "txn_count":len(a["rates"]),"unique_contracts":len(a["contracts"])}
    return out

def main():
    files=sorted(RECON.glob("20*.csv"))
    by_year={}
    for f in files: by_year.setdefault(f.stem[:4],[]).append(f.stem)
    random.seed(42)
    sample=[]
    for y in sorted(by_year):
        ds=sorted(by_year[y]); random.shuffle(ds); sample+=ds[:4]
    sample.sort()
    results=[]
    for d in sample:
        rf=RECON/f"{d}.csv"
        if not rf.exists(): continue
        recon_rows=list(csv.DictReader(open(rf)))
        for src in {r["source"] for r in recon_rows}:
            txs,st=load_source(d,src)
            if st!="ok":
                results.append({"date":d,"source":src,"status":"unavailable" if st=="missing" else "malformed","detail":st})
                continue
            mine=recompute(txs); mism=0; compared=0
            for r in recon_rows:
                if r["source"]!=src: continue
                compared+=1; m=mine.get(r["symbol"])
                if m is None: mism+=1; continue
                for k,rk in [("first_rate","open"),("last_rate","close"),("high","high"),("low","low"),("volume","volume"),("txn_count","txn_count")]:
                    if Decimal(r[k])!=Decimal(m[rk]): mism+=1; break
            results.append({"date":d,"source":src,"status":"recomputed","compared":compared,"mismatch_rows":mism})
    with open(EV/"p276_independent_audit.csv","w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["date","source","status","compared","mismatch_rows","detail","input_sha256"])
        w.writeheader()
        for r in results: w.writerow({k:r.get(k,"") for k in w.fieldnames})
    summ={"task":"P276","generated":"2026-12-01","sample_dates":len(sample),
          "attempted":len(results),
          "recomputed":sum(1 for r in results if r["status"]=="recomputed"),
          "unavailable":sum(1 for r in results if r["status"]=="unavailable"),
          "malformed":sum(1 for r in results if r["status"]=="malformed"),
          "total_mismatch_rows":sum(r.get("mismatch_rows",0) for r in results),
          "admitted_records":0}
    (EV/"p276_independent_audit.json").write_text(json.dumps(summ,indent=1))
    print(json.dumps(summ,indent=1))

if __name__=="__main__": main()
