"""Classify impossible range ordering without silently swapping OHLC fields."""
def classify_range(high, low, open_price, close):
    from decimal import Decimal
    h,l,o,c=map(Decimal,(high,low,open_price,close))
    if h<=0 or l<=0 or o<=0 or c<=0:
        return "NONPOSITIVE_PRICE_FIELD"
    if h<l:
        return "HIGH_BELOW_LOW_FIELD_CONFLICT"
    if not l<=o<=h or not l<=c<=h:
        return "OPEN_OR_CLOSE_OUTSIDE_RANGE"
    return "GEOMETRY_VALID"

def build_hold_row(symbol, trade_date, source_sha, source_line, values):
    return {"symbol":symbol,"trade_date":trade_date,"source_sha256":source_sha,
            "source_line":source_line,"open":values["open"],"high":values["high"],
            "low":values["low"],"close":values["close"],
            "range_class":classify_range(values["high"],values["low"],values["open"],values["close"]),
            "correction":None,"status":"HOLD","evidence_ref":None}
