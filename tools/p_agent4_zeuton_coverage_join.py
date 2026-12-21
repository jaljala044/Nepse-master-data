#!/usr/bin/env python3
"""Agent-4 evidence-recovery T04 — join zeuton historical CA register
against the v4 field-correction clearance dispositions.

Zeuton corporate_actions CSV is an UNVERIFIED_SOURCE_ONLY aggregator
covering BS 2062-2082. It CANNOT prove absence of a corporate action,
but a positive (symbol, BS-year) row is real acquired evidence that a
CA declaration existed for that period — upgrading
NO_CA_COVERAGE_FOR_PERIOD to CA_EVENT_WINDOW_UNVERIFIED (event exists,
verified effective date still missing). Nothing is marked verified;
no ex-dates are inferred.
"""
import csv, hashlib, json, re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
ZEUTON = ROOT / "verified/corporate_actions/corporate_actions_zeuton.csv"
V4 = EV / "p_agent4_field_correction_clearance_v4_2026-12-02.json"
OUT = EV / "p_agent4_coverage_zeuton_join_2026-12-02.json"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def bs_fy_of_request(gap_key):
    """gap_key = ISO_DATE:SYMBOL. Map ISO date -> candidate BS FY labels
    matching zeuton 'YYYY/YYYY' format (mid-July boundary)."""
    iso = gap_key.split(":", 1)[0]
    y, m = int(iso[:4]), int(iso[5:7])
    return {f"{y+57}/{y+58}" if m >= 7 else f"{y+56}/{y+57}",
            f"{y+56}/{y+57}" if m >= 7 else f"{y+55}/{y+56}"}


def main():
    zrows = list(csv.DictReader(open(ZEUTON, encoding="utf-8-sig")))
    zeu = defaultdict(list)
    for r in zrows:
        zeu[(r["symbol"], r["bs_year_label"])].append(
            {"action_type": r["action_type"], "value": r["value"],
             "detail_raw": r["detail_raw"]})
    v4 = json.loads(V4.read_text())
    results = v4["results"]
    upgraded = Counter()
    out_rows = []
    groups = defaultdict(list)  # (symbol, bs_fy) -> gap_keys needing acquisition
    for r in results:
        sym = r["gap_key"].split(":", 1)[1]
        cand = bs_fy_of_request(r["gap_key"])
        hits = []
        for fy in cand:
            hits += [(fy, e) for e in zeu.get((sym, fy), [])]
        nr = dict(r)
        nr["zeuton_evidence"] = [
            {"bs_year_label": fy, **e} for fy, e in hits] or None
        if r["decision"] == "NO_CA_COVERAGE_FOR_PERIOD" and hits:
            nr["decision"] = "CA_EVENT_WINDOW_UNVERIFIED"
            nr["decision_note"] = (
                "zeuton UNVERIFIED_SOURCE_ONLY row(s) place a CA "
                "declaration in this BS year; verified effective "
                "date still required")
            upgraded["NO_CA_COVERAGE_FOR_PERIOD->CA_EVENT_WINDOW_UNVERIFIED"] += 1
        elif r["decision"] == "NO_CA_COVERAGE_FOR_PERIOD":
            nr["decision_note"] = (
                "no zeuton corroboration either — coverage remains "
                "unknown, NOT proven absence")
        out_rows.append(nr)
        if r["decision"] in ("NO_CA_COVERAGE_FOR_PERIOD",
                             "UNRESOLVED_COVERAGE_FOR_PERIOD",
                             "CA_EVENT_WINDOW_UNVERIFIED"):
            for fy in cand:
                groups[(sym, fy)].append(r["gap_key"])
    counts = Counter(r["decision"] for r in out_rows)
    doc = {
        "artifact": "p_agent4_coverage_zeuton_join",
        "generated": "2026-12-02", "agent": 4, "task": "T04",
        "inputs": {"field_clearance_v4_sha256": sha(V4),
                   "zeuton_sha256": sha(ZEUTON)},
        "zeuton_status": "UNVERIFIED_SOURCE_ONLY — corroboration only; "
                         "cannot prove absence; no ex-dates inferred",
        "decision_counts": dict(counts),
        "upgrades": dict(upgraded),
        "acquisition_groups": {
            f"{s}|{fy}": {"symbol": s, "bs_fy": fy,
                          "n_fields": len(g), "gap_keys": g[:50]}
            for (s, fy), g in sorted(groups.items())},
        "note": "groups deduplicate acquisition targets by "
                "(security, fiscal year); underlying event = zeuton "
                "action_type rows where present",
        "results": out_rows,
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(doc, indent=1))
    print(json.dumps({"counts": dict(counts), "upgrades": dict(upgraded),
                      "groups": len(groups), "out": str(OUT)}, indent=1))


if __name__ == "__main__":
    main()
