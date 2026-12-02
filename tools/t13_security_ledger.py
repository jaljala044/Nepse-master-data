"""T02/R39/R42: per-security eligibility ledger for timestamp-verified candidates.

Reprocesses the 207 VERIFIED_TIMESTAMP date-source pairs with strict
t13_strict_timestamp validation. Emits security-date-source ledger rows for
every existing open/close candidate (t05_oc_promotion_candidates.csv.gz) plus
full per-symbol verdicts for all symbols on those pairs.

Per-symbol decision (NO session-level promotion):
 VERIFIED_OC        — all symbol txs valid, unique contracts, open&close == reference
 RESTRICTED_<why>   — invalid_ts|dup_conflict|arith|qty|missing_ref|open_mismatch|close_mismatch|partial_coverage
"""
import csv, json, gzip, hashlib, sys
from pathlib import Path
from decimal import Decimal
from collections import defaultdict

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t13_strict_timestamp as T

EV=ROOT/"evidence"
CLS=EV/"t05_chronology_classification_v2.csv"
CAND=EV/"t05_oc_promotion_candidates.csv.gz"
OUT=EV/"t13_security_eligibility_ledger.csv.gz"
CKPT=EV/"t13_ledger_checkpoint.json"
METHODOLOGY_VERSION="t13-strict-timestamp-1.0.0"
SRC_SHA={"hf":lambda d: sha(ROOT/"data/staging/hf_floorsheet"/f"{d}.csv.gz"),
         "yonepse_tail":lambda d: sha(ROOT/"data/staging/yonepse_floorsheet_tail"/f"{d}.json"),
         "mazinod13":lambda d: sha(ROOT/"data/staging/mazinod13_floorsheet"/f"{d}.csv")}

def sha(p):
    try: return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception: return None

IDMAP={}
for r in csv.DictReader(open(ROOT/"data/staging/nepsepy_2026-11-23/security_directory.csv",encoding="utf-8-sig")):
    IDMAP[r["id"]]=r["symbol"]

def iso_to_hms(s):
    # "2026-11-04T10:46:00.00274" -> "10:46:00.00274"
    return s.split("T",1)[1] if "T" in s else s

def iter_txs(date,source):
    """Yield (normalized_or_None, reason_or_None, symbol_or_None) per record."""
    if source=="hf":
        p=ROOT/"data/staging/hf_floorsheet"/f"{date}.csv.gz"
        with gzip.open(p,"rt",newline="") as f:
            for r in csv.DictReader(f):
                ok,why,n=T.validate_tx(r)
                yield (n,None,r.get("stock_symbol")) if ok else (None,why,r.get("stock_symbol"))
    elif source=="yonepse_tail":
        p=ROOT/"data/staging/yonepse_floorsheet_tail"/f"{date}.json"
        j=json.loads(p.read_text());cols=j["columns"];tx=j["transactions"]
        idx={c:i for i,c in enumerate(cols)}
        for t in tx:
            rec={"time":t[idx["time"]],"contract_no":str(t[idx["contractId"]]),
                 "stock_symbol":IDMAP.get(str(t[idx["stockId"]]),""),
                 "quantity":t[idx["qty"]],"rate":t[idx["rate"]],"amount":t[idx["amount"]]}
            ok,why,n=T.validate_tx(rec)
            yield (n,None,rec.get("stock_symbol")) if ok else (None,why,rec.get("stock_symbol"))
    elif source=="mazinod13":
        p=ROOT/"data/staging/mazinod13_floorsheet"/f"{date}.csv"
        for r in csv.DictReader(open(p)):
            rec={"time":iso_to_hms(r.get("tradeTime","")),"contract_no":r.get("contractId",""),
                 "stock_symbol":r.get("stockSymbol",""),"quantity":r.get("contractQuantity"),
                 "rate":r.get("contractRate"),"amount":r.get("contractAmount")}
            ok,why,n=T.validate_tx(rec)
            yield (n,None,rec.get("stock_symbol")) if ok else (None,why,rec.get("stock_symbol"))

def ref_bars(date):
    p=ROOT/"data/staging/srijan_nepse_data/daily"/date[:4]/f"{date}.csv"
    out={}
    if p.exists():
        for r in csv.DictReader(open(p)):
            try: out[r["symbol"]]=(Decimal(r["open"]),Decimal(r["close"]))
            except Exception: pass
    return out,p

