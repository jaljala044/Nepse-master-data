"""Field-level historical value certification; never authorizes admission.

Inputs must be authenticated by the caller. Provider names alone do not
establish independence. Owner assertions are a separate evidence class.
"""
from decimal import Decimal, InvalidOperation
from datetime import date
from collections import defaultdict

FIELDS = ("open", "high", "low", "close", "volume", "turnover")

def identity(row):
    k = tuple(row.get(f) for f in ("symbol", "security_id", "trade_date"))
    if any(not isinstance(v, str) or not v or v != v.strip() for v in k):
        raise ValueError("incomplete historical identity")
    if date.fromisoformat(k[2]).isoformat() != k[2]:
        raise ValueError("invalid trading date")
    return k

def amount(value, field):
    if value is None or isinstance(value, bool):
        raise ValueError("missing or invalid numeric value")
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("invalid numeric value") from None
    if not n.is_finite() or n < 0 or (field in FIELDS[:4] and n <= 0):
        raise ValueError("invalid numeric domain")
    if field == "volume" and n != n.to_integral_value():
        raise ValueError("fractional volume")
    return n

def certify_values(record, observations, owner=None, *, verified_lineages=None):
    """Compare exact identity and raw-basis values, independently by field.

    verified_lineages maps authenticated provider IDs to verified upstream
    lineage IDs. It must be supplied by the trusted provenance process,
    not copied from observation claims. Owner is an authenticated explicit
    field-level decision supplied by the caller, not an automatic signoff.
    """
    k = identity(record)
    if record.get("price_basis") != "RAW_UNADJUSTED":
        raise ValueError("raw price basis required")
    lineages = verified_lineages or {}
    values = {}
    for f in FIELDS:
        if record.get(f) not in (None, ""):
            values[f] = amount(record[f], f)
    if all(f in values for f in FIELDS[:4]):
        if values["high"] < max(values["open"], values["close"], values["low"]) or values["low"] > min(values["open"], values["close"]):
            raise ValueError("invalid OHLC geometry")
    if owner is not None:
        if identity(owner) != k or owner.get("price_basis") != record["price_basis"]:
            raise ValueError("owner identity or basis mismatch")
        if owner.get("decision") != "OWNER_VERIFIED" or not owner.get("evidence_id"):
            raise ValueError("explicit owner decision required")
    seen = set()
    observed = defaultdict(list)
    for row in observations:
        if identity(row) != k or row.get("price_basis") != record["price_basis"]:
            raise ValueError("observation identity or basis mismatch")
        provider = row.get("provider_id")
        if not isinstance(provider, str) or not provider.strip() or provider in seen:
            raise ValueError("missing or duplicate provider")
        seen.add(provider)
        for f in FIELDS:
            if row.get(f) not in (None, ""):
                observed[f].append((provider, amount(row[f], f)))
    result = {}
    for f in FIELDS:
        target = values.get(f)
        matches = [p for p, v in observed[f] if v == target]
        conflicts = [p for p, v in observed[f] if target is not None and v != target]
        independent = {lineages[p] for p in matches if lineages.get(p)}
        owner_matches = bool(owner is not None and owner.get(f) not in (None, "") and amount(owner[f], f) == target)
        owner_conflict = bool(owner is not None and owner.get(f) not in (None, "") and not owner_matches)
        if target is None:
            status = "UNVERIFIED"
        elif conflicts or owner_conflict:
            status = "CONFLICT_HOLD"
        elif len(independent) >= 2:
            status = "CROSS_VERIFIED"
        elif owner_matches:
            status = "OWNER_VERIFIED"
        elif len(matches) >= 2:
            status = "MATCHED_LINEAGE_UNVERIFIED"
        else:
            status = "UNVERIFIED"
        result[f] = {"status": status, "matching_providers": sorted(matches),
                     "conflicting_providers": sorted(conflicts),
                     "independent_lineages": len(independent),
                     "owner_verified": owner_matches, "owner_conflict": owner_conflict}
    ohlc = [result[f]["status"] for f in FIELDS[:4]]
    combined = ("OHLC_CROSS_VERIFIED" if all(s == "CROSS_VERIFIED" for s in ohlc)
                else "CONFLICT_HOLD" if "CONFLICT_HOLD" in ohlc
                else "OHLC_VALUE_VERIFIED" if all(s in {"CROSS_VERIFIED", "OWNER_VERIFIED"} for s in ohlc)
                else "UNVERIFIED")
    return {"symbol": k[0], "security_id": k[1], "trade_date": k[2],
            "fields": result, "ohlc_status": combined,
            "admission_authorized": False, "production": "HOLD"}
