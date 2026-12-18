"""Read-only pinned calendar reconciliation, preserving research and exchange tiers."""
import hashlib
from collections import Counter
from datetime import date
from master_admission import read_csv

BASE_PIN = "c5fe82bea1796fd14a004878c1c7178a75c0bf31"
OPEN_PIN = "470d73d3409cded70cb603f4d9aeca28237c7e5b"

def pinned(data, pin):
    if hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest() != pin:
        raise ValueError("calendar blob mismatch")
    return read_csv(data)

def reconcile(base, positive):
    def index(rows):
        result = {}
        for row in rows:
            d = row["date"]
            if date.fromisoformat(d).isoformat() != d or d in result:
                raise ValueError("invalid or duplicate calendar date")
            result[d] = row
        return result
    b,p = index(base),index(positive)
    allowed = {"project_accepted_open","verified_closed","verified_exceptional_closed"}
    if any(r["status"] not in allowed for r in b.values()):
        raise ValueError("unknown baseline tier")
    for d,r in p.items():
        if r["status"] != "verified_open" or d not in b or b[d]["status"] != "project_accepted_open":
            raise ValueError("positive witness outside baseline or closure conflict")
        if int(r["total_trades"]) <= 0 or int(r["total_traded_quantity"]) <= 0:
            raise ValueError("nonpositive witness")
    return [{"trade_date":d,"baseline_status":r["status"],"positive_open_witness":d in p,
             "status":"VERIFIED_OPEN" if d in p else ("PROJECT_ACCEPTED_OPEN" if r["status"]=="project_accepted_open" else "CLOSED"),
             "evidence_ref":(p.get(d) or r)["evidence_uri"],
             "available_at":(p.get(d) or r).get("verified_at_utc","")} for d,r in sorted(b.items())]

def audit(base_bytes, positive_bytes):
    b,p=pinned(base_bytes,BASE_PIN),pinned(positive_bytes,OPEN_PIN)
    rows=reconcile(b,p)
    if Counter(r["baseline_status"] for r in rows) != {"project_accepted_open":3630,"verified_closed":40,"verified_exceptional_closed":1} or sum(r["positive_open_witness"] for r in rows)!=228:
        raise ValueError("pinned calendar count mismatch")
    return rows
