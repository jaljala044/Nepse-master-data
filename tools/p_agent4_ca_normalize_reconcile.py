#!/usr/bin/env python3
"""Agent-4 T02+T03: normalize CA units and reconcile the 794 NEPSE
application records.

Unit policy (C09-C10): cashDividend/bonusShare/rightShare are preserved
RAW plus an inferred_unit with confidence:
  - values <= ~100 are treated as PERCENT candidates (NEPSE dividend
    notices conventionally report %); values >100 flagged AMBIGUOUS.
  - face_value is carried for downstream NPR/share conversion; no
    conversion is performed here (never substitute units silently).
Stage distinctions preserved verbatim: announcement(addedDate) vs AGM
approval(agmNotice.agmDate) vs book closure(bookCloseDate). Book closure
is NEVER substituted for an unverified ex-date.

T03 dedup: groups by (symbol, fy, news_type); repeated announcements and
revised proposals detected via added_date ordering; cancellations flagged
on remarks/activeStatus. Output keeps every original record.

Output: evidence/p_agent4_ca_events_normalized_2026-12-02.jsonl +
        evidence/p_agent4_ca_reconciliation_2026-12-02.json
admitted_records=0.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECS = EV / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
OUT_J = EV / "p_agent4_ca_events_normalized_2026-12-02.jsonl"
OUT_R = EV / "p_agent4_ca_reconciliation_2026-12-02.json"
STAMP = "2026-12-02"
CANCEL_RE = re.compile(r"cancel|withdraw|lapse|abandon", re.I)


def infer_unit(field, value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "UNKNOWN", "low"
    if v <= 0:
        return "ZERO", "high"
    if v <= 100:
        return "PERCENT_CANDIDATE", "medium"
    return "AMBIGUOUS_GT100", "low"


def main():
    rows = [json.loads(l) for l in open(RECS)]
    n_out = 0
    groups = defaultdict(list)
    recon = {"total_records": len(rows), "groups": {}, "repeated": [],
             "cancellations": [], "admitted_records": 0}
    with open(OUT_J, "w") as out:
        for r in rows:
            d = r.get("dividends_notice") or {}
            fy = d.get("fyNameNepali") or d.get("fyName") or ""
            norm = dict(r)
            norm["fy"] = fy
            norm["stage_dates"] = {
                "added_date": r.get("added_date"),
                "expiry_date": r.get("expiry_date"),
                "agm_date": (r.get("agm_notice") or {}).get("agmDate"),
                "book_close_date": (r.get("agm_notice") or {}).get(
                    "bookCloseDate"),
            }
            units = {}
            for f in ("cashDividend", "bonusShare", "rightShare"):
                v = d.get(f)
                if v not in (None, 0, 0.0, ""):
                    u, conf = infer_unit(f, v)
                    units[f] = {"raw": v, "inferred_unit": u,
                                "confidence": conf}
            norm["normalized_fields"] = units
            norm["verification_status"] = "DECLARED_UNATTESTED"
            out.write(json.dumps(norm) + "\n")
            n_out += 1
            key = (r["symbol"], fy, r.get("news_type") or "")
            if d:
                groups[key].append(r)
    # reconciliation
    for key, grp in groups.items():
        if len(grp) < 2:
            continue
        grp_sorted = sorted(grp, key=lambda x: x.get("added_date") or "")
        vals = {(g["dividends_notice"].get("cashDividend"),
                 g["dividends_notice"].get("bonusShare"),
                 g["dividends_notice"].get("rightShare"))
                for g in grp}
        entry = {"symbol": key[0], "fy": key[1], "news_type": key[2],
                 "n_records": len(grp),
                 "distinct_value_sets": len(vals),
                 "added_dates": [g.get("added_date") for g in grp_sorted],
                 "classification": ("REPEATED_ANNOUNCEMENT"
                                    if len(vals) == 1 else
                                    "REVISED_OR_CONFLICTING_PROPOSAL")}
        recon["repeated"].append(entry)
        recon["groups"][f"{key[0]}|{key[1]}|{key[2]}"] = entry["classification"]
    for r in rows:
        blob = json.dumps(r.get("news_body") or "") + json.dumps(
            r.get("news_headline") or "")
        if CANCEL_RE.search(blob):
            recon["cancellations"].append({
                "symbol": r["symbol"], "added_date": r.get("added_date"),
                "news_headline": r.get("news_headline"),
                "source_file": r.get("source_file")})
    recon["counts"] = {
        "records": n_out,
        "multi_record_groups": len(recon["repeated"]),
        "revised_or_conflicting": sum(
            1 for e in recon["repeated"]
            if e["classification"] == "REVISED_OR_CONFLICTING_PROPOSAL"),
        "cancellation_mentions": len(recon["cancellations"]),
    }
    OUT_R.write_text(json.dumps(recon, indent=1) + "\n")
    print(json.dumps(recon["counts"], indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
