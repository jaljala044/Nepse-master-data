"""Read-only evidence joins; a positive match is not a release decision."""
from datetime import date
from master_admission import read_csv, source_bytes, timestamp

KINDS = ("lifecycle", "sessions", "exceptions", "repeats")

def load(root, manifest):
    if set(manifest) != set(KINDS):
        raise ValueError("all four evidence inventories required")
    return {k: read_csv(source_bytes(root, manifest[k])) for k in KINDS}

def eligible_at(row, as_of):
    try:
        return timestamp(row["available_at"]) <= as_of and bool(row["evidence_ref"].strip())
    except (KeyError, ValueError, TypeError, AttributeError):
        return False

def day(value):
    d = date.fromisoformat(value)
    if d.isoformat() != value:
        raise ValueError("noncanonical date")
    return d

def check(row, evidence, as_of):
    if evidence is None:
        return ["historical_lifecycle_and_session_review_required", "quarantine_inventory_missing"]
    reasons = []
    try:
        d = day(row["trade_date"])
        intervals = []
        for x in evidence["lifecycle"]:
            if x["security_id"] != row["security_id"]:
                continue
            start = day(x["effective_from"])
            end = day(x["effective_to"]) if x["effective_to"] else date.max
            if end < start:
                raise ValueError("reversed lifecycle interval")
            if start <= d <= end:
                intervals.append(x)
        if len(intervals) != 1 or not eligible_at(intervals[0], as_of) or any(intervals[0].get(k) != v for k,v in {"symbol":row["symbol"],"instrument_type":"Equity","status":"TRADING","review_status":"VERIFIED"}.items()):
            reasons.append("lifecycle_missing_conflicting_or_ineligible")
        sessions = [x for x in evidence["sessions"] if day(x["trade_date"]) == d]
        if len(sessions) != 1 or not eligible_at(sessions[0], as_of) or sessions[0].get("status") != "VERIFIED_OPEN":
            reasons.append("session_not_verified_open")
        for kind in ("exceptions","repeats"):
            for x in evidence[kind]:
                # Symbol/date fallback is intentionally conservative; no ticker-based identity inference.
                if day(x["trade_date"]) == d and (x["symbol"] == row["symbol"] or (x.get("security_id") and x["security_id"] == row["security_id"])):
                    reasons.append(kind + "_quarantine_match")
        # An absent match does not demonstrate completeness of the inventory.
        reasons.append("quarantine_scope_independent_acceptance_required")
    except (KeyError, ValueError, TypeError, AttributeError):
        reasons.append("malformed_historical_evidence")
    return sorted(set(reasons))
