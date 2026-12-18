"""T01: recovered contract-ID transfer ledger for quoting-artifact records.

For every hf record whose contract_no required quote-stripping normalization:
 - original representation, normalized id, source sha256, row id, date,
   security identity, qty/rate/amount, buyer/seller, timestamp, reason
 - chukul corroboration: DIRECT (same transaction id + identical
   symbol/buyer/seller/qty/rate/amount), CONFLICT (id present, fields differ),
   NORMALIZATION_ONLY (id absent in chukul)
 - collision detection: distinct original reprs -> same normalized id
 - per-date CSV.gz outputs + summary; never manufactures ids
"""
import csv, json, gzip, hashlib
from pathlib import Path
from collections import defaultdict, Counter

ROOT=Path(__file__).resolve().parent.parent
EV=ROOT/"evidence"
OUT=EV/"t22_contract_id_transfer";OUT.mkdir(exist_ok=True)
CHUKUL=ROOT/"data/staging/chukul_floorsheet/bydate"
SEC=ROOT/"data/staging/nepsepy_2026-11-23/security_directory.csv"
IDMAP={r["id"]:r["symbol"] for r in csv.DictReader(open(SEC,encoding="utf-8-sig"))}
SYM2ID={v:k for k,v in IDMAP.items()}

def sha(p):
    try:return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception:return None

def norm_cid(raw):
    s=str(raw or "").strip()
    if s.startswith("'") or s.startswith('"'):
        return s.strip("'\"").strip(),"QUOTE_STRIP"
    return s,None

def load_chukul(date):
    p=CHUKUL/f"{date}.json"
    idx=defaultdict(set)
    if not p.exists():return idx,sha(p)
    for t in json.loads(p.read_text()):
        key=(str(t.get("symbol")),str(t.get("buyer")),str(t.get("seller")),
             str(t.get("quantity")).rstrip("0").rstrip(".") if "." in str(t.get("quantity")) else str(t.get("quantity")),
             str(t.get("rate")).rstrip("0").rstrip(".") if "." in str(t.get("rate")) else str(t.get("rate")),
             str(t.get("amount")).rstrip("0").rstrip(".") if "." in str(t.get("amount")) else str(t.get("amount")))
        idx[str(t.get("transaction"))].add(key)
    return idx,sha(p)

def num(s):
    s=str(s);return s.rstrip("0").rstrip(".") if "." in s else s

def main():
    hf_dir=ROOT/"data/staging/hf_floorsheet"
    summary={"task":"T01_contract_id_transfer","dates":{},"totals":Counter()}
    for p in sorted(hf_dir.glob("*.csv.gz")):
        date=p.name[:10]
        # quick detect: any quoted contract_no?
        quoted=0;total=0
        with gzip.open(p,"rt") as f:
            for r in csv.DictReader(f):
                total+=1
                c=str(r.get("contract_no") or "")
                if c.startswith("'") or c.startswith('"'):quoted+=1
        if quoted==0:continue
        cidx,csha=load_chukul(date)
        fsha=sha(p)
        out=OUT/f"{date}.csv.gz"
        stats=Counter();collisions=Counter()
        orig_map=defaultdict(set)
        with gzip.open(p,"rt") as f, gzip.open(out,"wt",newline="") as fo:
            w=csv.writer(fo)
            w.writerow(["date","source_sha256","row_id","original_contract_repr",
                "normalized_contract_id","symbol","security_id","quantity","rate",
                "amount","buyer","seller","time","normalization_reason","corroboration"])
            for r in csv.DictReader(f):
                raw=str(r.get("contract_no") or "")
                cid,reason=norm_cid(raw)
                if reason is None:continue   # only recovered (normalized) records
                stats["recovered"]+=1
                orig_map[cid].add(raw)
                sym=r.get("stock_symbol","")
                key=(sym,str(r.get("buyer")),str(r.get("seller")),
                     num(r.get("quantity")),num(r.get("rate")),num(r.get("amount")))
                if cid in cidx:
                    corr="DIRECT" if key in cidx[cid] else "CONFLICT"
                else:corr="NORMALIZATION_ONLY"
                stats[corr]+=1
                w.writerow([date,fsha,r.get("id"),raw,cid,sym,SYM2ID.get(sym,""),
                    r.get("quantity"),r.get("rate"),r.get("amount"),
                    r.get("buyer"),r.get("seller"),r.get("time"),reason,corr])
        for cid,raws in orig_map.items():
            if len(raws)>1:collisions[cid]=len(raws)
        stats["collisions"]=sum(collisions.values())
        stats["chukul_sha256"]=csha or ""
        summary["dates"][date]=dict(stats)
        summary["totals"].update({k:v for k,v in stats.items() if k!="chukul_sha256"})
        print(date,dict(stats),flush=True)
    summary["totals"]=dict(summary["totals"])
    (EV/"t22_contract_id_transfer_summary.json").write_text(json.dumps(summary,indent=1))
    print(json.dumps(summary["totals"],indent=1))

if __name__=="__main__":main()
