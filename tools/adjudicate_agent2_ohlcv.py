"""Compare pinned floorsheet sources and adjudicate price-range differences without admission."""
import argparse
from tools.agent2_price_methodology import classify, missing_contracts
import csv
import hashlib
import io
import json
import zipfile
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

DAY="2026-07-24"
ARCHIVE="f3254cf9a563af80c79cbe1258858b4cac063b15a64841efba5c67851cd2c673"
OHLCV="ed2a2ae067a5e5f1ef7579142282551b96f123fbe78d3f55811ea7915ce8f389"
SOCRATE="69f3ee759307a011c5de86985405974e0e50c6ccd84cff07b1d7cbe39d9d6b82"
SAMIR_BLOB="fc555b417eac4b912b315f3920720fb54a25f9ee"
CANDIDATES="31941c88165f06c4578bf9408e8eed1613d864095bd1dc1bdb7a16c6c2ede765"

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def rows(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"),newline="")))

def decimal(value):
    n=Decimal(value.replace(",",""))
    if not n.is_finite() or n<=0:
        raise ValueError("Invalid positive numeric field")
    return n

def normalize(records, source):
    result={}
    for r in records:
        tx=r["contract_no" if source=="samir" else "transaction"]
        symbol=r["stock_symbol" if source=="samir" else "symbol"]
        if not tx.isascii() or not tx.isdigit() or not tx.startswith(DAY.replace("-","")) or tx in result or r["date"]!=DAY or not symbol:
            raise ValueError("Duplicate or invalid contract/date/symbol")
        q,p,a=(decimal(r[f]) for f in ("quantity","rate","amount"))
        if q!=q.to_integral_value() or q*p!=a:
            raise ValueError("Contract amount mismatch")
        result[tx]=(symbol,r["buyer"],r["seller"],q,p,a)
    if not result:
        raise ValueError("Empty source")
    return result

def aggregates(records):
    g=defaultdict(list)
    for v in records.values():
        g[v[0]].append(v)
    out={}
    for symbol,values in g.items():
        rates=[v[4] for v in values]
        regular=[v[4] for v in values if v[3]>=10]
        out[symbol]=dict(volume=sum(v[3] for v in values),turnover=sum(v[5] for v in values),high=max(rates),low=min(rates),quantity_ge_10_high=max(regular) if regular else None,quantity_ge_10_low=min(regular) if regular else None,contracts=len(values),small_quantity_contracts=sum(v[3]<10 for v in values))
    return out

def delta(candidate,baseline):
    d=candidate-baseline
    return dict(signed=str(d),absolute=str(abs(d)),signed_pct=str(d/baseline*100) if baseline else None)

def adjudicate(ohlcv,candidates,socrate,samir):
    a,b=aggregates(socrate),aggregates(samir)
    cm={(r["symbol"],r["security_id"],r["trade_date"]):r for r in candidates}
    if len(cm)!=len(candidates):
        raise ValueError("Duplicate candidate key")
    out=[]
    seen=set()
    missing=socrate.keys()-samir.keys()
    extra=samir.keys()-socrate.keys()
    conflicts={k for k in socrate.keys()&samir.keys() if socrate[k]!=samir[k]}
    for r in ohlcv:
        k=(r["symbol"],r["security_id"],r["trade_date"])
        if k in seen or k not in cm or r["eligible"]!="false" or r["action"]!="HOLD":
            raise ValueError("Invalid OHLCV candidate key/control")
        seen.add(k)
        c=cm[k]; s=k[0]; x=a[s]; y=b.get(s)
        if any(x[f]!=Decimal(c[f]) for f in ("volume","high","low")) or x["turnover"]!=Decimal(c["socrate_amount"]):
            raise ValueError("Socrate candidate mismatch")
        details=[]
        for layer in json.loads(r["layer_evidence"]):
            values={f:Decimal(layer["values"][f]) for f in ("volume","high","low")}
            details.append(dict(original=layer,all_trade_differences={f:delta(x[f],values[f]) for f in values},quantity_ge_10_range_matches=(x["quantity_ge_10_high"]==values["high"] and x["quantity_ge_10_low"]==values["low"])))
        filtered_match=bool(details) and all(d["quantity_ge_10_range_matches"] for d in details)
        fields=sorted({f for d in details for f,v in d["original"]["checks"].items() if v=="DIFFERENT"})
        source_matches=y is not None and all(x[f]==y[f] for f in ("volume","high","low","turnover"))
        out.append(dict(symbol=s,security_id=k[1],trade_date=k[2],original_disposition=r["disposition"],discrepancy_class="+".join(fields) or "none",diagnostic="QUANTITY_GE_10_RANGE_MATCH" if filtered_match else "RESIDUAL_RANGE_MISMATCH",socrate=json.dumps(x,default=str,sort_keys=True),samir=json.dumps(y,default=str,sort_keys=True),samir_candidate_aggregate_match=str(source_matches).lower(),missing_samir_contracts=sum(socrate[t][0]==s for t in missing),extra_samir_contracts=sum(samir[t][0]==s for t in extra),conflicting_contracts=sum(socrate[t][0]==s or samir[t][0]==s for t in conflicts),layer_comparisons=json.dumps(details,sort_keys=True),source_independence="UNVERIFIED",session_validity="UNVERIFIED",session_completeness="UNVERIFIED",corporate_action_clearance="UNVERIFIED",methodology_classification=classify(k[2],None,filtered_match),open_close_authentication="UNVERIFIED_NO_CHRONOLOGY",action="HOLD",eligible="false"))
    if seen!=set(cm):
        raise ValueError("Missing OHLCV candidates")
    return out,dict(socrate_contracts=len(socrate),samir_contracts=len(samir),missing_samir=len(missing),extra_samir=len(extra),conflicting=len(conflicts),exact_contract_matches=len(socrate.keys()&samir.keys())-len(conflicts))

def run(artifact,socrate,samir,candidates,output):
    raw=artifact.read_bytes()
    if sha(raw)!=ARCHIVE:
        raise ValueError("Artifact checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        original=z.read("ohlcv_dispositions.csv")
    sr=socrate.read_bytes(); sw=samir.read_bytes(); cr=candidates.read_bytes()
    if sha(original)!=OHLCV or sha(sr)!=SOCRATE or sha(cr)!=CANDIDATES:
        raise ValueError("Pinned input digest mismatch")
    if hashlib.sha1(b"blob "+str(len(sw)).encode()+b"\0"+sw).hexdigest()!=SAMIR_BLOB:
        raise ValueError("Samir blob mismatch")
    a=normalize(rows(sr),"socrate"); b=normalize(rows(sw),"samir")
    if len(a)!=70158:
        raise ValueError("Original contract count mismatch")
    result,stats=adjudicate(rows(original),rows(cr),a,b)
    mismatches=[r for r in result if r["original_disposition"]=="VOLUME_OR_RANGE_MISMATCH"]
    if len(result)!=201 or len(mismatches)!=55:
        raise ValueError("Population mismatch")
    output.mkdir(exist_ok=False)
    for name,data in (("all_201_dispositions.csv",result),("discrepancy_55_ledger.csv",mismatches)):
        with (output/name).open("x",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator="\n")
            w.writeheader();w.writerows(data)
    missing=missing_contracts(a,b)
    with (output/"missing_samir_contracts.csv").open("x",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=["contract_id","symbol","buyer","seller","quantity","rate","amount","action","eligible"],lineterminator="\n")
        w.writeheader();w.writerows(missing)
    totals={name:{"quantity":str(sum(v[3] for v in source.values())),"turnover":str(sum(v[5] for v in source.values())),"contracts":len(source)} for name,source in (("socrate",a),("samir",b))}
    print(json.dumps({"missing_contracts":missing,"source_totals":totals},sort_keys=True))
    manifest=dict(source_totals=totals,missing_quantity=str(sum(Decimal(r["quantity"]) for r in missing)),missing_turnover=str(sum(Decimal(r["amount"]) for r in missing)),input_sha256={"artifact":ARCHIVE,"ohlcv":OHLCV,"socrate":SOCRATE,"samir":sha(sw),"candidate":CANDIDATES},contract_comparison=stats,diagnostic_counts=dict(Counter(r["diagnostic"] for r in mismatches)),candidate_aggregate_matches=sum(r["samir_candidate_aggregate_match"]=="true" for r in result),output_sha256={p.name:sha(p.read_bytes()) for p in sorted(output.iterdir())},admitted_records=0,production="HOLD",ai_buy="DISABLED")
    (output/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    print(json.dumps(manifest,sort_keys=True))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for n in ("artifact","socrate","samir","candidates","output"):
        p.add_argument("--"+n,type=Path,required=True)
    run(**vars(p.parse_args()))
