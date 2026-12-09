"""Evidence-gated price-range interpretation; never grants admission."""
from datetime import date
from decimal import Decimal
import hashlib

def classify(day, face_value, empirical_match, evidence=None, primary_bytes=None):
    """A secondary report about price limits is not a daily-extrema rule."""
    base="EMPIRICAL_MATCH_ONLY" if empirical_match else "UNRESOLVED_RANGE"
    if not evidence or not primary_bytes:
        return base
    if evidence.get("primary_sha256")!=hashlib.sha256(primary_bytes).hexdigest():
        return base
    if evidence.get("independent_acceptance")!="VERIFIED" or evidence.get("methodology")!="DAILY_EXTREMA_EXCLUDES_ODD_LOT":
        return base
    try:
        day=date.fromisoformat(day)
        start=date.fromisoformat(evidence["effective_from"])
        end=date.fromisoformat(evidence["effective_to"])
        lot={Decimal("10"):100,Decimal("100"):10,Decimal("1000"):1}[Decimal(face_value)]
    except (KeyError,ValueError,TypeError,ArithmeticError):
        return base
    if not start<=day<=end or evidence.get("board_lot")!=lot or evidence.get("instrument_face_value_verified") is not True:
        return base
    # Even a structurally complete receipt is not authenticated by this function.
    return "PRIMARY_RULE_RECEIPT_REVIEW_REQUIRED" if empirical_match else base

def missing_contracts(socrate,samir):
    return [dict(contract_id=k,symbol=v[0],buyer=v[1],seller=v[2],quantity=str(v[3]),rate=str(v[4]),amount=str(v[5]),action="HOLD",eligible="false") for k,v in sorted(socrate.items()) if k not in samir]
