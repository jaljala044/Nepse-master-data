#!/usr/bin/env python3
"""Agent-4 Task-5: versioned corporate-action unit registry.

One row per (symbol, action_type, fiscal_year, application_id) drawn
from the NEPSE-app dividend/agm filings. Records preserve the ORIGINAL
value and unit exactly as the source system reports them, plus any
normalized value ONLY where a conversion rule is verified in scope.

Conversion rules are scoped: a rule verified for one symbol/FY must
not be generalized. Where unit semantics are unverified the
normalized fields stay null and status stays DECLARED_UNATTESTED.

Emits evidence/p_agent4_ca_unit_registry_v1_2026-12-03.json
admitted_records=0.
"""
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
RECS = EV / "p_agent4_nepse_app_ca_records_2026-12-02.jsonl"
UNITV = EV / "p_agent4_unit_verification_2026-12-03.json"
OUT = EV / "p_agent4_ca_unit_registry_v1_2026-12-03.json"
REGISTRY_VERSION = "ca-unit-registry/1.0.0"

# Verified conversion rules — EMPTY by design until per-symbol page
# review confirms unit semantics. Rules are added only with evidence.
VERIFIED_RULES = {
    # example shape (none certified yet):
    # ("GMFIL", "bonusShare"): {"rule": "x100 -> percent",
    #                          "scope": "FY2078/79 only",
    #                          "evidence": "...", "status": "..."},
}


def main():
    unitv = {}
    if UNITV.exists():
        for r in json.loads(UNITV.read_text())["results"]:
            unitv[r["application_id"]] = r["unit_checks"]

    rows = []
    for line in RECS.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        kind = r.get("kind")
        notices = []
        dn = r.get("dividends_notice") or {}
        an = r.get("agm_notice") or {}
        if isinstance(dn, dict) and dn:
            notices.append(("dividends_notice", dn))
        if isinstance(an, dict) and an:
            notices.append(("agm_notice", an))
        for src, n in notices:
            for field, atype in (("cashDividend", "cash_dividend"),
                                 ("bonusShare", "bonus_issue"),
                                 ("rightShare", "rights_issue")):
                v = n.get(field)
                if v is None:
                    continue
                key = (r["symbol"], atype)
                rule = VERIFIED_RULES.get(key)
                uc = unitv.get(r.get("application_id"), {})
                rows.append({
                    "symbol": r["symbol"],
                    "action_type": atype,
                    "fiscal_year": (dn.get("fyNameNepali")
                                    or "").replace("-", "/") or None,
                    "application_id": r.get("application_id"),
                    "source_system": "nepalstock_app_" + kind,
                    "notice_field": f"{src}.{field}",
                    "original_value": v,
                    "original_unit": "source_field_unit_unverified",
                    "normalized_value": None,
                    "conversion_rule": (rule["rule"] if rule else None),
                    "rule_scope": (rule.get("scope") if rule else None),
                    "evidence_sha256": r.get("source_sha256"),
                    "unit_check": uc,
                    "verification_status": "DECLARED_UNATTESTED",
                    "note": "normalized_value null until unit rule "
                            "verified for THIS symbol+FY; do not "
                            "generalize GMFIL x100 finding",
                })

    out = {
        "artifact": "p_agent4_ca_unit_registry",
        "registry_version": REGISTRY_VERSION,
        "generated": "2026-12-03", "agent": 4,
        "task": "Task-5 versioned CA unit registry",
        "entries": rows,
        "entry_count": len(rows),
        "symbols": len({r["symbol"] for r in rows}),
        "verified_rules": VERIFIED_RULES,
        "semantics": "original_value/unit preserved verbatim; "
                     "normalized_value only populated inside verified "
                     "rule scope; everything else stays null + "
                     "DECLARED_UNATTESTED.",
        "admitted_records": 0,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False))
    print("entries", len(rows), "symbols", out["symbols"])


if __name__ == "__main__":
    main()
