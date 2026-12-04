"""T02/R39/R42 + R43/R44/R49/R50: per-security eligibility ledger.

Reprocesses the 207 VERIFIED_TIMESTAMP date-source pairs with strict
t13_strict_timestamp v2 validation (integer-us ordering, timestamp-aware
duplicate quarantine, session-phase bounds, Decimal rounding review).

Per-symbol decision (NO session-level promotion):
 VERIFIED_OC              — all txs valid, no rounding review, unique contracts,
                            open&close(first/last executed) == reference
 RESTRICTED_<why>         — dup_conflict|partial_coverage|rounding_review|
                            no_reference|oc_mismatch|pair_integrity|empty
open/close are FIRST/LAST EXECUTED prices from timestamp order — explicitly
NOT official exchange open/close (those are ref_open/ref_close).
"""
import csv, json, gzip, hashlib, sys
from pathlib import Path
from decimal import Decimal
from collections import defaultdict, Counter

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t13_strict_timestamp as T

EV=ROOT/"evidence"
CLS=EV/"t05_chronology_classification_v2.csv"
CAND=EV/"t05_oc_promotion_candidates.csv.gz"
OUT=EV/"t13_security_eligibility_ledger.csv.gz"
CKPT=EV/"t13_ledger_checkpoint.json"
METHODOLOGY_VERSION="t13-strict-timestamp-2.6.2"
SRC_SHA={"hf":lambda d: sha(ROOT/"data/staging/hf_floorsheet"/f"{d}.csv.gz"),
         "yonepse_tail":lambda d: sha(ROOT/"data/staging/yonepse_floorsheet_tail"/f"{d}.json"),
         "mazinod13":lambda d: sha(ROOT/"data/staging/mazinod13_floorsheet"/f"{d}.csv")}

def sha(p):
    try: return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception: return None

IDMAP={}
for r in csv.DictReader(open(ROOT/"data/staging/nepsepy_2026-11-23/security_directory.csv",encoding="utf-8-sig")):
    IDMAP[r["id"]]=r["symbol"]
SYM2ID={v:k for k,v in IDMAP.items()}

# T01/R80-82: effective-dated identity fallback — official NEPSE listing
# register (includes delisted instruments absent from active directory).
LCMAP={}   # symbol -> {"id","instrument_type","status"}
_lc=ROOT/"data/staging/nepsepy_2026-11-23/listed_companies.csv"
if _lc.exists():
    for r in csv.DictReader(open(_lc,encoding="utf-8-sig")):
        sym=(r.get("symbol") or "").strip()
        if sym: LCMAP[sym]={"id":(r.get("id") or "").strip(),
            "instrument_type":(r.get("instrumentType") or "").strip(),
            "status":(r.get("status") or "").strip()}

# Agent1 G12 effective-dated security master (PR#85) — used ONLY as
# conflict evidence: where it contradicts a positive Equity classification
# from the listing registers, the observation is restricted pending
# adjudication. Never used to promote.
G12MAP={}
_g12=ROOT/"evidence/agent1_g12_security_master_2026-12-04.csv"
if _g12.exists():
    for r in csv.DictReader(open(_g12)):
        sym=(r.get("symbol") or "").strip()
        if sym: G12MAP[sym]=(r.get("instrument_class") or "").strip()
G12_EQUITY_CLASSES={"EQUITY"}

def identity_conflict(sym):
    """Positive Equity claim in listing registers contradicted by G12
    non-equity class -> conflict requiring adjudication."""
    e=LCMAP.get(sym)
    lc_type=e["instrument_type"] if e else ""
    if lc_type=="Equity" and sym in G12MAP and G12MAP[sym] not in G12_EQUITY_CLASSES:
        return f"g12:{G12MAP[sym]}"
    return ""

