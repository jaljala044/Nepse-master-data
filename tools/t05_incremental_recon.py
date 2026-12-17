"""T05: incremental reconstruction for sessions missing from p311 coverage.
Consumes newly available chukul bydate floorsheets (44 dates, 2026-08-27..2026-11-27).
Chronology: chukul `id`/`transaction` are acquisition-order identifiers (F02);
execution chronology UNVERIFIED -> chronology=FILE_ORDER_ONLY, open/close HOLD.
high/low/volume/turnover/txn_count emitted as CONDITIONAL (order-independent).
Resumable + deterministic; pins input SHA-256 per date."""
import csv, json, hashlib, sys
from pathlib import Path
from collections import defaultdict

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import p311_integrated_ohlcv as P311

OUT=ROOT/"evidence"/"t05_incremental_ohlcv"
GAP=ROOT/"evidence"/"t03_gap_inventory.csv"
FIELDS=["date","symbol","source","open","high","low","close","volume","turnover","txn_count",
        "chronology","oc_status","bad_rows","field_eligibility"]

def sha(p):
    try: return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception: return None

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    ckpt_p=OUT/"_checkpoint.json"
    ck=json.loads(ckpt_p.read_text()) if ckpt_p.exists() else {"completed":[],"input_hashes":{}}
    done=set(ck["completed"])
    targets=[]
    for r in csv.DictReader(open(GAP)):
        if r["sources"]=="chukul" and r["disposition"]=="SOURCE_AVAILABLE_NOT_RECONSTRUCTED":
            targets.append(r["date"])
    stats=defaultdict(int); hashes=dict(ck.get("input_hashes",{}))
    for d in sorted(targets):
        if d in done: continue
        txs,st=P311.load_txs(d,"chukul_bydate")
        if txs is None:
            stats[f"load_{st.split(':')[0]}"]+=1
            ck["completed"]=sorted(done); ckpt_p.write_text(json.dumps(ck)); continue
        agg=P311.aggregate(txs,"FILE_ORDER_ONLY")
        rows=[{"date":d,"symbol":s,"source":"chukul_bydate",
               "open":m["open"],"high":m["high"],"low":m["low"],"close":m["close"],
               "volume":m["volume"],"turnover":m["turnover"],"txn_count":m["txn_count"],
               "chronology":"FILE_ORDER_ONLY","oc_status":m["oc_status"],
               "bad_rows":m["bad_rows"],
               "field_eligibility":"hlvtv_conditional_oc_hold"}
              for s,m in sorted(agg.items())]
        tmp=OUT/f"{d}.csv.tmp"
        with open(tmp,"w",newline="") as f:
            w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerows(rows)
        tmp.rename(OUT/f"{d}.csv")
        done.add(d)
        h=sha(ROOT/"data/staging/chukul_floorsheet/bydate"/f"{d}.json")
        if h: hashes[f"{d}|chukul_bydate"]=h
        stats["dates_processed"]+=1; stats["rows_emitted"]+=len(rows)
        stats["oc_ineligible"]+=len(rows)
        ck["completed"]=sorted(done); ck["input_hashes"]=hashes
        ck["stats"]=dict(stats); ckpt_p.write_text(json.dumps(ck))
    summ={"task":"T05_incremental_reconstruction","generated":"2026-12-01",
          "dates_targeted":len(targets),"dates_processed":stats["dates_processed"],
          "rows_emitted":stats["rows_emitted"],"oc_eligible":0,
          "chronology":"FILE_ORDER_ONLY (chukul id/transaction = acquisition order; execution chronology unverified per F02)",
          "field_gates":"hlvtv CONDITIONAL pending Agent5/3/4 gates; open/close HOLD",
          "input_hashes":len(hashes),"admitted_records":0}
    (ROOT/"evidence"/"t05_incremental_summary.json").write_text(json.dumps(summ,indent=1))
    print(json.dumps(summ,indent=1))

if __name__=="__main__": main()
