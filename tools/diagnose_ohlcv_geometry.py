"""Diagnose historical OHLC errors without repairing source records."""
import csv
import json
import sys
from decimal import Decimal
from datetime import date
from pathlib import Path
from hashlib import sha256

def hypotheses(o,h,l,c,previous):
    result = []
    if o <= 0:
        result.append("NONPOSITIVE_OPEN")
    if previous is not None and o == previous:
        result.append("PREVIOUS_CLOSE_SUBSTITUTION_CANDIDATE")
    if o > 0 and l <= c <= h and not l <= o <= h:
        result.append("MIXED_SESSION_SCOPE_CANDIDATE")
    if not l <= c <= h:
        result.append("RANGE_OR_CLOSE_CONFLICT")
    return result

def diagnose(path):
    data = path.read_bytes()
    import io
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("invalid header")
    rows = []
    for line, row in enumerate(reader, 2):
        d = date.fromisoformat(row["Date"])
        vals = [Decimal(row[k]) for k in ("Open","High","Low","Close")]
        if not all(x.is_finite() for x in vals):
            raise ValueError("nonfinite OHLC")
        rows.append((d,line,*vals))
    rows.sort()
    if len({r[0] for r in rows}) != len(rows):
        raise ValueError("duplicate dates; previous-close ordering ambiguous")
    findings = []
    for i,(d,line,o,h,l,c) in enumerate(rows):
        if h < max(o,l,c) or l > min(o,h,c) or min(o,h,l,c)<=0:
            previous = rows[i-1][-1] if i else None
            findings.append({"date":str(d),"source_line":line,"open":str(o),"high":str(h),"low":str(l),"close":str(c),"previous_close":str(previous) if previous is not None else None,"open_equals_previous_close":previous is not None and o==previous,"close_within_range":l<=c<=h,"zero_open":o==0,"hypotheses":hypotheses(o,h,l,c,previous),"session_scope":"UNKNOWN","status":"HOLD","replacement":None})
    return {"source":str(path),"sha256":sha256(data).hexdigest(),"rows":len(rows),"invalid":len(findings),"previous_close_matches":sum(r["open_equals_previous_close"] for r in findings),"findings":findings}

if __name__=="__main__":
    print(json.dumps([diagnose(Path(p)) for p in sys.argv[1:]],indent=2))
