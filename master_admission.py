"""Read-only research admission gate. No publication or source mutation."""
import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

PIN = "56bdb41c7307870ad755ceb24fc32b5340fee137"
HEX = re.compile(r"[0-9a-f]{64}")
FIELDS = ("open", "high", "low", "close", "volume")

# Record-level admission tiers. Tiers describe evidence confidence only;
# "admitted" remains gated on the independent release check and stays 0
# until that gate is implemented and signed off.
TIER_A = "A_VERIFIED_PENDING_RELEASE"
TIER_B = "B_CROSS_SOURCE_VALIDATED_RESEARCH"
TIER_C = "C_PARTIALLY_VERIFIED_DEVELOPMENT"
TIER_D = "D_QUARANTINED"
QUARANTINE_REASONS = {
    "invalid_ohlcv", "duplicate_or_conflicting_business_key",
    "source_record_mismatch", "point_in_time_violation",
    "missing_or_invalid_evidence", "malformed_historical_evidence",
    "outside_current_equity_snapshot",
    "exceptions_quarantine_match", "repeats_quarantine_match",
}
SCOPE_REASONS = {
    "quarantine_scope_independent_acceptance_required",
    "independent_release_gate_not_implemented",
}

def assign_tier(reasons, cross_validated=False):
    rs = set(reasons)
    if rs & QUARANTINE_REASONS:
        return TIER_D
    if rs <= SCOPE_REASONS:
        return TIER_A
    if cross_validated:
        return TIER_B
    return TIER_C

def cross_source_keys(path):
    """Keys where an independent secondary archive reproduces the ledger OHLC.

    Reads an exception-evidence consensus matrix (or an official<->archive
    agreement keys file) and returns {(symbol, date): (open, high, low,
    close)} as Decimals for keys with a full-OHLC match from an
    independent source. LTP-only corroboration does not qualify.
    """
    keys = {}
    for r in read_csv(Path(path).read_bytes()):
        if (r.get("chukul_all_ohlc_match") == "true"
                or r.get("sharesansar_all_ohlc_match") == "true"
                or r.get("archive_all_ohlc_match") == "true"):
            try:
                keys[(r["symbol"], r["date"])] = tuple(Decimal(r[f]) for f in ("ledger_open","ledger_high","ledger_low","ledger_close"))
            except (KeyError, InvalidOperation):
                continue
    return keys

def digest(data):
    return hashlib.sha256(data).hexdigest()

def read_csv(data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("missing or duplicate headers")
    rows = list(reader)
    if any(None in r or None in r.values() for r in rows):
        raise ValueError("malformed CSV")
    return rows

def registry(data):
    git_blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if git_blob != PIN:
        raise ValueError("equity snapshot blob mismatch")
    rows = read_csv(data)
    ids = {r["security_id"]: r for r in rows}
    if len(rows) != 281 or len(ids) != 281 or len({r["symbol"] for r in rows}) != 281:
        raise ValueError("equity universe count or uniqueness mismatch")
    if any(not r["security_id"] or not r["symbol"] or r["instrument_type"] != "Equity" or r["status"] != "Active" for r in rows):
        raise ValueError("invalid equity snapshot")
    return ids

def timestamp(value):
    t = datetime.fromisoformat(value)
    if t.utcoffset() is None:
        raise ValueError("timezone required")
    return t

def source_bytes(root, entry):
    path = (root / entry["local_path"]).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("invalid source path")
    data = path.read_bytes()
    if not HEX.fullmatch(entry["sha256"]) or digest(data) != entry["sha256"]:
        raise ValueError("source digest mismatch")
    if not re.fullmatch(r"[0-9a-f]{40}", entry["commit"]) or not entry["repository"] or not entry["source_path"]:
        raise ValueError("missing pinned provenance")
    return data

def evaluate(rows, ids, sources, root, as_of, evidence=None, cross_source=None):
    from historical_evidence import check, prepare
    counts = Counter((r.get("security_id"), r.get("trade_date"), r.get("price_basis")) for r in rows)
    cached = {}
    evidence_index = prepare(evidence) if evidence is not None else None
    result = []
    tiers = Counter()
    for r in rows:
        reasons = []
        ohlc = None
        key = (r.get("security_id"), r.get("trade_date"), r.get("price_basis"))
        if counts[key] > 1:
            reasons.append("duplicate_or_conflicting_business_key")
        try:
            day = date.fromisoformat(r["trade_date"])
            if day.isoformat() != r["trade_date"]:
                raise ValueError("noncanonical date")
            if r["price_basis"] not in ("raw", "adjusted"):
                raise ValueError("unknown price basis")
            v = [Decimal(r[f]) for f in FIELDS]
            ohlc = tuple(v[:4])
            o,h,l,c,q = v
            if not all(x.is_finite() for x in v) or min(o,h,l,c) <= 0 or q <= 0 or q != q.to_integral_value() or not l <= min(o,c) <= max(o,c) <= h:
                reasons.append("invalid_ohlcv")
            identity = ids.get(r["security_id"])
            if not identity or identity["symbol"] != r["symbol"]:
                reasons.append("outside_current_equity_snapshot")
            # Current membership is not historical lifecycle evidence.
            reasons.extend(check(r, evidence, as_of, evidence_index))
            capture = timestamp(r["captured_at"])
            available = timestamp(r["available_at"])
            if not capture <= available <= as_of or day > as_of.date():
                reasons.append("point_in_time_violation")
            sid = r["source_id"]
            if sid not in cached:
                cached[sid] = read_csv(source_bytes(root, sources[sid]))
            line = int(r["source_record"])
            if line < 1 or line > len(cached[sid]):
                raise ValueError("source record out of bounds")
            raw = cached[sid][line-1]
            if any(raw.get(f) != r.get(f) for f in ("symbol","trade_date","price_basis",*FIELDS)):
                reasons.append("source_record_mismatch")
        except (KeyError, ValueError, TypeError, InvalidOperation, OSError, OverflowError):
            reasons.append("missing_or_invalid_evidence")
        # No self-attested review flag can authorize production.
        reasons.append("independent_release_gate_not_implemented")
        cross_validated = bool(cross_source) and ohlc is not None and \
            cross_source.get((r.get("symbol"), r.get("trade_date"))) == ohlc
        tier = assign_tier(reasons, cross_validated)
        tiers[tier] += 1
        result.append({"key": key, "status": "HOLD", "tier": tier, "reasons": sorted(set(reasons))})
    return {"reviewed": len(rows), "admitted": 0, "tiers": dict(tiers), "records": result}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("candidates","registry","manifest","root","as-of"):
        p.add_argument("--"+name, required=True)
    p.add_argument('--evidence-manifest')
    p.add_argument('--cross-source', help='exception evidence consensus matrix CSV for Tier B corroboration')
    a = p.parse_args()
    from historical_evidence import load
    evidence = load(Path(a.root), json.loads(Path(a.evidence_manifest).read_text())) if a.evidence_manifest else None
    cross_source = cross_source_keys(a.cross_source) if a.cross_source else None
    manifest = json.loads(Path(a.manifest).read_text())
    report = evaluate(read_csv(Path(a.candidates).read_bytes()), registry(Path(a.registry).read_bytes()), manifest, Path(a.root), timestamp(a.as_of), evidence, cross_source)
    print(json.dumps(report, indent=2))
    return 2 if report["reviewed"] else 0

if __name__ == "__main__":
    raise SystemExit(main())
