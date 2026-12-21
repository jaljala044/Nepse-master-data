"""Read-only historical recovery review. Source agreement never admits records."""
import argparse
import csv
import hashlib
import io
import json
import tempfile
from datetime import date
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tools.build_extension import trade_date, sha

def bound(path, expected):
    raw=Path(path).read_bytes()
    if len(expected)!=64 or hashlib.sha256(raw).hexdigest()!=expected:
        raise ValueError("input hash mismatch: "+str(path))
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as stream:
        reader=csv.DictReader(stream)
        if not reader.fieldnames or len(set(reader.fieldnames))!=len(reader.fieldnames):
            raise ValueError("invalid CSV header")
        rows=[]
        for row in reader:
            if None in row or None in row.values():
                raise ValueError("invalid CSV row width")
            rows.append(row)
        return rows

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
    if len(sources)!=len(set(sources)) or not set(sources)<={"kaggle","hf","chukul"}:
        raise ValueError("invalid source labels")
    pairs=[piece.split("=",1) for piece in r["floorsheet_detail"].split(";") if piece]
    if any(len(p)!=2 for p in pairs):
        return "AGREEMENT_DETAIL_UNVERIFIED"
    labels=[p[0].strip() for p in pairs]
    if len(labels)!=len(set(labels)):
        raise ValueError("duplicate turnover detail labels")
    if set(labels)!=set(sources):
        return "AGREEMENT_DETAIL_UNVERIFIED"
    try:
        values=[Decimal(p[1]) for p in pairs]
        if any(not v.is_finite() or v<0 for v in values):
            return "AGREEMENT_DETAIL_UNVERIFIED"
        candidate=r["floorsheet_candidate"].strip()
        if not sources:
            if candidate: raise ValueError("candidate without source")
            return "UNCOVERED"
        if len(sources)==1:
            if candidate: raise ValueError("single-source candidate")
            return "SINGLE_SOURCE_RESTRICTED"
        if not candidate:
            return "SOURCE_CONFLICT" if len(set(values))>1 else "AGREEMENT_DETAIL_UNVERIFIED"
        value=Decimal(candidate)
        if not value.is_finite() or value<0 or any(v!=value for v in values):
            return "AGREEMENT_DETAIL_UNVERIFIED"
    except InvalidOperation:
        return "AGREEMENT_DETAIL_UNVERIFIED"
    return "EXACT_AGREEMENT_REVIEW"

def numeric_equal(a,b):
    try:
        x,y=Decimal(a),Decimal(b)
        if x.is_finite() and y.is_finite():
            return x==y
    except InvalidOperation:
        pass
    # Preserve invalid observations without treating them as validated numbers.
    return a==b

