"""Hash-bound, non-admitting comparison of turnover evidence to historical OHLCV layers."""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

LAYERS = {
    "verified": ("verified/ohlcv/daily/ohlcv_verified_2026.csv", "cdeeb3c132a8ae755739ef534f40c635b9ffa658"),
    "extension": ("verified/ohlcv/daily/ohlcv_verified_2026_l4ext.csv", "8f29ea7a560de31bb6462a41d2122214f6c21d57"),
    "partial": ("partially_verified/ohlcv/ohlcv_partial_2026.csv", "f74e8b788d79a558ab95c8f91b9f2efba4bd70a2"),
    "quarantine": ("quarantine/ohlcv_quarantined_2026.csv", "732f5c77b5bedd7f161eb653d73e1549338ed99d"),
}
CANDIDATE = Path("evidence/agent2_recovery/turnover_201_dispositions.csv")
PIN = "31941c88165f06c4578bf9408e8eed1613d864095bd1dc1bdb7a16c6c2ede765"
DAY="2026-07-24"

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def read(path):
    yield from read_snapshot(Path(path).read_bytes())

def read_snapshot(raw):
    with io.StringIO(raw.decode("utf-8-sig"), newline="") as f:
        yield from csv.DictReader(f)

def numeric(value):
    try:
        n=Decimal(value)
        return n if n.is_finite() and n>0 else None
    except (InvalidOperation,TypeError):
        return None

def key(row):
    return row["symbol"],row["security_id"],row["trade_date"]

def compare(candidates,layers):
    wanted={}
    for r in candidates:
        k=key(r)
        if k in wanted or r["action"]!="HOLD" or r["eligible"]!="false" or k[2]!=DAY:
            raise ValueError("Unexpected candidate identity or admission")
        if any(numeric(r[f]) is None for f in ("volume","high","low")):
            raise ValueError("Invalid candidate values")
        wanted[k]=r
    index=defaultdict(list)
    aliases=defaultdict(set)
    symbols={k[0] for k in wanted}
    for layer,records in layers.items():
        for r in records:
            if r["trade_date"]!=DAY or r["symbol"] not in symbols:
                continue
            k=key(r)
            aliases[(k[0],k[2])].add(k[1])
            if k in wanted:
                index[k].append((layer,r))
    out=[]
    for k,r in sorted(wanted.items()):
        details=[]
        signatures=set()
        for layer,m in index[k]:
            values={f:numeric(m[f]) for f in ("open","high","low","close","volume")}
            signatures.add(tuple(values.values()))
            checks={f:("UNAVAILABLE" if values[f] is None else "MATCH" if values[f]==numeric(r[f]) else "DIFFERENT") for f in ("volume","high","low")}
            details.append(dict(layer=layer,source_id=m["source_id"],provenance_ref=m["provenance_ref"],price_basis=m["price_basis"],tier=m["tier"],values={f:m[f] for f in values},checks=checks))
        sid_conflict=bool(aliases[(k[0],k[2])]-{k[1]})
        if sid_conflict:
            disposition="IDENTITY_CONFLICT"
        elif not details:
            disposition="NO_EXACT_KEY"
        elif len(signatures)>1:
            disposition="LAYER_VALUE_CONFLICT"
        elif any(d["price_basis"]!="raw" for d in details):
            disposition="PRICE_BASIS_UNVERIFIED"
        elif any("DIFFERENT" in d["checks"].values() for d in details):
            disposition="VOLUME_OR_RANGE_MISMATCH"
        elif any("UNAVAILABLE" in d["checks"].values() for d in details):
            disposition="INCOMPLETE_OHLCV"
        else:
            disposition="VOLUME_RANGE_AGREEMENT_REVIEW"
        out.append(dict(symbol=k[0],security_id=k[1],trade_date=k[2],candidate_volume=r["volume"],candidate_high=r["high"],candidate_low=r["low"],matched_rows=len(details),other_security_ids=";".join(sorted(aliases[(k[0],k[2])]-{k[1]})),disposition=disposition,layer_evidence=json.dumps(details,sort_keys=True,separators=(",",":")),open_close_authentication="UNVERIFIED_NO_CHRONOLOGY",session_completeness="UNVERIFIED",source_independence="UNVERIFIED",action="HOLD",eligible="false"))
    return out

def run(root,out):
    candidate=root/CANDIDATE
    cand_raw=candidate.read_bytes()
    if sha(cand_raw)!=PIN:
        raise ValueError("Candidate digest mismatch")
    inputs={"candidate":PIN}
    layer_raw={}
    for layer,(path,blob) in LAYERS.items():
        raw=(root/path).read_bytes()
        if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=blob:
            raise ValueError("Layer Git blob mismatch: "+layer)
        inputs[layer]=sha(raw)
        layer_raw[layer]=raw
    records=compare(read_snapshot(cand_raw),{k:read_snapshot(v) for k,v in layer_raw.items()})
    if len(records)!=201:
        raise ValueError("Candidate count mismatch")
    out.mkdir(exist_ok=False)
    with (out/"ohlcv_dispositions.csv").open("x",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(records)
    manifest=dict(input_sha256=inputs,output_sha256=sha((out/"ohlcv_dispositions.csv").read_bytes()),counts=dict(Counter(r["disposition"] for r in records)),rows=len(records),admitted_records=0,production="HOLD")
    (out/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    print(json.dumps(manifest,sort_keys=True))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--output",type=Path,required=True)
    run(Path("."),p.parse_args().output)
