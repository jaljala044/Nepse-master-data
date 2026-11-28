"""Research classification only: no caller assertion can authorize promotion."""
from decimal import Decimal, InvalidOperation

def validate_session_candle(open_price, high, low, close, ato_status, previous_close=None):
    if ato_status not in ("NO_MATCH","EXECUTED","UNKNOWN"):
        raise ValueError("unknown ATO status")
    try:
        o,h,l,c=map(Decimal,(open_price,high,low,close))
        pc=Decimal(previous_close) if previous_close is not None else None
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("invalid numeric OHLC")
    if not all(x.is_finite() for x in (o,h,l,c)) or (pc is not None and not pc.is_finite()):
        raise ValueError("non-finite OHLC")
    def result(label, compatible=False, executed=None):
        return {"classification":label,"rule_compatible":compatible,"accepted":False,
                "release_allowed":False,"status":"REQUIRES_SOURCE_AND_RULE_VERIFICATION" if compatible else "HOLD",
                "open_is_executed_trade":executed}
    if min(o,h,l,c)<=0:
        return result("NONPOSITIVE_PRICE_FIELD")
    if h<l or not l<=c<=h:
        return result("RANGE_OR_CLOSE_CONFLICT")
    if ato_status=="NO_MATCH":
        if pc is None or pc<=0 or o!=pc:
            return result("ATO_FALLBACK_PREVIOUS_CLOSE_UNVERIFIED_OR_MISMATCH")
        return result("ATO_NO_MATCH_PREVIOUS_CLOSE_FALLBACK_CANDIDATE",True,False)
    if ato_status=="EXECUTED":
        if l<=o<=h:
            return result("ATO_EXECUTED_OPEN_WITHIN_RANGE_CANDIDATE",True,True)
        return result("ATO_EXECUTED_OPEN_OUTSIDE_RANGE")
    return result("GEOMETRY_VALID_ATO_UNKNOWN" if l<=o<=h else "OPEN_OUTSIDE_RANGE_ATO_UNKNOWN")
