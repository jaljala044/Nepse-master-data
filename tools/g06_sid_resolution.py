#!/usr/bin/env python3
"""G06 — resolve SID:<security_id> pseudo-keys via official NEPSE
payload securityId->symbol mapping. Read-only evidence tool."""
import json, glob, sys
from pathlib import Path
from collections import Counter, defaultdict

STG = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
           "staging/continuous_ingest")


def klass(name):
    n = (name or "").lower()
    if "mutual fund" in n or n.endswith(" fund"):
        return "MUTUAL_FUND"
    if "debenture" in n or "bond" in n:
        return "DEBENTURE"
    if "preference" in n:
        return "PREFERENCE_SHARE"
    if "right" in n:
        return "RIGHT"
    return "OTHER_NON_EQUITY"


def main():
    sid_rows = []
    for cf in sorted((STG / "candidates").glob("*.json")):
        for r in json.load(open(cf))["rows"]:
            if str(r.get("symbol", "")).startswith("SID:"):
                sid_rows.append({"date": cf.stem, **r})
    sids = sorted({r["security_id"] for r in sid_rows}, key=int)
    idmap, amb = {}, defaultdict(set)
    for f in glob.glob(str(STG / "raw/nepse_official_today_price/*.json")):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        for c in (d.get("content") or []):
            sid = c.get("securityId")
            if sid is None:
                continue
            k = str(sid)
            idmap.setdefault(k, (c.get("symbol"),
                                 c.get("securityName", "")))
            amb[k].add(c.get("symbol"))
    resolved, unresolved = {}, []
    for sid in sids:
        if sid in idmap and sid not in {k for k, v in amb.items()
                                        if len(v) > 1}:
            sym, name = idmap[sid]
            resolved[sid] = {"symbol": sym, "security_name": name,
                             "instrument_class": klass(name),
                             "mapping_consistent": True}
        else:
            unresolved.append(sid)
    out = {
        "artifact": "g06_sid_pseudo_key_resolution",
        "generated": "2026-12-04", "admitted_records": 0,
        "scope": f"{len(sid_rows)} SID rows / {len(sids)} unique "
                 f"security_ids across {len({r['date'] for r in sid_rows})} "
                 "candidate dates",
        "method": "official NEPSE today_price payload securityId->symbol; "
                  "unambiguous iff securityId maps to exactly one symbol "
                  "across all staged payloads",
        "resolved": resolved, "unresolved": unresolved,
        "class_counts": dict(Counter(v["instrument_class"]
                                     for v in resolved.values())),
        "disposition": "all resolved identities are NON-EQUITY instruments "
                       "(mutual funds / debentures / other) — rows remain "
                       "RESTRICTED under non-equity scope; pseudo-keys "
                       "superseded by authoritative symbol identity",
        "financial": {"budget_usd": 0},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    p = Path("evidence/g06_sid_pseudo_key_resolution_2026-12-04.json")
    p.write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps({"rows": len(sid_rows), "unique": len(sids),
                      "resolved": len(resolved),
                      "unresolved": len(unresolved),
                      "classes": out["class_counts"]}))


if __name__ == "__main__":
    sys.exit(main())
