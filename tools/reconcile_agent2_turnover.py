"""Reconstruct the original 201 HOLD-only turnover candidates from two pinned ZIPs."""
import argparse
import csv
import hashlib
import io
import json
import zipfile
import os
import tempfile
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

ACQUISITION="6290fb8db109a78eb73ea0459e4749174244ce38ad45edf1bbdb6ddb65e5233c"
RECOVERY="2dace52126729886ef6640d833c71a2c6c41ae1fc4a80bd546f664c4cd257a9f"
MEMBER="69f3ee759307a011c5de86985405974e0e50c6ccd84cff07b1d7cbe39d9d6b82"
OUTPUT="31941c88165f06c4578bf9408e8eed1613d864095bd1dc1bdb7a16c6c2ede765"
DAY="2026-07-24"

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def rows(raw):
    yield from csv.DictReader(io.StringIO(raw.decode("utf-8"),newline=""))

def number(value):
    n=Decimal(value)
    if not n.is_finite() or n<=0:
        raise ValueError("Invalid positive numeric field")
    return n

def aggregate(records):
    seen=set()
    groups=defaultdict(list)
    for r in records:
        tx=r["transaction"]
        if not tx.isdigit() or not tx.startswith(DAY.replace("-","")) or tx in seen or r["date"]!=DAY:
            raise ValueError("Duplicate or invalid transaction/date")
        seen.add(tx)
        q,p,a=map(number,(r["quantity"],r["rate"],r["amount"]))
        if q!=q.to_integral_value() or q*p!=a:
            raise ValueError("Invalid quantity or amount")
        groups[r["symbol"]].append((q,p,a))
    return {s:dict(volume=sum(x[0] for x in v),high=max(x[1] for x in v),low=min(x[1] for x in v),amount=sum(x[2] for x in v),contracts=len(v)) for s,v in groups.items()}

def disposition(r,ch,g):
    return dict(symbol=r["symbol"],security_id=r["security_id"],trade_date=DAY,chukul_amount=str(ch),socrate_amount=str(g["amount"]),difference="0.0",volume=str(g["volume"]),high=str(g["high"]),low=str(g["low"]),contracts=g["contracts"],source_sha256=MEMBER,urek_status="MISSING_FILE",disposition="AGREEMENT_REVIEW",action="HOLD",eligible="false")

def publish(records,output,expected):
    """Verify staged bytes before atomic, no-overwrite publication."""
    if output.exists():
        raise FileExistsError(output)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode="w",newline="",encoding="utf-8",dir=output.parent,prefix=".turnover-",delete=False) as f:
            temp=Path(f.name)
            w=csv.DictWriter(f,fieldnames=list(records[0]),lineterminator="\n")
            w.writeheader()
            w.writerows(records)
            f.flush()
            os.fsync(f.fileno())
        if sha(temp.read_bytes())!=expected:
            raise ValueError("Reconstructed output differs from original disposition CSV")
        os.link(temp,output)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)

def build(acquisition,recovery,output):
    for path,pin in ((acquisition,ACQUISITION),(recovery,RECOVERY)):
        if sha(path.read_bytes())!=pin:
            raise ValueError("Archive SHA256 mismatch")
    with zipfile.ZipFile(acquisition) as z:
        names=[n for n in z.namelist() if n.endswith("floorsheet_2026-07-24.csv") and "socrateai-official" in n]
        if len(names)!=1:
            raise ValueError("Missing/ambiguous session member")
        raw=z.read(names[0])
        if sha(raw)!=MEMBER:
            raise ValueError("Member digest mismatch")
        groups=aggregate(rows(raw))
    if len(groups)!=353 or sum(v["contracts"] for v in groups.values())!=70158:
        raise ValueError("Captured session population mismatch")
    with zipfile.ZipFile(recovery) as z:
        candidates=[r for r in rows(z.read("turnover_review_hold.csv")) if r["trade_date"]==DAY and r["review_class"]=="SINGLE_SOURCE_RESTRICTED" and r["floorsheet_sources"]=="chukul"]
    if len(candidates)!=201 or len({r["symbol"] for r in candidates})!=201:
        raise ValueError("Candidate population mismatch")
    result=[]
    for r in sorted(candidates,key=lambda x:x["symbol"]):
        if r["action"]!="HOLD" or r["eligible"]!="false" or r["turnover_value"]:
            raise ValueError("Unexpected source admission state")
        ch=number(r["floorsheet_detail"].split("=",1)[1])
        g=groups[r["symbol"]]
        if ch!=g["amount"]:
            raise ValueError("Candidate turnover mismatch")
        result.append(disposition(r,ch,g))
    publish(result,output,OUTPUT)
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("acquisition","recovery","output"):
        p.add_argument("--"+name,type=Path,required=True)
    result=build(**vars(p.parse_args()))
    print(json.dumps({"rows":len(result),"sha256":OUTPUT,"admitted_records":0,"production":"HOLD"},sort_keys=True))
