"""Session-aware OHLC acceptance with explicit ATO no-match fallback semantics."""
from decimal import Decimal, InvalidOperation

def validate_session_candle(open_price, high, low, close, ato_status):
    try:
        o,h,l,c=map(Decimal,(open_price,high,low,close))
    except (InvalidOperation, TypeError):
        raise ValueError("invalid numeric OHLC")
    if not all(x.is_finite() for x in (o,h,l,c)):
        raise ValueError("non-finite OHLC")
    if min(o,h,l,c)<=0:
        return {"classification":"NONPOSITIVE_PRICE_FIELD","accepted":False,"status":"HOLD"}
    if h<l or not l<=c<=h:
        return {"classification":"RANGE_OR_CLOSE_CONFLICT","accepted":False,"status":"HOLD"}
    if ato_status=="NO_MATCH":
        return {"classification":"ATO_NO_MATCH_PREVIOUS_CLOSE_FALLBACK","accepted":True,"status":"REQUIRES_SOURCE_AND_RULE_VERIFICATION","open_is_executed_trade":False}
    if ato_status=="EXECUTED":
        if l<=o<=h:
            return {"classification":"ATO_EXECUTED_OPEN_WITHIN_RANGE","accepted":True,"status":"REQUIRES_SOURCE_AND_RULE_VERIFICATION","open_is_executed_trade":True}
        return {"classification":"ATO_EXECUTED_OPEN_OUTSIDE_RANGE","accepted":False,"status":"HOLD"}
    if ato_status!="UNKNOWN":
        raise ValueError("unknown ATO status")
    if l<=o<=h:
        return {"classification":"GEOMETRY_VALID_ATO_UNKNOWN","accepted":False,"status":"HOLD"}
    return {"classification":"OPEN_OUTSIDE_RANGE_ATO_UNKNOWN","accepted":False,"status":"HOLD"}
