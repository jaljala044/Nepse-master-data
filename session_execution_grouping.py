"""Session-aware execution grouping. Never infer session from row order alone."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

def group_executions(rows):
    groups=defaultdict(list); seen=set()
    for r in rows:
        key=(r["symbol"],r["trade_date"],r["contract_id"])
        if key in seen: raise ValueError("duplicate contract")
        seen.add(key)
        if r.get("event_type")!="EXECUTION": raise ValueError("orders are not executions")
        if r.get("session") not in ("PREOPEN","REGULAR","SPECIAL"): raise ValueError("session tag required")
        t=datetime.fromisoformat(r["timestamp"])
        if t.utcoffset() is None: raise ValueError("timezone required")
        p,q,a=map(Decimal,(r["price"],r["quantity"],r["amount"]))
        if not all(x.is_finite() for x in (p,q,a)) or p<=0 or q<=0 or q!=q.to_integral_value() or p*q!=a:
            raise ValueError("invalid contract arithmetic")
        groups[(r["symbol"],r["trade_date"],r["session"])].append((t,p,q,a))
    out={}
    for key,items in groups.items():
        items.sort(key=lambda x:x[0])
        if len({x[0] for x in items})!=len(items): raise ValueError("ambiguous execution timestamps")
        prices=[x[1] for x in items]
        out[key]={"open":str(prices[0]),"high":str(max(prices)),"low":str(min(prices)),"last_execution":str(prices[-1]),"volume":str(sum(x[2] for x in items)),"turnover":str(sum(x[3] for x in items)),"contracts":len(items)}
    return out
