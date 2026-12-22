"""NEPSE opening auction fallback semantics; requires dated corroboration."""
from decimal import Decimal

def classify_open(open_price, previous_close, high, low, close, ato_execution_status):
    o,pc,h,l,c=map(Decimal,(open_price,previous_close,high,low,close))
    if ato_execution_status not in ("EXECUTED","NO_MATCH","UNKNOWN"):
        raise ValueError("invalid ATO execution status")
    if ato_execution_status=="NO_MATCH" and o==pc and l<=c<=h:
        return {"classification":"VALID_NO_ATO_MATCH_FALLBACK_CANDIDATE","ohlc_geometry_exception":True,"release_allowed":False}
    if ato_execution_status=="EXECUTED" and l<=o<=h and l<=c<=h:
        return {"classification":"VALID_ATO_OPEN_CANDIDATE","ohlc_geometry_exception":False,"release_allowed":False}
    if o==pc and ato_execution_status=="UNKNOWN":
        return {"classification":"PREVIOUS_CLOSE_OR_NO_ATO_UNRESOLVED","ohlc_geometry_exception":True,"release_allowed":False}
    if o<=0 or h<l or not l<=c<=h:
        return {"classification":"NONOPEN_OR_RANGE_CONFLICT","ohlc_geometry_exception":True,"release_allowed":False}
    return {"classification":"REVIEW_REQUIRED","ohlc_geometry_exception":not l<=o<=h,"release_allowed":False}
