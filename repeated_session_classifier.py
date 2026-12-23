"""Classify repeated OHLCV observations against a supplied accepted session calendar."""
from datetime import date
from collections import defaultdict

def classify_repeated(rows, accepted_sessions):
    sessions={date.fromisoformat(x) for x in accepted_sessions}
    if len(sessions)!=len(accepted_sessions): raise ValueError("duplicate calendar date")
    by=defaultdict(list)
    for r in rows:
        d=date.fromisoformat(r["trade_date"])
        if d not in sessions: raise ValueError("record date is not an accepted session")
        by[r["symbol"]].append((d,tuple(r[k] for k in ("open","high","low","close","volume"))))
    result=[]
    for symbol,items in by.items():
        items.sort()
        if len({x[0] for x in items})!=len(items): raise ValueError("duplicate symbol/session key")
        for prev,cur in zip(items,items[1:]):
            if prev[1]==cur[1]:
                result.append({"symbol":symbol,"from_date":prev[0].isoformat(),"to_date":cur[0].isoformat(),
                  "accepted_sessions_between":sum(prev[0]<d<=cur[0] for d in sessions),
                  "classification":"REPEATED_ON_ADJACENT_ACCEPTED_SESSIONS" if sum(prev[0]<d<=cur[0] for d in sessions)==1 else "REPEATED_ACROSS_MULTIPLE_ACCEPTED_SESSIONS",
                  "status":"CANDIDATE_REQUIRES_TRADE_EVIDENCE","forward_fill":False})
    return result
