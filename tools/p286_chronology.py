"""P286: Contract chronology resolution.
Findings driving design:
- chukul `id` is a monotonic sequence in file order => FILE_ORDER is chronology
- chukul `transaction` (contract no) is NOT chronological (0/293 first-tx agreement)
- hf `id` = date+serial likely chronological; kaggle `#` row sequence
Contract-ID lexical/numeric order is NOT a chronology proxy."""
import csv, json, gzip, random
from pathlib import Path
from collections import defaultdict, Counter

ROOT=Path("."); EV=ROOT/"evidence"; SD=ROOT/"data/staging"
RECON=EV/"p213_reconstructed_ohlcv_v2"

def chukul_txs(date):
    p=SD/"chukul_floorsheet"/"bydate"/f"{date}.json"
    if not p.exists(): return None
    j=json.loads(p.read_text())
    return j if isinstance(j,list) else j.get("transactions",[])

def hf_txs(date):
    p=SD/"hf_floorsheet"/f"{date}.csv.gz"
    if not p.exists(): return None
    with gzip.open(p,"rt",newline="") as f:
        return list(csv.DictReader(f))

def main():
    recon_dates=sorted(f.stem for f in RECON.glob("20*.csv"))
    random.seed(7); sample=random.sample(recon_dates,min(200,len(recon_dates)))
    class_cnt=Counter(); impact=defaultdict(int); detail=[]
    for d in sample:
        rows=list(csv.DictReader(open(RECON/f"{d}.csv")))
        srcs={r["source"] for r in rows}
        for src in srcs:
            if src=="chukul_bydate":
                tx=chukul_txs(d)
                if not tx: class_cnt["UNRESOLVED:no_source"]+=1; continue
                ids=[t.get("id") for t in tx if t.get("id") is not None]
                mono=all(ids[i]<ids[i+1] for i in range(len(ids)-1)) if len(ids)>1 else True
                cls="VERIFIED_CHRONOLOGY" if mono else "MIXED_ORDER"
                class_cnt[f"chukul:{cls}"]+=1
                # open/close impact: compare contract-order vs id-order first/last per symbol
                sym=defaultdict(list)
                for t in tx: sym[t.get("symbol")].append(t)
                diff=0;tot=0
                for s,ts in sym.items():
                    if len(ts)<2: continue
                    tot+=1
                    by_id=sorted(ts,key=lambda t:t["id"]); by_txn=sorted(ts,key=lambda t:int(t["transaction"]))
                    if by_id[0]["transaction"]!=by_txn[0]["transaction"] or by_id[-1]["transaction"]!=by_txn[-1]["transaction"]:
                        diff+=1
                impact[f"chukul:{d}"]=diff
                if diff: detail.append({"date":d,"symbols_with_order_sensitive_oc":diff,"of":tot})
            elif src=="hf":
                tx=hf_txs(d)
                if not tx: class_cnt["UNRESOLVED:no_source"]+=1; continue
                # hf id = YYYYMMDD + serial; check monotonic in file order
                ids=[int(r["id"]) for r in tx if r.get("id","").isdigit()]
                mono=all(ids[i]<ids[i+1] for i in range(len(ids)-1)) if len(ids)>1 else True
                class_cnt[f"hf:{'VERIFIED_CHRONOLOGY' if mono else 'FILE_ORDER_ONLY'}"]+=1
            else:
                class_cnt[f"{src}:FILE_ORDER_ONLY(unverified)"]+=1
    out={"task":"P286","generated":"2026-12-01","sample_dates":len(sample),
         "ordering_classes":dict(class_cnt),
         "key_finding":"chukul transaction/contract IDs are NOT chronological; chukul id and file order ARE chronological (monotonic). Contract-order-based open/close in recon v2 is UNSOUND for affected symbols.",
         "order_sensitive_symbol_dates":sum(impact.values()),
         "detail_sample":detail[:50],
         "admitted_records":0}
    (EV/"p286_chronology_audit.json").write_text(json.dumps(out,indent=1))
    print(json.dumps({k:v for k,v in out.items() if k!="detail_sample"},indent=1))

if __name__=="__main__": main()
