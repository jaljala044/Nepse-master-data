#!/usr/bin/env python3
"""Agent-4: independent audit of every BS->AD date conversion used in
Agent-4 CA/suspension/merger evidence artifacts.

Collects all BS dates referenced by the evidence ledgers, re-converts
each via nepali_date_converter, sanity-checks ranges, and records
anchor conversions verified against external Nepali-calendar sources.

Emits evidence/p_agent4_bs_ad_audit_2026-12-03.json
admitted_records=0.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nepali_date_converter as ndc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
OUT = EV / "p_agent4_bs_ad_audit_2026-12-03.json"

SOURCES = [
    "p_agent4_ca_evidence_ledger_2026-12-03.json",
    "p_agent4_suspension_resumption_ledger_2026-12-03.json",
    "p_agent4_p355_resolution_evidence_2026-12-03.json",
    "p_agent4_merger_structured_evidence_2026-12-03.json",
    "p_agent4_ca_verification_pass_2026-12-03.json",
]

DEV = str.maketrans("०१२३४५६७८९", "0123456789")
BS_RE = re.compile(r"(२०\d{2}|20\d{2})[।\-/.\s]+(\d{1,2})[।\-/.\s]+(\d{1,2})")


def conv(y, m, d):
    try:
        return str(ndc.nepali_to_english_converter(int(y), int(m),
                                                  int(d)))
    except Exception:
        return None


def walk(obj, hits):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "ad":
                continue  # already-converted AD dates are not BS
            walk(v, hits)
    elif isinstance(obj, list):
        for v in obj:
            walk(v, hits)
    elif isinstance(obj, str):
        for m in BS_RE.finditer(obj.translate(DEV)):
            hits.add(tuple(int(g) for g in m.groups()))
    return hits


def collect():
    # hits: (y,m,d) -> {"artifacts": set, "explicit_bs_field": bool}
    pairs = {}
    ad_seen = set()   # dates under explicit "ad"/"ad_date" keys
    bs_seen = set()   # dates under explicit "bs"/"bs_date" keys
    ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")

    def add(h, name, explicit):
        rec = pairs.setdefault(h, {"artifacts": set(),
                                    "explicit_bs_field": False})
        rec["artifacts"].add(name)
        rec["explicit_bs_field"] |= explicit

    def walk_keys(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in ("ad", "ad_date") and isinstance(v, str):
                    m = ISO.match(v)
                    if m:
                        ad_seen.add(tuple(int(g) for g in m.groups()))
                if k in ("bs", "bs_date") and isinstance(v, str):
                    m = ISO.match(v)
                    if m:
                        bs_seen.add(tuple(int(g) for g in m.groups()))
                walk_keys(v)
        elif isinstance(o, list):
            for v in o:
                walk_keys(v)

    for name in SOURCES:
        p = EV / name
        if not p.exists():
            continue
        data = json.loads(p.read_text())
        walk_keys(data)
        hits = set()
        walk(data, hits)
        for h in hits:
            add(h, name, explicit=False)
        # normalized bs fields stored as "2079-03-02" inside dicts
        def walk2(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k == "bs" and isinstance(v, str):
                        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", v)
                        if m:
                            add(tuple(int(g) for g in m.groups()),
                                name, explicit=True)
                    else:
                        walk2(v)
            elif isinstance(o, list):
                for v in o:
                    walk2(v)
        walk2(data)
    return pairs, ad_seen, bs_seen


def main():
    pairs, ad_seen, bs_seen = collect()
    rows = []
    anomalies = []
    for (y, m, d), rec in sorted(pairs.items()):
        srcs = rec["artifacts"]
        ad = conv(y, m, d)
        tup = (y, m, d)
        if not rec["explicit_bs_field"] and 1900 <= y <= 2035:
            # year overlaps AD range; a bare "2002-03-30" in free text
            # is ambiguous UNLESS the same ISO date appears under an
            # explicit "ad" key elsewhere (then it is AD, not BS).
            if tup in ad_seen:
                kind = "AD_CONFIRMED_NOT_BS"
            elif tup in bs_seen:
                kind = "BS_CONFIRMED_VIA_EXPLICIT_FIELD"
            else:
                kind = "AMBIGUOUS_BS_VS_AD"
        elif ad is None:
            kind = "INVALID_BS_DATE"
        elif int(ad[:4]) < 1900:
            kind = "HISTORICAL_PRE_1900_AD"
        elif not (1990 <= int(ad[:4]) <= 2035):
            kind = "OUT_OF_EXPECTED_RANGE"
        else:
            kind = None
        row = {"bs": f"{y}-{m:02d}-{d:02d}", "ad": ad,
               "sources": sorted(srcs),
               "explicit_bs_field": rec["explicit_bs_field"],
               "flag": kind}
        rows.append(row)
        if kind in ("INVALID_BS_DATE", "OUT_OF_EXPECTED_RANGE",
                    "AMBIGUOUS_BS_VS_AD", "AD_CONFIRMED_NOT_BS",
                    "BS_CONFIRMED_VIA_EXPLICIT_FIELD"):
            anomalies.append(row)
    # anchors verified against external Nepali calendar sources
    anchors = [
        {"bs": "2081-01-01", "ad_expected": "2024-04-13",
         "ad_actual": conv(2081, 1, 1),
         "source": "myRepublica/embassy holiday lists; BS2081 = "
                   "2024-04-13..2025-04-13 (366 days)"},
        {"bs": "2080-01-01", "ad_expected": "2023-04-14",
         "ad_actual": conv(2080, 1, 1),
         "source": "BS2080 new year = 2023-04-14"},
        {"bs": "2082-04-01", "ad_expected": "2025-07-17",
         "ad_actual": conv(2082, 4, 1),
         "source": "FY2082/83 start = BS 2082-04-01"},
        {"bs": "2079-03-02", "ad_expected": "2022-06-16",
         "ad_actual": conv(2079, 3, 2),
         "source": "converter output; replaces earlier ~2022-05-17 "
                   "approximation in GBIME suspension note"},
    ]
    import collections
    flags = collections.Counter(r["flag"] for r in rows if r["flag"])
    anchor_fail = [a for a in anchors
                   if a["ad_actual"] != a["ad_expected"]]
    out = {
        "artifact": "p_agent4_bs_ad_audit",
        "generated": "2026-12-03", "agent": 4,
        "task": "audit all BS->AD conversions in Agent-4 evidence",
        "converter": "tools/nepali_date_converter.py "
                     "(nepali-date-converter 0.0.1)",
        "distinct_bs_dates": len(rows),
        "flag_counts": dict(flags),
        "conversions": rows,
        "anchors": anchors,
        "anchor_failures": anchor_fail,
        "anomalies": anomalies,
        "semantics": "AD dates are converter output, not independently "
                     "re-derived per date; anchors + range checks bound "
                     "the error surface. OCR-extracted BS dates remain "
                     "UNVERIFIED until page-image review.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print("distinct BS dates:", len(rows),
          "| anomalies:", len(anomalies),
          "| anchor failures:", len(anchor_fail))


if __name__ == "__main__":
    main()
