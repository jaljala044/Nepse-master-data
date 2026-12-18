"""T13/R28-R33/R38 + R43/R44/R49/R50: strict transaction-integrity validation.

v2 changes (methodology t13-strict-timestamp-2.0.0):
 - timestamps participate in duplicate comparison (same contract_id + same
   financials but DIFFERENT timestamp = conflicting chronology, not benign dup)
 - duplicate key includes ALL available identity fields: symbol, contract id,
   price, quantity, amount, buyer, seller member ids, timestamp
 - ordering key is INTEGER microseconds since midnight (no float drift)
 - historical session/phase bounds enforced (configurable; see SESSION_*)
 - arithmetic deviations <= 0.01 are NOT auto-accepted: they are preserved as
   rounding_review flags requiring an authenticated rounding rule; only exact
   Decimal equality is clean. Deviations > 0.01 remain invalid.
 - per-record normalized tuple:
   (us:int, ts_str, cid, sym, qty, rate, amt, buyer, seller, rounding_diff)
"""
import re, json, hashlib
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
TS_RE=re.compile(r"^(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?$")

_CONFLICT_CACHE={}
def conflict_cids(date):
    """T22-CONFLICT contract ids for a date (normalized repr). These hf rows
    normalize to a contract id whose chukul transaction carries DIFFERENT
    content — quarantined from all eligible aggregates; originals preserved
    in evidence/t22_contract_id_transfer/."""
    if date in _CONFLICT_CACHE:return _CONFLICT_CACHE[date]
    p=ROOT/"evidence/t22_conflict_index.json"
    s=set()
    if p.exists():
        try:s=set(json.loads(p.read_text()).get(date,[]))
        except Exception:s=set()
    _CONFLICT_CACHE[date]=s
    return s

def is_conflict_quarantined(date,cid):
    return bool(cid) and cid in conflict_cids(date)

# NEPSE continuous-session envelope (Asia/Kathmandu). Bounds are configurable;
# observed hf envelope is 10:45:00-14:59:59.978736. Phase boundaries
# (pre-open/closing auction) are NOT certified -> records inside bounds carry
# no phase claim; only outside-bounds records are rejected.
SESSION_START_US=((10*60+0)*60)*1_000_000   # 10:00:00 NPT
SESSION_END_US  =((15*60+15)*60)*1_000_000  # 15:15:00 NPT
ROUNDING_TOL=Decimal("0.01")

def parse_ts(t):
    """Return (us:int microseconds since midnight, canonical_str) or None.
    Rejects 25:70:99. Microsecond precision preserved as integer."""
    if not isinstance(t,str): return None
    m=TS_RE.match(t.strip())
    if not m: return None
    h,mi,s=int(m.group(1)),int(m.group(2)),int(m.group(3))
    if h>23 or mi>59 or s>59: return None
    frac=m.group(4) or ""
    us_frac=int(frac.ljust(6,"0")[:6]) if frac else 0
    us=((h*60+mi)*60+s)*1_000_000+us_frac
    return us, f"{h:02d}:{mi:02d}:{s:02d}"+(f".{frac}" if frac else "")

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

def _field(rec,name):
    v=rec.get(name)
    return "" if v is None else str(v).strip()

def validate_tx(rec, ts_field="time", cid_field="contract_no", sym_field="stock_symbol",
                qty_field="quantity", rate_field="rate", amt_field="amount",
                buyer_field="buyer", seller_field="seller"):
    """Return (ok, reason, rounding_review_flag, normalized).
    normalized=(us,ts_str,cid,sym,qty,rate,amt,buyer,seller,rounding_diff).
    ok=True with rounding_diff>0 means arithmetic deviation <=0.01 awaiting an
    authenticated rounding rule (preserved separately, not silently accepted)."""
    pts=parse_ts(rec.get(ts_field,""))
    if pts is None: return False,"invalid_timestamp",False,None
    us,ts_str=pts
    if us<SESSION_START_US or us>SESSION_END_US:
        return False,"outside_session_phase",False,None
    cid=_field(rec,cid_field)
    # CSV-quoting artifact repair: some hf files carry contract ids wrapped in
    # a stray apostrophe (e.g. '2025120101000001). Stripping the quote recovers
    # the true id — corroborated byte-for-byte against chukul `transaction`
    # ids on overlapping rows. Never invents ids; only removes quoting.
    cid=cid.strip("'\"").strip()
    if not cid.isdigit(): return False,"missing_or_invalid_contract_id",False,None
    sym=rec.get(sym_field)
    if not sym: return False,"missing_symbol",False,None
    qty=valid_qty(rec.get(qty_field))
    if qty is None: return False,"invalid_quantity",False,None
    rate=dpos(rec.get(rate_field))
    if rate is None: return False,"invalid_rate",False,None
    amt=dpos(rec.get(amt_field))
    if amt is None: return False,"invalid_amount",False,None
    diff=abs(amt-rate*qty)
    if diff>ROUNDING_TOL: return False,f"amount_mismatch:{diff}",False,None
    rounding = diff>0
    return True,"ok",rounding,(us,ts_str,cid,str(sym),qty,rate,amt,
                               _field(rec,buyer_field),_field(rec,seller_field),diff)

def dup_key(t):
    """Full identity key for duplicate comparison: every available field incl
    timestamp (integer us) and broker member ids."""
    return (t[0],t[2],t[3],t[4],t[5],t[6],t[7],t[8],t[9])

def dedup_group(txs):
    """txs: list of normalized tuples. Returns (unique_txs, benign_dups,
    quarantine_groups, rounding_review_count).
    benign dup = identical dup_key (incl. timestamp). ANY field difference —
    including timestamp — under the same contract_id is a CONFLICT and the
    whole contract group is quarantined."""
    by_cid={}
    for t in txs:
        by_cid.setdefault(t[2],[]).append(t)
    unique=[];benign=0;quar=[];rounding=0
    for cid,lst in by_cid.items():
        keys={dup_key(t) for t in lst}
        rounding+=sum(1 for t in lst if t[9]>0)
        if len(keys)==1:
            unique.append(lst[0]); benign+=len(lst)-1
        else:
            quar.append({"contract_id":cid,"rows":len(lst),
                "variants":[{"us":k[0],"sym":k[2],"qty":str(k[3]),"rate":str(k[4]),
                             "amt":str(k[5]),"buyer":k[6],"seller":k[7],"rounding":str(k[8])}
                            for k in keys]})
    return unique,benign,quar,rounding

def sha256_file(p):
    try: return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except Exception: return None
