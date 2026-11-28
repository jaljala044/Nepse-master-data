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

def evaluate(rows, ids, sources, root, as_of, evidence=None):
    from historical_evidence import check
    counts = Counter((r.get("security_id"), r.get("trade_date"), r.get("price_basis")) for r in rows)
    cached = {}
    result = []
    for r in rows:
        reasons = []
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
            o,h,l,c,q = v
            if not all(x.is_finite() for x in v) or min(o,h,l,c) <= 0 or q <= 0 or q != q.to_integral_value() or not l <= min(o,c) <= max(o,c) <= h:
                reasons.append("invalid_ohlcv")
            identity = ids.get(r["security_id"])
            if not identity or identity["symbol"] != r["symbol"]:
                reasons.append("outside_current_equity_snapshot")
            # Current membership is not historical lifecycle evidence.
            reasons.extend(check(r, evidence, as_of))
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
        result.append({"key": key, "status": "HOLD", "reasons": sorted(set(reasons))})
    return {"reviewed": len(rows), "admitted": 0, "records": result}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("candidates","registry","manifest","root","as-of"):
        p.add_argument("--"+name, required=True)
    p.add_argument('--evidence-manifest')
    a = p.parse_args()
    from historical_evidence import load
    evidence = load(Path(a.root), json.loads(Path(a.evidence_manifest).read_text())) if a.evidence_manifest else None
    manifest = json.loads(Path(a.manifest).read_text())
    report = evaluate(read_csv(Path(a.candidates).read_bytes()), registry(Path(a.registry).read_bytes()), manifest, Path(a.root), timestamp(a.as_of), evidence)
    print(json.dumps(report, indent=2))
    return 2 if report["reviewed"] else 0

if __name__ == "__main__":
    raise SystemExit(main())
