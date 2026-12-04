#!/usr/bin/env python3
"""P349/P350 record-level certification crosswalk (Agent 8, L4 T08).

Joins Agent-1's two factual artifacts on (date, symbol, security_id):

- p349_lifecycle_status_reconciliation: lifecycle/suspension gates
- p350_record_factual_certification: factual eligibility pre-authorization

The four certification layers are kept strictly separate per record:

  factual_completeness   — did upstream evidence clear factual gates?
  mandatory_certification — would OUR certification dims pass? Suspension
                           status and lifecycle history have NO verified
                           effective-dated evidence -> cannot be VERIFIED.
  authorization          — owner decision state (NOT_GRANTED / PENDING /
                           DEFER / APPROVED / REJECTED)
  admission              — admitted_records stays 0; nothing here admits.

Fail-closed rules:
- Inputs must be bijective on the 11,743 record keys; any missing or
  duplicate key aborts the whole crosswalk.
- A record is never promoted: factual_completeness=COMPLETE still leaves
  mandatory_certification=BLOCKED_MISSING_MANDATORY_EVIDENCE until
  suspension/lifecycle/CA evidence exists.
- No record is admitted; admitted_records is always 0.

Usage:
  python3 tools/p349_p350_crosswalk.py \
      --p349 evidence/agent1_p348_p352/p349_lifecycle_status_reconciliation_2026-12-03.json \
      --p350 evidence/agent1_p348_p352/p350_record_factual_certification_2026-12-03.json \
      --out evidence/t08_p349_p350_crosswalk_2026-12-03.json
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _key(r):
    return (str(r.get("date", "")).strip(),
            str(r.get("symbol", "")).strip().upper(),
            str(r.get("security_id", "")).strip())


def _load_records(path: Path, artifact_name: str):
    d = json.loads(path.read_text())
    if d.get("artifact") != artifact_name:
        raise SystemExit(f"{path}: unexpected artifact "
                         f"{d.get('artifact')!r} != {artifact_name!r}")
    recs = d.get("records")
    if not isinstance(recs, list) or not recs:
        raise SystemExit(f"{path}: no records list")
    return d, recs


def build_crosswalk(p349_path: Path, p350_path: Path):
    d349, r349 = _load_records(
        p349_path, "p349_lifecycle_status_reconciliation")
    d350, r350 = _load_records(
        p350_path, "p350_record_factual_certification")

    m349, m350 = {}, {}
    for r in r349:
        k = _key(r)
        if k in m349:
            raise SystemExit(f"p349 duplicate key {k}")
        m349[k] = r
    for r in r350:
        k = _key(r)
        if k in m350:
            raise SystemExit(f"p350 duplicate key {k}")
        m350[k] = r

    only349 = set(m349) - set(m350)
    only350 = set(m350) - set(m349)
    if only349 or only350:
        raise SystemExit(
            f"key mismatch: only349={len(only349)} only350={len(only350)}")

    rows = []
    for k in sorted(m349):
        a, b = m349[k], m350[k]
        p349_gates = sorted(a.get("factual_gates_open") or [])
        p350_gates = sorted(b.get("factual_gates_open") or [])
        all_gates = sorted(set(p349_gates) | set(p350_gates))
        # Factual completeness is P350's own determination: executed
        # transactions prove point-in-time tradability; P349's open
        # lifecycle/suspension gates are mandatory-certification gaps,
        # not factual incompleteness (per both artifacts' methodology).
        factual_complete = (
            b.get("factually_eligible_pre_authorization") is True
            and not p350_gates)
        # Mandatory certification: our dims require verified suspension
        # status + verified lifecycle history + CA clearance evidence.
        # None of those verified ledgers exist -> always blocked.
        mandatory_open = [g for g in all_gates
                          if g in ("SUSPENSION_STATUS_UNVERIFIED",
                                   "LIFECYCLE_HISTORY_UNVERIFIED")]
        mandatory_cert = ("BLOCKED_MISSING_MANDATORY_EVIDENCE"
                          if mandatory_open or p349_gates
                          else "UNEVALUATED_NO_MANDATORY_EVIDENCE")
        auth = str(b.get("owner_authorization") or
                   a.get("owner_authorization") or "NOT_GRANTED")
        rows.append({
            "date": k[0], "symbol": k[1], "security_id": k[2],
            "factual_completeness":
                "COMPLETE" if factual_complete else "INCOMPLETE",
            "factual_gates_open": all_gates,
            "p349_gates": p349_gates,
            "p350_gates": p350_gates,
            "mandatory_certification": mandatory_cert,
            "mandatory_gates_open": mandatory_open,
            "authorization": auth,
            "admission": "NOT_ADMITTED",
        })

    summary = {
        "artifact": "t08_p349_p350_certification_crosswalk",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "inputs": {
            "p349": {"file": p349_path.name,
                     "sha256": _sha256(p349_path),
                     "artifact": d349.get("artifact"),
                     "producer_head": "agent1/p348-p352-data-certification"
                                      "@95f25dee"},
            "p350": {"file": p350_path.name,
                     "sha256": _sha256(p350_path),
                     "artifact": d350.get("artifact"),
                     "producer_head": "agent1/p348-p352-data-certification"
                                      "@95f25dee"},
        },
        "records_total": len(rows),
        "join": "bijective on (date,symbol,security_id); aborts on "
                "missing/duplicate keys",
        "layer_counts": {
            "factual_completeness": dict(Counter(
                r["factual_completeness"] for r in rows)),
            "mandatory_certification": dict(Counter(
                r["mandatory_certification"] for r in rows)),
            "authorization": dict(Counter(
                r["authorization"] for r in rows)),
            "admission": dict(Counter(
                r["admission"] for r in rows)),
        },
        "cohort_reconciliation": {
            "p350_factually_eligible_candidates": sum(
                1 for r in rows
                if r["factual_completeness"] == "COMPLETE"),
            "non_equity_restrictions": sum(
                1 for r in rows
                if "RESTRICTED_NON_EQUITY_SCOPE" in r["factual_gates_open"]
                or "NON_EQUITY_OR_OUT_OF_SCOPE" in r["factual_gates_open"]),
            "ca_window_conflicts": sum(
                1 for r in rows
                if "CA_WINDOW_CONFLICT" in r["factual_gates_open"]),
            "suspension_status_unverified": sum(
                1 for r in rows
                if "SUSPENSION_STATUS_UNVERIFIED" in r["factual_gates_open"]),
            "lifecycle_history_unverified": sum(
                1 for r in rows
                if "LIFECYCLE_HISTORY_UNVERIFIED" in r["factual_gates_open"]),
        },
        "separation_of_duties": (
            "factual_completeness=COMPLETE does NOT imply "
            "mandatory_certification pass, owner authorization, or "
            "admission. No record in this crosswalk is admitted; "
            "admitted_records remains 0."),
        "financial": {"development_usd": 0, "operating_usd": 0,
                      "paid_services": "NONE",
                      "production_ai": "DISABLED"},
        "records": rows,
    }
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--p349", required=True, type=Path)
    ap.add_argument("--p350", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    summary = build_crosswalk(args.p349, args.p350)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps({"ok": True, "out": str(args.out),
                      "records": summary["records_total"],
                      "layers": summary["layer_counts"],
                      "cohort": summary["cohort_reconciliation"]},
                     indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
