"""Read-only record-level identity and calendar reconciliation."""
import argparse
import csv
import hashlib
import json
import io
import tempfile
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from tools.build_extension import read, read_snapshot, trade_date, write
from tools.publish_recovery_exceptions import derive

BASE = Path("evidence/agent2_recovery")
INPUTS = {
    "identity": (BASE/"identity_exception_register.csv", "0dc126cbcdf4c1bfa4a650bcd9746badc8274fe3342495d94aa59e0f26a9c8c7"),
    "master": (Path("evidence/g12_effective_dated_security_master_2026-12-04.csv"), "b494ce2795bec026a3922b0d4099c6ccb7b786be8ea7c82d4fe439efaa329daa"),
    "calendar": (BASE/"calendar_review_exception_register.csv", "530b3a0415eb2262a46ba8af548c4a4956079fbe2780cfe732b033adb1c029b2"),
    "archive": (BASE/"original_recovery_artifact_16026473973.zip", "2dace52126729886ef6640d833c71a2c6c41ae1fc4a80bd546f664c4cd257a9f"),
}
SWEEP = Path("evidence/p131_lifecycle_first_trade_sweep_2026-11-30/pinned_agent2_75da8a320c078b4b948a37232dec57aa34a161d4.csv")
SWEEP_BLOB = "75da8a320c078b4b948a37232dec57aa34a161d4"

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def key(r):
    return r["symbol"], trade_date(r)

def unique(rows):
    result={}
    for r in rows:
        k=key(r)
        if k in result:
            raise ValueError("Duplicate observation: "+str(k))
        result[k]=r
    return result

def reconcile(rows, master, sweep):
    by_symbol=defaultdict(list)
    by_sid=defaultdict(list)
    for m in master:
        start,end=m["effective_from"],m["effective_to"]
        if start and end and start>end:
            raise ValueError("Reversed interval")
        by_symbol[m["symbol"]].append(m)
    for s in sweep:
        by_sid[(s["symbol"],s["security_id"])].append(s)
    for (symbol,day),r in sorted(unique(rows).items()):
        if r["action"]!="HOLD" or r["eligible"]!="false" or r["publication_authentication"]!="UNVERIFIED":
            raise ValueError("Admission state changed")
        candidates=by_symbol[symbol]
        active=[m for m in candidates if m["effective_from"] and m["effective_from"]<=day and (not m["effective_to"] or day<=m["effective_to"])]
        ids={m["security_id"] for m in active if m["security_id"]}
        sid=r["security_id"]
        evidence=by_sid[(symbol,sid)]
        if len(active)>1 or len(ids)>1:
            status="AMBIGUOUS_OR_OVERLAPPING_INTERVAL"
        elif ids=={sid} and sid:
            status="EXISTING_INTERVAL_MATCH_REVIEW"
        elif ids:
            status="CONFLICTING_SECURITY_ID"
        elif not candidates:
            status="SYMBOL_NOT_IN_MASTER"
        else:
            status="OUTSIDE_OR_UNDEFINED_VALIDITY"
        yield dict(symbol=symbol,trade_date=day,reported_security_id=sid,
            disposition=status,active_ids=";".join(sorted(ids)),
            master_intervals=json.dumps(candidates,sort_keys=True,separators=(",",":")),
            first_trade_evidence=json.dumps(evidence,sort_keys=True,separators=(",",":")),
            listing_dates=";".join(sorted({m["listing_date"] for m in candidates if m["listing_date"]})),
            observed_first_trade_dates=";".join(sorted({s["floorsheet_first_positive_date"] for s in evidence if s["floorsheet_first_positive_date"]})),
            action="HOLD",eligible="false",publication_authentication="UNVERIFIED")

def run(output, sweep_sha):
    snapshots={}
    for name,(path,digest) in INPUTS.items():
        raw=path.read_bytes()
        if sha(raw)!=digest:
            raise ValueError("SHA256 mismatch: "+str(path))
        snapshots[name]=raw
    sweep_raw=SWEEP.read_bytes()
    if hashlib.sha1(b"blob "+str(len(sweep_raw)).encode()+b"\0"+sweep_raw).hexdigest()!=SWEEP_BLOB:
        raise ValueError("P131 immutable Git blob mismatch")
    if sha(sweep_raw)!=sweep_sha:
        raise ValueError("SHA256 mismatch: "+str(SWEEP))
    output.mkdir(exist_ok=False)
    identity=list(read_snapshot(snapshots["identity"]))
    calendar=list(read_snapshot(snapshots["calendar"]))
    if len(identity)!=3623 or len(calendar)!=320:
        raise ValueError("Population mismatch")
    result=list(reconcile(identity,list(read_snapshot(snapshots["master"])),list(read_snapshot(sweep_raw))))
    write(output/"identity_dispositions.csv",result,list(result[0]))
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp)
        with zipfile.ZipFile(io.BytesIO(snapshots["archive"])) as archive:
            (tmp/"research.csv").write_bytes(archive.read("research_recovery_hold.csv"))
        derive(tmp/"research.csv",tmp/"derived")
        comparisons={}
        for name,committed in (("identity",identity),("calendar",calendar)):
            a=unique(read(tmp/"derived"/(name+"_exceptions.csv")))
            b=unique(committed)
            differences=[dict(symbol=k[0],trade_date=k[1],membership="original_only") for k in sorted(a.keys()-b.keys())]+[dict(symbol=k[0],trade_date=k[1],membership="extension_only") for k in sorted(b.keys()-a.keys())]
            write(output/(name+"_key_differences.csv"),differences,["symbol","trade_date","membership"])
            comparisons[name]=dict(original=len(a),committed=len(b),intersection=len(a.keys()&b.keys()),equal=a.keys()==b.keys(),differences=len(differences))
    manifest=dict(inputs={k:v[1] for k,v in INPUTS.items()},p131_sha256=sweep_sha,p131_git_blob=SWEEP_BLOB,identity_dispositions=dict(Counter(r["disposition"] for r in result)),key_comparisons=comparisons,admitted_records=0,production="HOLD",ai_buy="DISABLED")
    manifest["outputs"]={p.name:sha(p.read_bytes()) for p in sorted(output.iterdir())}
    (output/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    print(json.dumps(manifest,sort_keys=True))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--sweep-sha256",required=True)
    args=p.parse_args()
    run(args.output,args.sweep_sha256)
