#!/usr/bin/env python3
"""AGENT 10 — ledger v4: merolagani adjusted/unadjusted rebind.

Integrity audit (agent10_integrity_audit_2026-12-03) found 36 rows whose
replacement_source_hash binds the ADJUSTED merolagani series
(<SYM>_adj1.json) while the proposed value — and the declared
price_basis=unadjusted — matches only the UNADJUSTED series
(<SYM>_adj0.json). Hash agreement alone masked the wrong artifact.

Repair: for each affected row, rebind replacement_source_hash to the
sha256 of the artifact whose extracted field value Decimal-equals the
proposed value, and record the rebind in source_row_ref. Rows are
otherwise byte-identical to v3; v3 is preserved unchanged.

Output: agent10_correction_request_ledger_v4_2026-12-03.{csv,json}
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

EVID = ROOT / "evidence"
IN = EVID / "agent10_correction_request_ledger_v3_2026-12-02.csv"
OUT_CSV = EVID / "agent10_correction_request_ledger_v4_2026-12-03.csv"
OUT_JSON = EVID / "agent10_correction_request_ledger_v4_2026-12-03.json"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    rows = list(csv.DictReader(IN.open()))
    rebound = []
    for r in rows:
        if "merolagani_unadjusted" not in r["source_row_ref"]:
            continue
        sym = r["symbol"]
        files = sorted(
            (EVID / "merolagani_unadjusted").glob(f"{sym}_adj*.json"))
        bound = [f for f in files if sha(f) == r["replacement_source_hash"]]
        hits = []
        for f in files:
            v, _ = A.extract_value(f, sym, r["trade_date"],
                                   r["affected_field"])
            if v is not None and v == A.D(r["proposed_value"]):
                hits.append(f)
        if bound and hits and bound[0] not in hits and len(hits) == 1:
            new = hits[0]
            r["replacement_source_hash"] = sha(new)
            r["source_row_ref"] += (
                f"|rebind:{bound[0].name}->{new.name}"
                ":adjusted_to_unadjusted_value_verified_2026-12-03")
            r["correction_rationale"] += (
                " | R4-REBIND: hash pointed to adjusted series; rebound "
                "to unadjusted artifact matching proposed value")
            rebound.append({"symbol": sym, "date": r["trade_date"],
                            "field": r["affected_field"],
                            "from": bound[0].name, "to": new.name})
    fields = list(rows[0].keys())
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    meta = {
        "artifact": "agent10_correction_request_ledger_v4_2026-12-03",
        "requests": len(rows),
        "rebound_rows": len(rebound),
        "rebinds": rebound,
        "completeness": dict(Counter(
            r["evidence_completeness"] for r in rows)),
        "note": ("v3 preserved; only replacement_source_hash/source_row_ref/"
                 "rationale changed on 36 misbound merolagani rows"),
        "admitted_records": 0,
        "research_only": True,
    }
    OUT_JSON.write_text(json.dumps(meta, indent=1) + "\n")
    print(json.dumps({"rebound": len(rebound),
                      "completeness": meta["completeness"]}, indent=1))


if __name__ == "__main__":
    main()