def process_pair(date,source):
    """Return dict symbol->ledger fields."""
    per=defaultdict(list); invalid=defaultdict(int); total=defaultdict(int)
    quar=set()
    for n,why,symraw in iter_txs(date,source):
        if n is None:
            invalid[symraw or "__unknown__"]+=1
            if symraw: total[symraw]+=1   # invalid rows still count against coverage
            continue
        sym=n[3]; total[sym]+=1; per[sym].append(n)
    # session-level dedup conflicts
    alltx=[t for lst in per.values() for t in lst]
    uniq,benign,qgroups=T.dedup_group(alltx)
    qsyms=set()
    for g in qgroups:
        for t in alltx:
            if t[2]==g["contract_id"]: qsyms.add(t[3])
    bars,bp=ref_bars(date)
    ref_sha=sha(bp) if bp.exists() else None
    out={}
    for sym,txs in per.items():
        valid=len(txs)
        # remove benign dups for aggregation? keep unique via dedup on symbol scope
        # re-dedup within symbol
        u,b,q=T.dedup_group(txs)
        sym_quar=len(q)>0
        txs_sorted=sorted(u,key=lambda x:(x[0],x[2]))
        cov=valid/total[sym] if total[sym] else 0
        rec={"date":date,"symbol":sym,"source":source,
             "txn_count_raw":str(total[sym]),"valid_tx":str(valid),
             "unique_contracts":str(len(u)),"benign_dups":str(b),
             "quarantined_groups":str(len(q)),"timestamp_coverage":round(cov,4),
             "security_id":next((k for k,v in IDMAP.items() if v==sym),""),
             "ref_open":"", "ref_close":"", "open":"", "close":"",
             "open_tx_contract":"","open_tx_time":"","close_tx_contract":"","close_tx_time":"",
             "high":"","low":"","volume":"","turnover":"",
             "open_match":False,"close_match":False,"ref_sha256":ref_sha or "",
             "decision":"","restrictions":""}
        if txs_sorted:
            rates=[t[5] for t in txs_sorted]
            rec.update(open=str(rates[0]),close=str(rates[-1]),
                high=str(max(rates)),low=str(min(rates)),
                volume=str(sum(t[4] for t in txs_sorted)),
                turnover=str(sum(t[5]*t[4] for t in txs_sorted)),
                open_tx_contract=txs_sorted[0][2],open_tx_time=txs_sorted[0][1],
                close_tx_contract=txs_sorted[-1][2],close_tx_time=txs_sorted[-1][1])
        if sym in bars:
            rec["ref_open"]=str(bars[sym][0]);rec["ref_close"]=str(bars[sym][1])
            try:
                rec["open_match"]=Decimal(rec["open"])==bars[sym][0] if rec["open"] else False
                rec["close_match"]=Decimal(rec["close"])==bars[sym][1] if rec["close"] else False
            except Exception: pass
        # decision
        if sym_quar: rec["decision"]="RESTRICTED_DUP_CONFLICT";rec["restrictions"]="conflicting_duplicate_contracts"
        elif cov<0.99: rec["decision"]="RESTRICTED_PARTIAL_COVERAGE";rec["restrictions"]="timestamp_coverage_below_0.99"
        elif not rec["ref_open"]: rec["decision"]="RESTRICTED_NO_REFERENCE";rec["restrictions"]="missing_reference_bars"
        elif not rec["open_match"] or not rec["close_match"]:
            rec["decision"]="RESTRICTED_OC_MISMATCH";rec["restrictions"]="open_or_close_differs_from_reference"
        else: rec["decision"]="VERIFIED_OC"
        out[sym]=rec
    # pair-level integrity row when invalids exist or nothing emitted
    if invalid or not out:
        inv_total=sum(invalid.values())
        key=f"__PAIR__{date}|{source}"
        out[key]={"date":date,"symbol":"__PAIR__","source":source,
            "txn_count_raw":str(sum(total.values())),"valid_tx":str(sum(len(v) for v in per.values())),
            "unique_contracts":"","benign_dups":"","quarantined_groups":"",
            "timestamp_coverage":round((sum(len(v) for v in per.values())/sum(total.values())),4) if sum(total.values()) else 0,
            "security_id":"","ref_open":"","ref_close":"","open":"","close":"",
            "open_tx_contract":"","open_tx_time":"","close_tx_contract":"","close_tx_time":"",
            "high":"","low":"","volume":"","turnover":"","open_match":False,"close_match":False,
            "ref_sha256":"","decision":"RESTRICTED_PAIR_INTEGRITY" if invalid else "RESTRICTED_EMPTY",
            "restrictions":f"invalid_records:{inv_total}" if invalid else "no_valid_transactions",
            "invalid_records":str(inv_total)}
    return out,dict(invalid)