def identity_for(sym):
    """Return (security_id, instrument_type, identity_source).
    listed_companies.instrumentType is authoritative for instrument class:
    security_directory contains mutual funds/NCDs/preference shares that a
    naive 'Equity' label would misclassify (F04)."""
    e=LCMAP.get(sym)
    if sym in SYM2ID:
        # no default: missing instrument-type evidence stays "" (unknown)
        it=(e["instrument_type"] if e and e["instrument_type"] else "")
        return SYM2ID[sym],it,"security_directory"
    if e and e["id"]:
        return e["id"],e["instrument_type"] or "","listed_companies"
    return "","","unresolved"

def iso_to_hms(s):
    # "2026-11-04T10:46:00.00274" -> "10:46:00.00274"
    return s.split("T",1)[1] if "T" in s else s

def iter_txs(date,source):
    """Yield (normalized_or_None, reason_or_None, symbol_or_None) per record."""
    if source=="hf":
        p=ROOT/"data/staging/hf_floorsheet"/f"{date}.csv.gz"
        with gzip.open(p,"rt",newline="") as f:
            cq=T.conflict_cids(date)
            for r in csv.DictReader(f):
                ok,why,rd,n=T.validate_tx(r)
                if ok and n is not None and n[2] in cq:
                    # T22-CONFLICT: normalized id matches a chukul transaction
                    # with different content -> quarantined, counted as invalid
                    yield (None,"t22_conflict_quarantined",r.get("stock_symbol"))
                else:
                    yield (n,None,r.get("stock_symbol")) if ok else (None,why,r.get("stock_symbol"))
    elif source=="yonepse_tail":
        p=ROOT/"data/staging/yonepse_floorsheet_tail"/f"{date}.json"
        j=json.loads(p.read_text());cols=j["columns"];tx=j["transactions"]
        idx={c:i for i,c in enumerate(cols)}
        for t in tx:
            rec={"time":t[idx["time"]],"contract_no":str(t[idx["contractId"]]),
                 "stock_symbol":IDMAP.get(str(t[idx["stockId"]]),""),
                 "quantity":t[idx["qty"]],"rate":t[idx["rate"]],"amount":t[idx["amount"]],
                 "buyer":t[idx["buyer"]],"seller":t[idx["seller"]]}
            ok,why,rd,n=T.validate_tx(rec)
            yield (n,None,rec.get("stock_symbol")) if ok else (None,why,rec.get("stock_symbol"))
    elif source=="mazinod13":
        p=ROOT/"data/staging/mazinod13_floorsheet"/f"{date}.csv"
        for r in csv.DictReader(open(p)):
            rec={"time":iso_to_hms(r.get("tradeTime","")),"contract_no":r.get("contractId",""),
                 "stock_symbol":r.get("stockSymbol",""),"quantity":r.get("contractQuantity"),
                 "rate":r.get("contractRate"),"amount":r.get("contractAmount"),
                 "buyerMemberId":r.get("buyerMemberId"),"sellerMemberId":r.get("sellerMemberId")}
            ok,why,rd,n=T.validate_tx(rec,buyer_field="buyerMemberId",seller_field="sellerMemberId")
            yield (n,None,rec.get("stock_symbol")) if ok else (None,why,rec.get("stock_symbol"))

def ref_bars(date):
    p=ROOT/"data/staging/srijan_nepse_data/daily"/date[:4]/f"{date}.csv"
    out={}
    if p.exists():
        for r in csv.DictReader(open(p)):
            try: out[r["symbol"]]=(Decimal(r["open"]),Decimal(r["close"]))
            except Exception: pass
    return out,p

def _fmt_us(us):
    return f"{us//3600000000:02d}:{(us//60000000)%60:02d}:{(us//1000000)%60:02d}.{us%1000000:06d}"

