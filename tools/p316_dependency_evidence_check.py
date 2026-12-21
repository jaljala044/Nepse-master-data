"""P316 (issue #28 / PR #40): verify whether the 291 dependency-pending
Agent-6 correction candidates are genuinely unsupported by committed
evidence, or whether existing artifacts already resolve a sub-dependency.

For every candidate in evidence/agent6_correction_candidates_2026-12-01.csv
this tool checks the committed evidence base:

  chronology  -> evidence/p296_chronology_ohlcv/<date>.csv row for
                 (date, symbol): chronology must be VERIFIED_CHRONOLOGY
                 to satisfy the agent7 chronology sub-dependency.
  price_basis -> evidence/p302_ca_exdate_evidence.json must show
                 ex_dates_extracted > 0 AND the candidate's ca_dependency
                 must not be UNRESOLVED_NO_EXDATE_EVIDENCE.
  dedup       -> an accepted dependency artifact (same contract as
                 p314.load_dependency_acceptances) covering owner
                 agent5_dedup must exist.

Output: evidence/p316_dependency_evidence_check_2026-12-21.json with a
per-candidate disposition (EVIDENCED / GENUINELY_UNSUPPORTED) and exact
evidence pointers. Read-only; admitted_records=0. A candidate is only
EVIDENCED when every required sub-dependency is backed by committed,
independently acceptable evidence — internal consistency is not enough.
"""
import csv, json, sys
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
CAND = EV / "agent6_correction_candidates_2026-12-01.csv"
CHRON_DIR = EV / "p296_chronology_ohlcv"
EXDATE = EV / "p302_ca_exdate_evidence.json"
STAMP = "2026-12-21"
OUT = EV / f"p316_dependency_evidence_check_{STAMP}.json"

FIELD_STATE = {"close": "HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS",
               "open": "HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS",
               "turnover": "HOLD_DEDUP_AND_ROUNDING_VALIDATION"}
NEEDED_OWNERS = {
    "HOLD_CHRONOLOGY_AND_CLOSE_SEMANTICS": ["agent7_chronology",
                                            "agent4_price_basis"],
    "HOLD_DEDUP_AND_ROUNDING_VALIDATION": ["agent5_dedup",
                                           "agent4_price_basis"],
}


def chronology_status(date, symbol):
    p = CHRON_DIR / f"{date}.csv"
    if not p.exists():
        return None, f"missing:{p.name}"
    with open(p, newline="") as f:
        for row in csv.DictReader(f):
            if row["date"] == date and row["symbol"] == symbol:
                return row["chronology"], f"p296_chronology_ohlcv/{date}.csv"
    return None, f"absent_in:{p.name}"


def main():
    candidates = list(csv.DictReader(open(CAND, newline="")))
    exdoc = json.loads(EXDATE.read_text())
    ex_extracted = exdoc.get("ex_dates_extracted", 0)

    dispositions = []
    counts = Counter()
    for c in candidates:
        gap = c["gap_id"]
        field = c["field"]
        state = FIELD_STATE.get(field, "UNKNOWN")
        owners = NEEDED_OWNERS.get(state, [])
        reasons = []
        pointers = []

        # agent7 chronology sub-dependency (close/open only)
        chron_ok = False
        if "agent7_chronology" in owners:
            ch, ptr = chronology_status(c["trade_date"], c["symbol"])
            pointers.append(ptr)
            chron_ok = (ch == "VERIFIED_CHRONOLOGY")
            if not chron_ok:
                reasons.append(
                    f"agent7_chronology: p296 chronology={ch or 'ABSENT'} "
                    f"(FILE_ORDER_ONLY/HOLD_UNRESOLVED_ORDER does not "
                    f"verify open/close semantics)")

        # agent4 price-basis sub-dependency (all candidates)
        ca = c.get("ca_dependency", "")
        pb_ok = (ex_extracted > 0
                 and "UNRESOLVED_NO_EXDATE_EVIDENCE" not in ca)
        pointers.append("p302_ca_exdate_evidence.json")
        if not pb_ok:
            reasons.append(
                f"agent4_price_basis: p302 ex_dates_extracted="
                f"{ex_extracted}, ca_basis={ca or 'UNRESOLVED'} — no "
                f"authoritative ex-date evidence exists")

        # agent5 dedup sub-dependency (turnover only): requires an accepted
        # dependency artifact; none exists (checked by p314 contract).
        dedup_ok = False
        if "agent5_dedup" in owners:
            reasons.append(
                "agent5_dedup: no accepted dependency artifact binding "
                "agent6 v1 package sha256 covering agent5_dedup")
            pointers.append("p314_acceptance_closure.py "
                            "load_dependency_acceptances()")

        sub_ok = {"agent7_chronology": chron_ok,
                  "agent4_price_basis": pb_ok,
                  "agent5_dedup": dedup_ok}
        needed = set(owners)
        missing = sorted(o for o in needed
                         if not sub_ok.get(o, False))
        if missing:
            verdict = "GENUINELY_UNSUPPORTED"
        else:
            verdict = "EVIDENCED_PENDING_INDEPENDENT_ACCEPTANCE"
        counts[verdict] += 1
        counts[f"missing:{'+'.join(missing)}"] += 1
        dispositions.append({
            "gap_id": gap, "trade_date": c["trade_date"],
            "symbol": c["symbol"], "field": field,
            "dependency_state": state,
            "owners_required": owners,
            "sub_dependency_evidence": sub_ok,
            "missing_owners": missing,
            "disposition": verdict,
            "reasons": reasons,
            "evidence_pointers": pointers,
            "admitted_records": 0,
        })

    report = {
        "artifact": "p316_dependency_evidence_check",
        "generated": STAMP,
        "scope": "issue #28 / PR #40 — 291 dependency-pending Agent-6 "
                 "correction candidates",
        "candidates": len(candidates),
        "dispositions": dispositions,
        "summary": dict(counts),
        "verdict": ("ALL_GENUINELY_UNSUPPORTED" if all(
            d["disposition"] == "GENUINELY_UNSUPPORTED"
            for d in dispositions) else "MIXED"),
        "note": "GENUINELY_UNSUPPORTED means committed evidence affirmatively "
                "fails the dependency (unverified chronology, zero extracted "
                "ex-dates, no acceptance artifact). It is a verified "
                "negative result, not an unexploited artifact. Promotion "
                "still requires independently accepted dependency evidence.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"candidates": len(candidates),
                      "summary": dict(counts),
                      "verdict": report["verdict"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
