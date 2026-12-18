"""P277: Full-field benchmark — independent per-field comparison."""
import csv, json, gzip, hashlib, random
from pathlib import Path
from decimal import Decimal
from collections import defaultdict

ROOT=Path("."); EV=ROOT/"evidence"; SD=ROOT/"data/staging"
RECON=EV/"p213_reconstructed_ohlcv_v2"
FIELDS=[("first_rate","open"),("last_rate","close"),("high","high"),("low","low"),
        ("volume","volume"),("turnover","turnover"),("txn_count","txn_count"),
        ("unique_contracts","unique_contracts"),("bad_rows","bad_rows")]

def raw_txs(date, source):
    out=[]
    try:
        if source=="hf":
            p=SD/"hf_floorsheet"/f"{date}.csv.gz"
            if not p.exists(): return None,"missing"
            with gzip.open(p,"rt",newline="") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("stock_symbol"),"rate":r.get("rate"),
                                "qty":r.get("quantity"),"contract":r.get("contract_no") or r.get("id"),
                                "buyer":r.get("buyer"),"seller":r.get("seller")})
        elif source=="chukul_bydate":
            p=SD/"chukul_floorsheet"/"bydate"/f"{date}.json"
            if not p.exists(): return None,"missing"
            j=json.loads(p.read_text())
            tx=j if isinstance(j,list) else j.get("transactions",[])
            for t in tx:
                out.append({"symbol":t.get("symbol") or t.get("stock_symbol"),
                            "rate":t.get("rate") or t.get("price"),
                            "qty":t.get("qty") or t.get("quantity"),
                            "contract":t.get("contract_id") or t.get("contractId") or t.get("id"),
                            "buyer":t.get("buyer"),"seller":t.get("seller")})
        elif source=="kaggle":
            p=SD/"kaggle_floorsheet"/"NEPSE_data"/date[:4]/f"{date.replace('-','_')}_floorsheet.csv"
            if not p.exists(): return None,"missing"
            with open(p,"rt",newline="",errors="replace") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("Symbol"),"rate":r.get("Rate"),
                                "qty":r.get("Quantity"),"contract":r.get("Transact. No."),
                                "buyer":r.get("Buyer"),"seller":r.get("Seller")})
        elif source=="rajeevpaudel":
            p=SD/"rajeevpaudel_floorsheet_raw"/"data"/"floorsheet"/date[:4]/f"{date}.csv"
            if not p.exists(): return None,"missing"
            with open(p,"rt",newline="",errors="replace") as f:
                for r in csv.DictReader(f):
                    out.append({"symbol":r.get("symbol"),"rate":r.get("rate"),
                                "qty":r.get("quantity"),"contract":r.get("transaction_no"),
                                "buyer":r.get("buyer"),"seller":r.get("seller")})
        else:
            return None,f"unsupported:{source}"
        return out,"ok"
    except Exception as e:
        return None,f"malformed:{type(e).__name__}:{e}"

def recompute(txs):
    txs=sorted(txs,key=lambda t:str(t.get("contract") or ""))
    agg=defaultdict(lambda:{"rates":[],"qty":Decimal(0),"turn":Decimal(0),
                            "contracts":set(),"buyers":set(),"sellers":set(),"bad":0})
    for t in txs:
        sym=t.get("symbol")
        if not sym: agg["__bad__"]["bad"]+=1; continue
        try: rate=Decimal(str(t["rate"])); qty=Decimal(str(t["qty"]))
        except Exception: agg[sym]["bad"]+=1; continue
        if rate<=0 or qty<=0: agg[sym]["bad"]+=1; continue
        a=agg[sym]; a["rates"].append(rate); a["qty"]+=qty; a["turn"]+=rate*qty
        if t.get("contract"): a["contracts"].add(str(t["contract"]))
        if t.get("buyer"): a["buyers"].add(str(t["buyer"]))
        if t.get("seller"): a["sellers"].add(str(t["seller"]))
    out={}
    for sym,a in agg.items():
        if sym=="__bad__": continue
        out[sym]={"open":str(a["rates"][0]),"close":str(a["rates"][-1]),
                  "high":str(max(a["rates"])),"low":str(min(a["rates"])),
                  "volume":str(a["qty"]),"turnover":str(a["turn"]),
                  "txn_count":str(len(a["rates"])),"unique_contracts":str(len(a["contracts"])),
                  "unique_buyers":str(len(a["buyers"])),"unique_sellers":str(len(a["sellers"])),
                  "bad_rows":str(a["bad"])}
    return out

def main():
    files=sorted(RECON.glob("20*.csv"))
    by_year={}
    for f in files: by_year.setdefault(f.stem[:4],[]).append(f.stem)
    random.seed(2026)
    sample=[]
    for y in sorted(by_year):
        ds=sorted(by_year[y]); random.shuffle(ds); sample+=ds[:6]
    sample.sort()
    sel={"seed":2026,"per_year":6,"dates":sample,
         "rule":"random.Random(2026).shuffle per-year list, take first 6; deterministic"}
    (EV/"p277_sample_selection.json").write_text(json.dumps(sel,indent=1))
    diffs=[]; stats={"dates":0,"rows_compared":0,"field_diffs":defaultdict(int)}
    for d in sample:
        rf=RECON/f"{d}.csv"
        rows=list(csv.DictReader(open(rf)))
        for src in {r["source"] for r in rows}:
            txs,st=raw_txs(d,src)
            if st!="ok":
                diffs.append({"date":d,"source":src,"status":"unavailable" if st=="missing" else "malformed","detail":st}); continue
            mine=recompute(txs)
            for r in rows:
                if r["source"]!=src: continue
                stats["rows_compared"]+=1
                m=mine.get(r["symbol"])
                if m is None:
                    diffs.append({"date":d,"symbol":r["symbol"],"status":"missing_in_recompute"}); continue
                for rf_,mk in FIELDS:
                    rv=r.get(rf_,""); mv=m.get(mk,"")
                    try:
                        if Decimal(rv)!=Decimal(mv):
                            stats["field_diffs"][rf_]+=1
                            diffs.append({"date":d,"symbol":r["symbol"],"field":rf_,
                                          "recon":rv,"independent":mv})
                    except Exception:
                        if rv!=mv:
                            stats["field_diffs"][rf_]+=1
                            diffs.append({"date":d,"symbol":r["symbol"],"field":rf_,"recon":rv,"independent":mv,"note":"nondecimal"})
        stats["dates"]+=1
    with open(EV/"p277_full_benchmark_diffs.csv","w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["date","source","symbol","field","status","recon","independent","detail","note"])
        w.writeheader()
        for x in diffs: w.writerow({k:x.get(k,"") for k in w.fieldnames})
    summ={"task":"P277","generated":"2026-12-01","sample_dates":len(sample),
          "dates_processed":stats["dates"],"rows_compared":stats["rows_compared"],
          "field_diff_counts":dict(stats["field_diffs"]),
          "total_diff_rows":len(diffs),
          "note":"algorithm agreement is NOT independent source corroboration",
          "admitted_records":0}
    (EV/"p277_full_benchmark.json").write_text(json.dumps(summ,indent=1))
    print(json.dumps(summ,indent=1))

if __name__=="__main__": main()
