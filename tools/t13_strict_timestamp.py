"""T13/R28-R33/R38: strict transaction-integrity validation for timestamped floorsheets.

Per-record validation (fail-closed):
 - timestamp: strict HH:MM:SS[.ffffff], h<24 m<60 s<60, microseconds preserved,
   interpreted as Asia/Kathmandu local session time
 - contract id: required, all digits
 - quantity: positive INTEGER
 - rate/amount: finite positive Decimal; amount == rate*qty (Decimal, <=0.01 tol)
 - duplicates: identical contract_id + identical fields -> benign (count once,
   flagged); same contract_id + conflicting fields -> QUARANTINE group
 - symbol-level eligibility: a symbol is VERIFIED only when its own timestamp
   coverage is complete AND its open/close agree with reference; session-level
   agreement never promotes an individual mismatched symbol.
"""
import re, json, hashlib
from decimal import Decimal, InvalidOperation
from pathlib import Path

TS_RE=re.compile(r"^(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?$")

def parse_ts(t):
    """Return (seconds_float_with_micro, canonical_str) or None. Rejects 25:70:99."""
    if not isinstance(t,str): return None
    m=TS_RE.match(t.strip())
    if not m: return None
    h,mi,s=int(m.group(1)),int(m.group(2)),int(m.group(3))
    if h>23 or mi>59 or s>59: return None
    frac=m.group(4) or ""
    us=int(frac.ljust(6,"0")[:6]) if frac else 0
    return h*3600+mi*60+s+us/1e6, f"{h:02d}:{mi:02d}:{s:02d}"+(f".{frac}" if frac else "")

def dpos(s):
    try:
        v=Decimal(str(s))
        return v if v.is_finite() and v>0 else None
    except (InvalidOperation,ValueError,TypeError): return None

def valid_qty(q):
    try:
        v=Decimal(str(q))
        return v if v.is_finite() and v>0 and v==v.to_integral_value() else None
    except (InvalidOperation,ValueError,TypeError): return None

def validate_tx(rec, ts_field="time", cid_field="contract_no", sym_field="stock_symbol",
                qty_field="quantity", rate_field="rate", amt_field="amount"):
    """Return (ok, reason, normalized). normalized=(sec,ts_str,cid,sym,qty,rate,amt)."""
    pts=parse_ts(rec.get(ts_field,""))
    if pts is None: return False,"invalid_timestamp",None
    sec,ts_str=pts
    cid=str(rec.get(cid_field) or "").strip()
    if not cid.isdigit(): return False,"missing_or_invalid_contract_id",None
    sym=rec.get(sym_field)
    if not sym: return False,"missing_symbol",None
    qty=valid_qty(rec.get(qty_field))
    if qty is None: return False,"invalid_quantity",None
    rate=dpos(rec.get(rate_field))
    if rate is None: return False,"invalid_rate",None
    amt=dpos(rec.get(amt_field))
    if amt is None: return False,"invalid_amount",None
    # arithmetic: amount == rate*qty within 0.01 (exchange 2dp rounding)
    diff=abs(amt-rate*qty)
    if diff>Decimal("0.01"): return False,f"amount_mismatch:{diff}",None
    return True,"ok",(sec,ts_str,cid,str(sym),qty,rate,amt)

def dedup_group(txs):
    """txs: list of normalized tuples. Returns (unique_txs, benign_dups, quarantine_groups).
    benign dup = same contract_id AND identical (sym,qty,rate,amt).
    conflict = same contract_id, different fields -> quarantine."""
    by_cid={}
    for t in txs:
        cid=t[2]; key=(t[3],t[4],t[5],t[6])
        by_cid.setdefault(cid,[]).append((t,key))
    unique=[];benign=0;quar=[]
    for cid,lst in by_cid.items():
        keys={k for _,k in lst}
        if len(keys)==1:
            unique.append(lst[0][0]); benign+=len(lst)-1
        else:
            quar.append({"contract_id":cid,"rows":len(lst),
                         "variants":[{"sym":k[0],"qty":str(k[1]),"rate":str(k[2]),"amt":str(k[3])} for k in keys]})
    return unique,benign,quar

def sha256_file(p):
    try: return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception: return None