def reconcile(original, extension, research, overlay, master, sidecar, output, pins,
              expected=(211311,159442,177974,18532), owner_closure=None,
              owner_closure_raw=None):
    paths=dict(original=original,extension=extension,research=research,overlay=overlay,master=master,sidecar=sidecar)
    if set(pins)!=set(paths):
        raise ValueError("incomplete input pins")
    data={k:bound(v,pins[k]) for k,v in paths.items()}
    original,extension,research,overlay,master=(data[k] for k in ("original","extension","research","overlay","master"))
    if (owner_closure is None) != (owner_closure_raw is None):
        raise ValueError("owner closure payload and exact source bytes must be supplied together")
    owner_index = {}
    owner_meta = None
    if owner_closure is not None:
        from tools.build_agent2_exception_registers import (
            OWNER_CLOSURE_BLOB_SHA1, OWNER_CLOSURE_COMMIT, OWNER_CLOSURE_NAME,
            validate_owner_closure,
        )
        validated = validate_owner_closure(owner_closure_raw)
        if validated != owner_closure:
            raise ValueError("owner closure parsed payload differs from verified source bytes")
        owner_meta = {
            "source_commit": OWNER_CLOSURE_COMMIT,
            "source_git_blob_sha1": OWNER_CLOSURE_BLOB_SHA1,
            "source_sha256": hashlib.sha256(owner_closure_raw).hexdigest(),
            "source_file": OWNER_CLOSURE_NAME,
        }
        for record in owner_closure["records"]:
            key = (record["symbol"], record["trade_date"])
            if key in owner_index:
                raise ValueError("duplicate owner closure symbol/date identity: " + str(key))
            owner_index[key] = record
    sidecar_sha=pins["sidecar"]
    if (len(original),len(extension),len(research),len(research)-len(extension))!=expected:
        raise ValueError("population mismatch")
    if any(r["eligible"]!="BLOCKED" for r in original):
        raise ValueError("original admission state changed")
    sidecar_index=unique(data["sidecar"],symbol_key)
    old=unique(original,symbol_key)
    old_canonical=unique(original,canonical_key)
    if set(sidecar_index)!={k for k,r in old.items() if r["turnover_evidence"]=="SOURCE_TURNOVER_PRESENT_NOT_CARRIED"}:
        raise ValueError("sidecar key coverage mismatch")
    ext=unique(extension,symbol_key)
    dedup=unique(research,symbol_key)
    ov=unique(overlay,symbol_key)
    if set(ov)!=set(old): raise ValueError("overlay coverage mismatch")
    for key, record in owner_index.items():
        security_id = str(record["security_id"])
        if key not in old or key not in ov:
            raise ValueError("owner closure identity missing from canonical ledger: " + str(key))
        if old[key]["security_id"] != security_id or ov[key]["security_id"] != security_id:
            raise ValueError("owner closure symbol/security-ID/date mismatch: " + str(key))
    if not set(ext)<=set(dedup): raise ValueError("extension absent from research")
    master_index=defaultdict(list)
    for r in master:
        start,end=r["effective_from"],r["effective_to"]
        for boundary in (start,end):
            if boundary and date.fromisoformat(boundary).isoformat()!=boundary:
                raise ValueError("noncanonical identity boundary")
        if start and end and start>end:
            raise ValueError("reversed identity interval")
        master_index[r["symbol"]].append(r)
    stats=Counter(); recovery=[]; turnover=[]
    research_canonical=Counter(canonical_key(r) for r in research if r["security_id"])
    for key,r in dedup.items():
        day=key[1]
        ids={m["security_id"] for m in master_index[key[0]] if m["effective_from"] and m["effective_from"]<=day and (not m["effective_to"] or day<=m["effective_to"])}
        identity="CANDIDATE_MATCH" if ids=={r["security_id"]} and r["security_id"] else "UNRESOLVED_OR_CONFLICT"
        if key in ext and ext[key].get("security_id") and ext[key]["security_id"]!=r["security_id"]:
            raise ValueError("extension identity mismatch: "+str(key))
        cohort="EXISTING_EXTENSION" if key in ext else "RESIDUAL_RESEARCH"
        expected_population="nonuniverse_price_histories" if key in ext else "historydata_recovered_nonuniverse_symbols"
        if r["population"]!=expected_population: raise ValueError("population/key mismatch")
        if key in ext:
            for field in ("open","high","low","close","volume"):
                if not numeric_equal(r[field],ext[key][field]): raise ValueError("extension value mismatch: "+str(key))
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
            if r["turnover_status"]!="MISSING" or r["turnover_value"]:
                raise ValueError("missing turnover was populated")
            cls=turnover_class(r)
        else:
            s=sidecar_index[key]
            if s["security_id"]!=base["security_id"] or not numeric_equal(s["turnover"],r["turnover_value"]) or not Decimal(s["turnover"]).is_finite():
                raise ValueError("sidecar value mismatch")
            cls="PRESENT_"+r["turnover_status"]
        stats["turnover_"+cls]+=1
        owner_fields = {
            "owner_collection_status": "",
            "owner_technical_status": "",
            "owner_chart_provider": "",
            "owner_chart_open": "",
            "owner_chart_high": "",
            "owner_chart_low": "",
            "owner_chart_close": "",
            "owner_chart_volume": "",
            "owner_chart_approval_date": "",
            "owner_chart_adjustment_factor_verified": "",
            "owner_accepted_turnover_npr": "",
            "owner_observed_turnover_npr": "",
            "owner_observed_turnover_scope": "",
            "owner_independently_certified": "",
            "owner_admitted": "",
            "owner_source_commit": "",
            "owner_source_git_blob_sha1": "",
            "owner_source_sha256": "",
        }
        owner_record = owner_index.get(key)
        if owner_record is not None:
            chart_key = ("owner_approved_chart_ohlc" if owner_record["symbol"] == "MPFL"
                         else "owner_approved_chart_ohlcv")
            chart = owner_record[chart_key]
            owner_fields.update({
                "owner_collection_status": owner_record["collection_status"],
                "owner_technical_status": owner_record["technical_status"],
                "owner_chart_provider": chart["provider"],
                "owner_chart_open": chart["open"],
                "owner_chart_high": chart["high"],
                "owner_chart_low": chart["low"],
                "owner_chart_close": chart["close"],
                "owner_chart_volume": chart.get("volume", ""),
                "owner_chart_approval_date": chart["approval_date"],
                "owner_chart_adjustment_factor_verified": chart.get("adjustment_factor_verified", ""),
                "owner_accepted_turnover_npr": owner_record.get("owner_accepted_turnover_npr") or "",
                "owner_observed_turnover_npr": owner_record.get("owner_accepted_observed_turnover_npr") or "",
                "owner_observed_turnover_scope": owner_record.get("observed_turnover_scope") or "",
                "owner_independently_certified": owner_record["independently_certified"],
                "owner_admitted": owner_record["admitted"],
                "owner_source_commit": owner_meta["source_commit"],
                "owner_source_git_blob_sha1": owner_meta["source_git_blob_sha1"],
                "owner_source_sha256": owner_meta["source_sha256"],
            })
        turnover.append(dict(r,review_class=cls,source_lineage_independence="UNVERIFIED",raw_source_authentication="UNVERIFIED",action="HOLD",eligible="false",**owner_fields))
    output=Path(output)
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    with tempfile.TemporaryDirectory(prefix=".recovery-",dir=output.parent) as temp:
        staging=Path(temp)/"bundle"
        staging.mkdir()
        for name,records in (("research_recovery_hold.csv",recovery),("turnover_review_hold.csv",turnover)):
            with (staging/name).open("x",newline="",encoding="utf-8") as f:
                w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator="\n")
                w.writeheader();w.writerows(records)
        if owner_closure_raw is not None:
            (staging/OWNER_CLOSURE_NAME).write_bytes(owner_closure_raw)
        result=dict(stats,admitted_records=0,production="HOLD",ai_buy="DISABLED",input_sha256=pins)
        if owner_meta is not None:
            result["owner_closure_integration"] = {
                **owner_meta,
                "owner_review": owner_closure["owner_review"],
                "collection": owner_closure["collection"],
                "recollect": owner_closure["recollect"],
                "matched_rows": len(owner_index),
                "matched_identities": [
                    {"symbol": record["symbol"], "security_id": str(record["security_id"]),
                     "trade_date": record["trade_date"]}
                    for record in sorted(owner_index.values(), key=lambda r: (r["symbol"], str(r["security_id"]), r["trade_date"]))
                ],
                "technical_certification": "NOT_ESTABLISHED",
                "canonical_admissions": 0,
            }
        result["snapshot_rows"] = len(turnover)
        result["snapshot_kind"] = ("OWNER_CLOSURE_INTEGRATED_TECHNICAL_HOLD_REVIEW"
                                   if owner_meta is not None else "TECHNICAL_HOLD_REVIEW")
        result["output_sha256"]={p.name:sha(p) for p in sorted(staging.iterdir())}
        (staging/"recovery_manifest.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
        (staging/"SHA256SUMS.txt").write_text("".join(f"{sha(p)}  {p.name}\n" for p in sorted(staging.iterdir())))
        for k,v in paths.items():
            if sha(v)!=pins[k]: raise ValueError("input changed during build")
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        staging.rename(output)
    return result

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for name in ("original","extension","research","overlay","master","sidecar","output","pins"):
        parser.add_argument("--"+name,required=True,type=Path)
    args=vars(parser.parse_args())
    args["pins"]=json.loads(args["pins"].read_text())
    from tools.build_agent2_exception_registers import load_owner_closure
    args["owner_closure"], args["owner_closure_raw"] = load_owner_closure()
    print(json.dumps(reconcile(**args),sort_keys=True))