def process_pair(date,source):
    """Return (dict symbol->ledger fields, invalid_reasons Counter)."""
    per=defaultdict(list); invalid=defaultdict(Counter); total=defaultdict(int)
    for n,why,symraw in iter_txs(date,source):
        if n is None:
            key=symraw or "__unknown__"
            invalid[key][why]+=1
            if symraw: total[symraw]+=1   # invalid rows still count against coverage
            continue
        sym=n[3]; total[sym]+=1; per[sym].append(n)
    bars,bp=ref_bars(date)
    ref_sha=sha(bp) if bp.exists() else None
    out={}
    for sym,txs in per.items():
        valid=len(txs)
        u,b,q,rounding=T.dedup_group(txs)
        cov=valid/total[sym] if total[sym] else 0
        rec={"date":date,"symbol":sym,"source":source,
             "txn_count_raw":str(total[sym]),"valid_tx":str(valid),
             "unique_contracts":str(len(u)),"benign_dups":str(b),
             "quarantined_groups":str(len(q)),"rounding_review":str(rounding),
             "timestamp_coverage":round(cov,4),
             "security_id":identity_for(sym)[0],
             "instrument_type":identity_for(sym)[1],
             "identity_source":identity_for(sym)[2],
             "invalid_by_reason":json.dumps(dict(invalid.get(sym,{}))),
             "ref_open":"", "ref_close":"", "open":"", "close":"",
             "first_exec_price":"","last_exec_price":"",
             "first_exec_time":"","last_exec_time":"",
             "open_tx_contract":"","open_tx_time":"","close_tx_contract":"","close_tx_time":"",
             "open_semantics":"FIRST_LAST_EXECUTED_PRICE_NOT_OFFICIAL_OC",
             "high":"","low":"","volume":"","turnover":"",
             "open_match":False,"close_match":False,"ref_sha256":ref_sha or "",
             "decision":"","restrictions":""}
        if u:
            txs_sorted=sorted(u,key=lambda x:(x[0],x[2]))
            rates=[t[5] for t in txs_sorted]
            rec.update(open=str(rates[0]),close=str(rates[-1]),
                first_exec_price=str(rates[0]),last_exec_price=str(rates[-1]),
                first_exec_time=_fmt_us(txs_sorted[0][0]),last_exec_time=_fmt_us(txs_sorted[-1][0]),
                high=str(max(rates)),low=str(min(rates)),
                volume=str(sum(t[4] for t in txs_sorted)),
                turnover=str(sum(t[5]*t[4] for t in txs_sorted)),
                open_tx_contract=txs_sorted[0][2],open_tx_time=_fmt_us(txs_sorted[0][0]),
                close_tx_contract=txs_sorted[-1][2],close_tx_time=_fmt_us(txs_sorted[-1][0]))
        if sym in bars:
            rec["ref_open"]=str(bars[sym][0]);rec["ref_close"]=str(bars[sym][1])
            try:
                rec["open_match"]=Decimal(rec["open"])==bars[sym][0] if rec["open"] else False
                rec["close_match"]=Decimal(rec["close"])==bars[sym][1] if rec["close"] else False
            except Exception: pass
        # decision — strictest first
        if len(q)>0: rec["decision"]="RESTRICTED_DUP_CONFLICT";rec["restrictions"]="conflicting_duplicate_contracts"
        elif cov<0.99: rec["decision"]="RESTRICTED_PARTIAL_COVERAGE";rec["restrictions"]="timestamp_coverage_below_0.99"
        elif rounding>0: rec["decision"]="RESTRICTED_ROUNDING_REVIEW";rec["restrictions"]=f"unverified_arithmetic_deviation:{rounding}"
        elif not rec["ref_open"]: rec["decision"]="RESTRICTED_NO_REFERENCE";rec["restrictions"]="missing_reference_bars"
        elif not rec["open_match"] or not rec["close_match"]:
            rec["decision"]="RESTRICTED_OC_MISMATCH";rec["restrictions"]="first_last_exec_differs_from_reference"
        elif not rec["security_id"]:
            # R80-R82: unresolved security identity cannot bind to canonical
            # security master -> restricted even when OC verifies
            rec["decision"]="RESTRICTED_IDENTITY_UNRESOLVED";rec["restrictions"]="no_security_master_mapping"
        elif identity_conflict(sym):
            # authorized sources disagree on instrument class (listing
            # register says Equity, G12 master says non-equity) ->
            # fail-closed restriction pending adjudication
            rec["decision"]="RESTRICTED_INSTRUMENT_TYPE_CONFLICT"
            rec["restrictions"]=f"identity_conflict:{identity_conflict(sym)}"
        elif not rec.get("instrument_type"):
            # identity resolved but instrument class unverifiable -> cannot
            # certify equity eligibility (covers promoter-share classes and
            # any future symbols lacking listing-register classification)
            rec["decision"]="RESTRICTED_INSTRUMENT_TYPE_UNKNOWN"
            rec["restrictions"]="instrument_type_evidence_missing"
        elif rec["instrument_type"]!="Equity":
            # resolved non-equity instrument (mutual fund / NCD / preference)
            # — identity known but outside equity eligibility scope
            rec["decision"]="RESTRICTED_NON_EQUITY_INSTRUMENT"
            rec["restrictions"]=f"instrument_type:{rec['instrument_type']}"
        else: rec["decision"]="VERIFIED_OC"
        out[sym]=rec
    # T02/R-denominator: symbols whose EVERY record is invalid/quarantined
    # still hold a candidate disposition — emit an explicit restricted row
    # instead of silently dropping the observation.
    for sym in sorted(set(total)-set(per)):
        rec={"date":date,"symbol":sym,"source":source,
             "txn_count_raw":str(total[sym]),"valid_tx":"0",
             "unique_contracts":"0","benign_dups":"0",
             "quarantined_groups":"0","rounding_review":"0",
             "timestamp_coverage":0.0,
             "security_id":identity_for(sym)[0],
             "instrument_type":identity_for(sym)[1],
             "identity_source":identity_for(sym)[2],
             "invalid_by_reason":json.dumps(dict(invalid.get(sym,{}))),
             "ref_open":"","ref_close":"","open":"","close":"",
             "first_exec_price":"","last_exec_price":"",
             "first_exec_time":"","last_exec_time":"",
             "open_tx_contract":"","open_tx_time":"",
             "close_tx_contract":"","close_tx_time":"",
             "open_semantics":"FIRST_LAST_EXECUTED_PRICE_NOT_OFFICIAL_OC",
             "high":"","low":"","volume":"","turnover":"",
             "open_match":False,"close_match":False,"ref_sha256":"",
             "decision":"RESTRICTED_NO_VALID_TRANSACTIONS",
             "restrictions":"all_records_invalid_or_quarantined:"+
                 ",".join(sorted(invalid.get(sym,{}).keys()))}
        out[sym]=rec
    # pair-level integrity row when invalids exist or nothing emitted
    inv_total=sum(sum(c.values()) for c in invalid.values())
    reason_tot=Counter()
    for c in invalid.values(): reason_tot.update(c)
    if invalid or not out:
        key=f"__PAIR__{date}|{source}"
        valid_n=sum(len(v) for v in per.values()); total_n=sum(total.values())
        out[key]={"date":date,"symbol":"__PAIR__","source":source,
            "txn_count_raw":str(total_n),"valid_tx":str(valid_n),
            "unique_contracts":"","benign_dups":"","quarantined_groups":"",
            "rounding_review":"","timestamp_coverage":round(valid_n/total_n,4) if total_n else 0,
            "security_id":"","invalid_by_reason":json.dumps(dict(reason_tot)),
            "ref_open":"","ref_close":"","open":"","close":"",
            "first_exec_price":"","last_exec_price":"","first_exec_time":"","last_exec_time":"",
            "open_tx_contract":"","open_tx_time":"","close_tx_contract":"","close_tx_time":"",
            "open_semantics":"","high":"","low":"","volume":"","turnover":"",
            "open_match":False,"close_match":False,"ref_sha256":"",
            "decision":"RESTRICTED_PAIR_INTEGRITY" if invalid else "RESTRICTED_EMPTY",
            "restrictions":f"invalid_records:{inv_total}" if invalid else "no_valid_transactions",
            "invalid_records":str(inv_total)}
    return out,invalid

