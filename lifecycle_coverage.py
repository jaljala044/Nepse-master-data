"""Lifecycle-aware coverage audit; never assumes current membership implies past listing."""
from datetime import date, timedelta

def audit_coverage(symbols, lifecycle, accepted_sessions, observations):
    sessions=sorted(date.fromisoformat(x) for x in accepted_sessions)
    if len(sessions)!=len(set(sessions)): raise ValueError("duplicate accepted session")
    observed={(r["symbol"],date.fromisoformat(r["trade_date"])) for r in observations}
    result=[]
    for symbol in symbols:
        life=lifecycle.get(symbol)
        if not life or not life.get("first_trade_date"):
            result.append({"symbol":symbol,"status":"LIFECYCLE_UNVERIFIED","eligible_sessions":None,"observed_sessions":None,"missing_sessions":None})
            continue
        start=date.fromisoformat(life["first_trade_date"])
        end=date.fromisoformat(life["last_trade_date"]) if life.get("last_trade_date") else None
        eligible=[d for d in sessions if d>=start and (end is None or d<=end)]
        found=sum((symbol,d) in observed for d in eligible)
        result.append({"symbol":symbol,"status":"MEASURED" if life.get("evidence_ref") else "LIFECYCLE_UNVERIFIED",
          "eligible_sessions":len(eligible),"observed_sessions":found,"missing_sessions":len(eligible)-found,
          "coverage_pct":round(found*100/len(eligible),2) if eligible else None})
    return result
