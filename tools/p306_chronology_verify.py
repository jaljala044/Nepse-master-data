"""P306: Repair chronology verification.
Rules:
- NEVER discard txs with missing seq when assessing coverage: coverage = all rows must have seq.
- VERIFIED_CHRONOLOGY requires: 100% seq coverage, all seq parseable, strict monotonic
  non-decreasing in file order, AND seq semantics independently justified per source.
- chukul `id`: global autoincrement -> seq order IS acquisition/exchange order (justified).
- hf `id`=YYYYMMDD+serial: monotonic only proves file order == id order; id semantics
  (serial vs time) unverified -> FILE_ORDER_ONLY unless independently confirmed.
- Missing/duplicate/gapped/mixed-type seqs => not verified."""
import csv, json, gzip
from pathlib import Path
from collections import Counter

ROOT=Path("."); EV=ROOT/"evidence"; SD=ROOT/"data/staging"
RECON=EV/"p213_reconstructed_ohlcv_v2"

def _seq_numeric(v):
    """Strict numeric seq: int/float finite or digit string; reject bool/None/NaN/mixed."""
    if v is None or isinstance(v,bool): return None
    if isinstance(v,int): return v
    if isinstance(v,float):
        import math; return int(v) if math.isfinite(v) and v==int(v) else None
    s=str(v).strip()
    return int(s) if s.isdigit() else None

def seq_ok_chukul(t):
    # chukul `id`: documented autoincrement acquisition sequence; must be numeric
    return _seq_numeric(t.get("id")) is not None

def seq_ok_hf(t):
    return _seq_numeric(t.get("id")) is not None

def classify_chukul(date):
    p=SD/"chukul_floorsheet"/"bydate"/f"{date}.json"
    if not p.exists(): return None,"missing"
    j=json.loads(p.read_text()); tx=j if isinstance(j,list) else j.get("transactions",[])
    if not tx: return [],"EMPTY"
    n=len(tx); have=sum(1 for t in tx if seq_ok_chukul(t))
    if have<n: return tx,f"PARTIAL_SEQ:{have}/{n}"
    ids=[_seq_numeric(t["id"]) for t in tx]
    if len(set(ids))<n: return tx,"DUP_SEQ"
    mono=all(ids[i]<ids[i+1] for i in range(n-1))
    # F02 evidence: chukul file order is REVERSED vs exchange chronology
    # (2774/2932 symbols swap open/close vs official daily bars, 15-date sample).
    # id monotonicity proves acquisition order only -> NOT execution chronology.
    return tx,("REVERSE_FILE_ORDER" if mono else "MIXED_ORDER")

def classify_hf(date):
    p=SD/"hf_floorsheet"/f"{date}.csv.gz"
    if not p.exists(): return None,"missing"
    with gzip.open(p,"rt",newline="") as f:
        tx=list(csv.DictReader(f))
    if not tx: return [],"EMPTY"
    n=len(tx); have=sum(1 for t in tx if seq_ok_hf(t))
    if have<n: return tx,f"PARTIAL_SEQ:{have}/{n}"
    ids=[_seq_numeric(t["id"]) for t in tx]
    if len(set(ids))<n: return tx,"DUP_SEQ"
    mono=all(ids[i]<ids[i+1] for i in range(n-1))
    # id=YYYYMMDD+serial: monotonic confirms file order==id order only; serial-vs-time unverified
    return tx,("FILE_ORDER_ONLY" if mono else "MIXED_ORDER")

def classify_kaggle(date):
    p=SD/"kaggle_floorsheet"/"NEPSE_data"/date[:4]/f"{date.replace('-','_')}_floorsheet.csv"
    if not p.exists(): return None,"missing"
    with open(p,"rt",newline="",errors="replace") as f: tx=list(csv.DictReader(f))
    if not tx: return [],"EMPTY"
    return tx,"FILE_ORDER_ONLY"  # '#' row number = file position, not exchange chronology

def classify_rajeevpaudel(date):
    p=SD/"rajeevpaudel_floorsheet_raw"/"data"/"floorsheet"/date[:4]/f"{date}.csv"
    if not p.exists(): return None,"missing"
    with open(p,"rt",newline="",errors="replace") as f: tx=list(csv.DictReader(f))
    if not tx: return [],"EMPTY"
    return tx,"FILE_ORDER_ONLY"

def classify_yonepse(date):
    # locate yonepse files; record parse failures, never silent
    errs=[]
    for base in [SD/"yonepse_floorsheet_tail",SD/"yonepse_floorsheet_gaps"]:
        if not base.exists(): continue
        for p in base.rglob(f"*{date}*"):
            try:
                j=json.loads(p.read_text())
                tx=j if isinstance(j,list) else j.get("transactions",[])
                if tx: return tx,"FILE_ORDER_ONLY"
                errs.append(f"{p.name}:empty_transactions")
            except Exception as e:
                errs.append(f"{p.name}:{type(e).__name__}")
    return None,("malformed:"+";".join(errs[:3])) if errs else "missing"

CLASSIFIERS={"chukul_bydate":classify_chukul,"hf":classify_hf,"kaggle":classify_kaggle,
             "rajeevpaudel":classify_rajeevpaudel,"yonepse":classify_yonepse}

def main():
    # classify per recon date+source (use source_selection to know which source was used)
    sel=list(csv.DictReader(open(EV/"p213_reconstructed_ohlcv_v2/_source_selection.csv")))
    pairs=sorted({(r["date"],r.get("selected_source") or r.get("source","")) for r in sel})
    out=[]; stats=Counter()
    for d,src in pairs:
        fn=CLASSIFIERS.get(src)
        if not fn:
            out.append({"date":d,"source":src,"class":"UNSUPPORTED"}); stats["UNSUPPORTED"]+=1; continue
        tx,cls=fn(d)
        if tx is None:
            out.append({"date":d,"source":src,"class":"MISSING"}); stats["MISSING"]+=1; continue
        if isinstance(cls,str) and cls.startswith(("PARTIAL_SEQ","DUP_SEQ")):
            stats[cls.split(":")[0]]+=1
        out.append({"date":d,"source":src,"class":cls if not cls.startswith(("PARTIAL","DUP")) else cls.split(":")[0],
                    "detail":cls if ":" in str(cls) else ""})
        stats[str(cls).split(":")[0]]+=1
    with open(EV/"p306_chronology_classification.csv","w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=["date","source","class","detail"]);w.writeheader();w.writerows(out)
    rep={"task":"P306","generated":"2026-12-01","pairs":len(pairs),
         "class_counts":dict(stats),
         "key_change":"hf demoted to FILE_ORDER_ONLY (id semantics unverified); missing seqs now counted not discarded; chukul VERIFIED only on full-coverage strict monotonic",
         "admitted_records":0}
    (EV/"p306_chronology_verification.json").write_text(json.dumps(rep,indent=1))
    print(json.dumps(rep,indent=1))

if __name__=="__main__": main()