def main():
    pairs=[(r["date"],r["source"]) for r in csv.DictReader(open(CLS))]
    ck=json.loads(CKPT.read_text()) if CKPT.exists() else {"done":[],"pair_hashes":{}}
    if ck.get("methodology") and ck["methodology"]!=METHODOLOGY_VERSION:
        raise SystemExit("FATAL: methodology version changed; delete checkpoint+parts and restart")
    ck["methodology"]=METHODOLOGY_VERSION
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
            _,bp2=ref_bars(d)
            pair_hashes[key]={"source_sha256":SRC_SHA.get(src,lambda x:None)(d),
                "ref_sha256":sha(bp2) if bp2.exists() else None,"output_sha256":sha(part_p)}
    if bad: raise SystemExit(f"FATAL: {len(bad)} inputs/outputs changed or missing; restart required: {bad[:5]}")
    done=set(ck["done"])
    PART=EV/"t13_ledger_parts";PART.mkdir(exist_ok=True)
    invalid_total=defaultdict(int); reason_total=Counter()
    for date,source in pairs:
        key=f"{date}|{source}"
        if key in done: continue
        res,inv=process_pair(date,source)
        part=PART/f"{date}__{source}.jsonl"
        with open(part,"w") as pf:
            for sym,rec in res.items(): pf.write(json.dumps(rec)+"\n")
        for k,c in inv.items():
            for reason,v in c.items():
                invalid_total[f"{k}|{reason}"]+=v; reason_total[reason]+=v
        done.add(key)
        _,bp=ref_bars(date)
        pair_hashes[key]={"source_sha256":SRC_SHA.get(source,lambda x:None)(date),
                          "ref_sha256":sha(bp) if bp.exists() else None,
                          "output_sha256":sha(part)}
        CKPT.write_text(json.dumps({"done":sorted(done),"invalid_total":dict(invalid_total),
            "reason_total":dict(reason_total),
            "pair_hashes":pair_hashes,"methodology":METHODOLOGY_VERSION}))
        print(f"{key} done ({len(res)} rows)",flush=True)
    # merge all part files -> csv.gz
    recs=[]
    for part in sorted(PART.glob("*.jsonl")):
        for line in open(part):
            recs.append(json.loads(line))
    fields=sorted({k for r in recs for k in r})
    cands={}
    if CAND.exists():
        with gzip.open(CAND,"rt") as f:
            for r in csv.DictReader(f): cands[(r["date"],r["symbol"],r["source"])]=r
    n=0;dec=Counter()
    with gzip.open(OUT,"wt",newline="") as fo:
        w=csv.DictWriter(fo,fieldnames=fields,extrasaction="ignore");w.writeheader()
        for rec in recs:
            ck_=cands.get((rec["date"],rec["symbol"],rec["source"]))
            if ck_:
                rec["candidate_txn_count"]=ck_.get("txn_count","")
                rec["candidate_evidence"]=ck_.get("evidence","")
            w.writerow(rec);n+=1;dec[rec["decision"]]+=1
    summ={"task":"T13_security_ledger","methodology":METHODOLOGY_VERSION,
          "pairs":len(pairs),"ledger_rows":n,"symbol_rows":sum(1 for r in recs if r["symbol"]!="__PAIR__"),
          "pair_rows":sum(1 for r in recs if r["symbol"]=="__PAIR__"),
          "decision_counts":dict(dec),"invalid_by_reason":dict(reason_total),
          "candidate_rows":len(cands),
          "note":"per-symbol decisions; open/close=first/last EXECUTED prices, not official OC; session-level agreement never promotes",
          "admitted_records":0}
    (EV/"t13_ledger_summary.json").write_text(json.dumps(summ,indent=1))
    print(json.dumps(summ,indent=1))

if __name__=="__main__": main()