def main():
    pairs=[(r["date"],r["source"]) for r in csv.DictReader(open(CLS))]
    ck=json.loads(CKPT.read_text()) if CKPT.exists() else {"done":[],"pair_hashes":{},"methodology":METHODOLOGY_VERSION}
    if ck.get("methodology") and ck["methodology"]!=METHODOLOGY_VERSION:
        raise SystemExit("FATAL: methodology version changed; restart required")
    pair_hashes=ck.get("pair_hashes",{})
    # fail closed if any completed pair's input or reference changed
    bad=[]
    for key in ck.get("done",[]):
        d,src=key.split("|",1)
        cur=SRC_SHA.get(src,lambda x:None)(d)
        rec=pair_hashes.get(key,{})
        if cur and rec.get("source_sha256") and cur!=rec["source_sha256"]: bad.append(key)
        part_p=EV/"t13_ledger_parts"/f"{d}__{src}.jsonl"
        if part_p.exists() and rec.get("output_sha256") and sha(part_p)!=rec["output_sha256"]: bad.append(key+"|output_changed")
        bp=ROOT/"data/staging/srijan_nepse_data/daily"/d[:4]/f"{d}.csv"
        cur_ref=sha(bp) if bp.exists() else None
        if cur_ref and rec.get("ref_sha256") and cur_ref!=rec["ref_sha256"]: bad.append(key+"|ref")
        part_p=EV/"t13_ledger_parts"/f"{d}__{src}.jsonl"
        if not part_p.exists(): bad.append(key+"|missing_output")
        elif not rec:
            # lazy backfill for pairs processed before hash binding existed
            _,bp2=ref_bars(d)
            pair_hashes[key]={"source_sha256":SRC_SHA.get(src,lambda x:None)(d),
                "ref_sha256":sha(bp2) if bp2.exists() else None,"output_sha256":sha(part_p)}
    if bad: raise SystemExit(f"FATAL: {len(bad)} inputs/outputs changed or missing; restart required: {bad[:5]}")
    done=set(ck["done"])
    # candidate keys for join
    cands={}
    if CAND.exists():
        with gzip.open(CAND,"rt") as f:
            for r in csv.DictReader(f): cands[(r["date"],r["symbol"],r["source"])]=r
    JSONL=EV/"t13_ledger_rows.jsonl"
    # resume-safe: rows appended per pair; on restart, truncate jsonl to done pairs is complex ->
    # instead write per-pair part files
    PART=EV/"t13_ledger_parts";PART.mkdir(exist_ok=True)
    invalid_total=defaultdict(int)
    for date,source in pairs:
        key=f"{date}|{source}"
        if key in done: continue
        res,inv=process_pair(date,source)
        part=PART/f"{date}__{source}.jsonl"
        with open(part,"w") as pf:
            for sym,rec in res.items(): pf.write(json.dumps(rec)+"\n")
        for k,v in inv.items(): invalid_total[k]+=v
        done.add(key)
        _,bp=ref_bars(date)
        pair_hashes[key]={"source_sha256":SRC_SHA.get(source,lambda x:None)(date),
                          "ref_sha256":sha(bp) if bp.exists() else None,
                          "output_sha256":sha(part)}
        CKPT.write_text(json.dumps({"done":sorted(done),"invalid_total":dict(invalid_total),
            "pair_hashes":pair_hashes,"methodology":METHODOLOGY_VERSION}))
    # merge all part files -> csv.gz
    fields=None; n=0; dec=defaultdict(int)
    cands={}
    if CAND.exists():
        with gzip.open(CAND,"rt") as f:
            for r in csv.DictReader(f): cands[(r["date"],r["symbol"],r["source"])]=r
    recs=[]
    for part in sorted(PART.glob("*.jsonl")):
        for line in open(part):
            recs.append(json.loads(line))
    fields=sorted({k for r in recs for k in r})
    with gzip.open(OUT,"wt",newline="") as fo:
        w=csv.DictWriter(fo,fieldnames=fields,extrasaction="ignore");w.writeheader()
        for rec in recs:
            ck_=cands.get((rec["date"],rec["symbol"],rec["source"]))
            if ck_:
                rec["candidate_txn_count"]=ck_.get("txn_count","")
                rec["candidate_evidence"]=ck_.get("evidence","")
            w.writerow(rec);n+=1;dec[rec["decision"]]+=1
    summ={"task":"T13_security_ledger","pairs":len(pairs),"symbols_ledgered":n,
          "decision_counts":dict(dec),"invalid_records_total":dict(invalid_total),
          "candidate_rows":len(cands),
          "note":"per-symbol decisions; session-level agreement never promotes mismatched symbols",
          "admitted_records":0}
    (EV/"t13_ledger_summary.json").write_text(json.dumps(summ,indent=1))
    print(json.dumps(summ,indent=1))

if __name__=="__main__": main()
