"""Reconstruct research candles from explicitly classified executed contracts."""
from datetime import datetime
from decimal import Decimal
from collections import Counter

def reconstruct(rows, symbol, trade_date, complete=False, ordering_verified=False):
    if not complete:
        raise ValueError("complete capture required")
    if not ordering_verified:
        raise ValueError("verified chronological ordering required")
    seen = set()
    trades = []
    for r in rows:
        if r["symbol"] != symbol or r["trade_date"] != trade_date:
            raise ValueError("mixed symbol or date")
        if not r["contract_id"] or r["contract_id"] in seen:
            raise ValueError("missing or duplicate contract")
        seen.add(r["contract_id"])
        t = datetime.fromisoformat(r["timestamp"])
        if t.utcoffset() is None:
            raise ValueError("timezone missing")
        if r["session"] not in ("PREOPEN","REGULAR","SPECIAL"):
            raise ValueError("unknown session")
        if r["event_type"] != "EXECUTION":
            raise ValueError("not an executed contract")
        p,q,a = (Decimal(r[k]) for k in ("price","quantity","amount"))
        if not all(v.is_finite() for v in (p,q,a)) or p<=0 or q<=0 or q!=q.to_integral_value() or p*q!=a:
            raise ValueError("invalid execution arithmetic")
        trades.append((t,r["session"],p,q,a))
    def candle(items):
        if not items:
            return None
        items=sorted(items)
        for boundary in (items[0][0],items[-1][0]):
            if len({x[2] for x in items if x[0]==boundary})>1:
                raise ValueError("ambiguous boundary ordering")
        prices=[x[2] for x in items]
        return dict(open=str(prices[0]),high=str(max(prices)),low=str(min(prices)),last_execution=str(prices[-1]),volume=str(sum(x[3] for x in items)),turnover=str(sum(x[4] for x in items)),trades=len(items))
    return {"preopen":candle([x for x in trades if x[1]=="PREOPEN"]),"regular":candle([x for x in trades if x[1]=="REGULAR"]),"preopen_and_regular":candle([x for x in trades if x[1]!="SPECIAL"]),"special":candle([x for x in trades if x[1]=="SPECIAL"]),"official_close":None,"status":"HOLD_INDEPENDENT_REVIEW","promotion_allowed":False}
