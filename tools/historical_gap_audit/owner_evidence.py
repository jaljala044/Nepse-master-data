"""Reconcile pinned owner assertions without inferring independent verification."""
from collections import defaultdict, Counter
from datetime import date
from decimal import Decimal, InvalidOperation

def reconcile_owner(ledger, decisions):
    index = defaultdict(list)
    for row in ledger:
        index[(row["symbol"], row["trade_date"])].append(row)
    seen = set()
    matches = {}
    report = []
    total = Decimal(0)
    for row in decisions:
        symbol, day = row.get("symbol"), row.get("trade_date")
        if not symbol or not day or date.fromisoformat(day).isoformat() != day:
            raise ValueError("invalid owner identity")
        k = symbol, day
        if k in seen:
            raise ValueError("duplicate owner decision")
        seen.add(k)
        if (row.get("recovery_status") != "CLOSED_OWNER_SUPPLIED"
                or row.get("certification_status") != "INDEPENDENT_VERIFICATION_PENDING"
                or row.get("admission_status") != "NOT_ADMITTED"
                or row.get("scanner_hold") != "YES"
                or not row.get("evidence_id") or not row.get("source_id")):
            raise ValueError("unexpected owner evidence status")
        try:
            value = Decimal(row["owner_turnover_npr"])
            o, h, l, c, v = (Decimal(row["reported_" + f]) for f in ("open","high","low","close","volume"))
        except (KeyError, InvalidOperation, TypeError):
            raise ValueError("invalid owner numeric evidence") from None
        if (not all(x.is_finite() for x in (value,o,h,l,c,v))
                or min(o,h,l,c) <= 0 or h < max(o,l,c) or l > min(o,c)
                or value < 0 or v < 0 or v != v.to_integral_value()):
            raise ValueError("invalid owner evidence domain")
        total += value
        if row.get("owner_trade_status") == "OWNER_CONFIRMED_NO_TRADE":
            if value != 0 or row.get("owner_ohlc_override") != "NULL_NO_TRADE" or row.get("owner_volume_override") != "0":
                raise ValueError("invalid owner no-trade override")
            status = "OWNER_NO_TRADE_ASSERTION_HOLD"
        elif row.get("owner_trade_status") != "OWNER_SUPPLIED" or row.get("owner_ohlc_override") or row.get("owner_volume_override"):
            raise ValueError("unsupported owner decision")
        elif value <= 0 or v <= 0 or not l*v <= value <= h*v or row.get("turnover_check") != "BASIC_BOUNDS_PASS":
            status = "OWNER_CONFLICT_HOLD"
        elif row.get("duplicate_status") != "NO_ADJACENT_REPEAT_FOUND":
            status = "OWNER_REPEAT_REVIEW_HOLD"
        else:
            status = "OWNER_SUPPLIED_PENDING_VERIFICATION"
        candidates = index.get(k, [])
        entry = dict(row)
        entry.update(owner_value_status=status,
                     identity_match="UNIQUE_SYMBOL_DATE_REVIEW_ONLY" if len(candidates)==1 else "AMBIGUOUS" if candidates else "UNMATCHED",
                     matched_security_id=candidates[0]["security_id"] if len(candidates)==1 else "",
                     admission_authorized=False)
        report.append(entry)
        if len(candidates)==1:
            matches[(symbol,candidates[0]["security_id"],day)] = entry
    return matches, {"owner_rows":len(report), "owner_turnover_total_npr":str(total),
                     "owner_identity_counts":dict(Counter(r["identity_match"] for r in report)),
                     "owner_status_counts":dict(Counter(r["owner_value_status"] for r in report)),
                     "owner_reconciliation_records":report}
