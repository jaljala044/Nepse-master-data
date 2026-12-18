#!/usr/bin/env python3
"""AGENT 10 — ledger v5: price-basis-enforced value provenance (N27–N29).

Generalizes the v4 merolagani rebind into a basis-aware rule applied to
ALL 1,489 requests:

  * Every candidate artifact is tagged with a price basis:
      adjusted   — merolagani `*_adj1.json` (corporate-action adjusted)
      unadjusted — floorsheet txn archives, chukul/sharesansar/sharehub/
                   official bars, exception ledger, merolagani `*_adj0`
  * The proposed value is extracted (Decimal) from every candidate.
  * Rebind allowed ONLY when exactly one basis-eligible artifact
    contains the value:
      - 0 eligible hits            -> VALUE_UNVERIFIED (restricted)
      - >1 eligible hits           -> AMBIGUOUS_MULTI_SOURCE (no rebind)
      - hits exist but wrong basis -> BASIS_MISMATCH (no rebind)
      - bound artifact contains it -> PRIMARY_VALUE_MATCH
  * Bound artifact containing the value under the WRONG declared basis
    is flagged BASIS_METADATA_MISMATCH — never silently accepted.

Outputs ledger v5 (v4 preserved) + per-row value_binding provenance.
"""
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent10_integrity_audit as A  # noqa: E402
import agent10_ledger_v3_enrich as ENR  # noqa: E402

EVID = ROOT / "evidence"
IN = EVID / "agent10_correction_request_ledger_v4_2026-12-03.csv"
OUT_CSV = EVID / "agent10_correction_request_ledger_v5_2026-12-03.csv"
OUT_JSON = EVID / "agent10_correction_request_ledger_v5_2026-12-03.json"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def artifact_basis(path: Path, field: str = "") -> str:
    """Price basis of a bound artifact FOR the given field.

    Only merolagani *_adj1.json is an adjusted PRICE series; adj0 and
    all other raw archives are unadjusted. Corporate-action adjustment
    scales prices only — per-date share volume is identical across the
    adj0/adj1 series (verified AHPC/API/HIDCL/MERO/SPDL/SKBBL), so
    volume/turnover fields are basis-neutral."""
    n = path.name
    if field in ("volume", "turnover"):
        return "unadjusted"
    if "merolagani_unadjusted" in str(path) and n.endswith("_adj1.json"):
        return "adjusted"
    return "unadjusted"


def declared_basis(row) -> str:
    b = (row.get("price_basis") or "").strip().lower()
    # 'raw' is this ledger's vocabulary for unadjusted trading values
    if b == "raw":
        return "unadjusted"
    return b if b in ("unadjusted", "adjusted") else "unknown"


def value_hits(row):
    """Return (bound_path, hits) where hits = [(path, basis)] of
    candidates whose extracted field Decimal-equals proposed_value."""
    ok, detail = ENR.verify_replacement(row)
    bound = Path(detail) if ok is True else None
    prop = A.D(row["proposed_value"])
    hits = []
    if prop is None:
        return bound, hits, "PROPOSED_NONNUMERIC"
    for p in A._candidate_paths(row):
        v, _ = A.extract_value(p, row["symbol"], row["trade_date"],
                               row["affected_field"])
        if v is not None and v == prop:
            hits.append((p, artifact_basis(p)))
    return bound, hits, None


def classify(row):
    """Pure decision function — unit-tested directly.
    Returns (action, status, target_path_or_None).
    action: 'keep' | 'rebind' | 'flag'"""
    bound, hits, early = value_hits(row)
    if early:
        return "flag", early, None
    db = declared_basis(row)
    if db == "unknown":
        return "flag", "BASIS_METADATA_MISSING", None
    eligible = [(p, b) for p, b in hits if b == db]
    ineligible = [(p, b) for p, b in hits if b != db]
    bound_hit = bound is not None and any(p == bound for p, _ in hits)
    if bound_hit:
        # bound artifact evidences the value — but only acceptable if
        # its own basis matches the declaration
        bb = artifact_basis(bound, row["affected_field"])
        if bb != db:
            return "flag", "BASIS_METADATA_MISMATCH", None
        return "keep", "PRIMARY_VALUE_MATCH", None
    if ineligible and not eligible:
        return "flag", "BASIS_MISMATCH", None
    if len(eligible) == 1:
        return "rebind", "REBIND_SINGLE_SOURCE", eligible[0][0]
    if len(eligible) > 1:
        return "flag", "AMBIGUOUS_MULTI_SOURCE", None
    return "flag", "VALUE_UNVERIFIED", None


def main():
    rows = list(csv.DictReader(IN.open()))
    stats = Counter()
    rebinds = []
    flags = []
    for r in rows:
        action, status, target = classify(r)
        stats[status] += 1
        r["value_binding"] = status
        if action == "rebind":
            old = r["replacement_source_hash"]
            r["replacement_source_hash"] = sha(target)
            r["source_row_ref"] += (
                f"|rebind5:{target.name}:single_basis_eligible_value"
                "_verified_2026-12-03")
            r["correction_rationale"] += (
                f" | R5-PROVENANCE: rebound to {target.name} — sole "
                f"{declared_basis(r)}-basis artifact containing the "
                "proposed value")
            rebinds.append({"symbol": r["symbol"],
                            "date": r["trade_date"],
                            "field": r["affected_field"],
                            "from_hash": old[:16],
                            "to": str(target)})
        elif action == "flag" and status in (
                "VALUE_UNVERIFIED", "BASIS_MISMATCH",
                "AMBIGUOUS_MULTI_SOURCE", "BASIS_METADATA_MISMATCH",
                "BASIS_METADATA_MISSING", "PROPOSED_NONNUMERIC"):
            flags.append({"symbol": r["symbol"],
                          "date": r["trade_date"],
                          "field": r["affected_field"],
                          "status": status,
                          "price_basis": r["price_basis"]})
            r["correction_rationale"] += f" | R5-RESTRICT:{status}"
    fields = list(rows[0].keys())
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    meta = {
        "artifact": "agent10_correction_request_ledger_v5_2026-12-03",
        "requests": len(rows),
        "value_binding": dict(stats),
        "rebinds": len(rebinds),
        "rebind_detail": rebinds,
        "restricted": flags,
        "note": ("v4 preserved; basis-enforced provenance applied to all "
                 "rows; only single-basis-eligible unique value sources "
                 "rebound; ambiguous/basis-mismatch/unverified flagged"),
        "admitted_records": 0,
        "research_only": True,
    }
    OUT_JSON.write_text(json.dumps(meta, indent=1) + "\n")
    print(json.dumps({"bindings": dict(stats), "rebinds": len(rebinds),
                      "restricted": len(flags)}, indent=1))


if __name__ == "__main__":
    main()
