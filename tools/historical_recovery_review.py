"""Read-only historical recovery review. Source agreement never admits records."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tools.build_extension import trade_date, read, sha

def bound(path, expected):
    if len(expected)!=64 or sha(path)!=expected:
        raise ValueError("input hash mismatch: "+str(path))
    return list(read(path))

def unique(rows, key):
    result={}
    for row in rows:
        k=key(row)
        if k in result:
            raise ValueError("duplicate input key: "+str(k))
        result[k]=row
    return result

def symbol_key(r):
    return r["symbol"],trade_date(r)

def canonical_key(r):
    return r["security_id"],trade_date(r)

def turnover_class(r):
    sources=[s for s in r["floorsheet_sources"].split(";") if s]
    if len(sources)!=len(set(sources)):
        raise ValueError("duplicate source labels")
    candidate=r["floorsheet_candidate"].strip()
    if not sources:
        if candidate: raise ValueError("candidate without source")
        return "UNCOVERED"
    if len(sources)==1:
        if candidate: raise ValueError("single-source candidate")
        return "SINGLE_SOURCE_RESTRICTED"
    if not candidate:
        return "SOURCE_CONFLICT"
    try:
        value=Decimal(candidate)
        detail=dict(piece.split("=",1) for piece in r["floorsheet_detail"].split(";") if "=" in piece)
        if not value.is_finite() or value<=0:
            raise ValueError("invalid turnover candidate")
        if not all(s in detail and Decimal(detail[s].strip())==value for s in sources):
            return "AGREEMENT_DETAIL_UNVERIFIED"
    except (InvalidOperation, ValueError):
        return "AGREEMENT_DETAIL_UNVERIFIED"
    return "EXACT_AGREEMENT_REVIEW"

def reconcile(original, extension, research, overlay, master, sidecar_sha, output):
    old=unique(original,symbol_key)
    old_canonical=unique(original,canonical_key)
    ext=unique(extension,symbol_key)
    dedup=unique(research,symbol_key)
    ov=unique(overlay,symbol_key)
    if set(ov)!=set(old): raise ValueError("overlay coverage mismatch")
    if not set(ext)<=set(dedup): raise ValueError("extension absent from research")
    master_index=defaultdict(list)
    for r in master: master_index[r["symbol"]].append(r)
    stats=Counter(); recovery=[]; turnover=[]
    research_canonical=Counter(canonical_key(r) for r in research if r["security_id"])
    for key,r in dedup.items():
        day=key[1]
        ids={m["security_id"] for m in master_index[key[0]] if m["effective_from"] and m["effective_from"]<=day and (not m["effective_to"] or day<=m["effective_to"])}
        identity="CANDIDATE_MATCH" if ids=={r["security_id"]} and r["security_id"] else "UNRESOLVED_OR_CONFLICT"
        cohort="EXISTING_EXTENSION" if key in ext else "RESIDUAL_RESEARCH"
        expected_population="nonuniverse_price_histories" if key in ext else "historydata_recovered_nonuniverse_symbols"
        if r["population"]!=expected_population: raise ValueError("population/key mismatch")
        if key in ext:
            for field in ("open","high","low","close","volume"):
                if r[field]!=ext[key][field]: raise ValueError("extension value mismatch: "+str(key))
        stats[cohort]+=1
        stats["identity_"+identity]+=1
        stats["original_symbol_overlap"]+=int(key in old)
        stats["original_canonical_overlap"]+=int(bool(r["security_id"]) and canonical_key(r) in old_canonical)
        stats["research_canonical_duplicate_rows"]+=int(bool(r["security_id"]) and research_canonical[canonical_key(r)]>1)
        recovery.append(dict(r,review_cohort=cohort,identity_review=identity,original_symbol_overlap=str(key in old),original_canonical_overlap=str(bool(r["security_id"]) and canonical_key(r) in old_canonical),action="HOLD",eligible="false",publication_authentication="UNVERIFIED"))
    for key,r in ov.items():
        base=old[key]
        if r["security_id"]!=base["security_id"] or r["sidecar_sha256"]!=sidecar_sha or r["ledger_turnover_evidence"]!=base["turnover_evidence"]:
            raise ValueError("overlay binding mismatch: "+str(key))
        if base["turnover_evidence"]=="SOURCE_TURNOVER_MISSING":
            cls=turnover_class(r)
        else:
            cls="PRESENT_"+r["corroboration"]
        stats["turnover_"+cls]+=1
        turnover.append(dict(r,review_class=cls,raw_source_authentication="UNVERIFIED",action="HOLD",eligible="false"))
    output=Path(output); output.mkdir(exist_ok=False)
    for name,records in (("research_recovery_hold.csv",recovery),("turnover_review_hold.csv",turnover)):
        with (output/name).open("x",newline="",encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator="\n")
            w.writeheader();w.writerows(records)
    result=dict(stats,admitted_records=0,production="HOLD",ai_buy="DISABLED")
    result["output_sha256"]={p.name:sha(p) for p in sorted(output.iterdir())}
    (output/"recovery_manifest.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    return result
