#!/usr/bin/env python3
"""Agent-4 OCR-recovery T04: resolve the 540 deduplicated CA acquisition
groups against evidence actually held, using the zeuton register strictly
as discovery/secondary corroboration.

For each (symbol, BS-FY) group:
  - zeuton rows for symbol+FY -> candidate event types (discovery only)
  - consolidated NEPSE-app events (bonus/rights/cash dividend) matching
    symbol+FY -> held declarations (DECLARED_UNATTESTED)
  - P158 archive corporate-action notices for the symbol -> held notices
Classification:
  DECLARATION_HELD_EFFECTIVE_UNVERIFIED  (app-filed declaration exists;
      missing artifact = exchange/CDSC effective-or-ex-date notice)
  DISCOVERY_ONLY_ACQUISITION_TARGET       (zeuton only; name the needed
      original issuer/exchange/regulatory document)
  NO_EVIDENCE_HELD                        (nothing; still unknown, not absent)

admitted_records=0. Research reconciliation only.
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JOIN = ROOT / "evidence" / "p_agent4_coverage_zeuton_join_2026-12-02.json"
ZEUTON = ROOT / "verified" / "corporate_actions" / "corporate_actions_zeuton.csv"
CONSOL = ROOT / "evidence" / "p_agent4_ca_consolidated_events_2026-12-02.json"
HANDOFF = ROOT / "evidence" / "p_agent4_p158_archive_handoff_2026-12-02.json"
OUT = ROOT / "evidence" / "p_agent4_ca_acquisition_group_resolution_2026-12-03.json"


def fy_norm(fy: str) -> str:
    return (fy or "").replace("-", "/")


def main():
    join = json.loads(JOIN.read_text())
    groups = join["acquisition_groups"]

    zeuton = defaultdict(list)
    with open(ZEUTON, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            zeuton[(r["symbol"], r["bs_year_label"])].append(
                {"action_type": r["action_type"], "value": r["value"],
                 "detail_raw": r["detail_raw"]})

    cons = json.loads(CONSOL.read_text())["events"]
    held = defaultdict(list)
    for kind in ("bonus_share", "rights_issue", "cash_dividend"):
        for e in cons.get(kind, []):
            held[(e["symbol"], fy_norm(e["fy"]))].append(
                {"kind": kind, "fy": e["fy"],
                 "news_headline": e.get("news_headline"),
                 "added_date": e.get("added_date"),
                 "source_sha256": e.get("source_sha256"),
                 "verification_status": e.get("verification_status")})

    hand = json.loads(HANDOFF.read_text())["documents"]
    ca_notices = defaultdict(list)
    for d in hand:
        if "corporate" in (d.get("document_class") or ""):
            ca_notices[d.get("symbol")].append(
                {"capture_id": d["capture_id"], "published_at": d.get("published_at"),
                 "sha256": d["sha256"]})

    results = {}
    counts = Counter()
    for key, g in groups.items():
        sym, bs_fy = g["symbol"], g["bs_fy"]
        zrows = zeuton.get((sym, bs_fy), [])
        hrows = held.get((sym, fy_norm(bs_fy)), [])
        notices = ca_notices.get(sym, [])
        if hrows:
            cls = "DECLARATION_HELD_EFFECTIVE_UNVERIFIED"
            missing = ("exchange/CDSC effective-date or ex-date notice for "
                       f"{sym} FY{bs_fy}; app declaration held but not "
                       "exchange-verified")
        elif zrows:
            cls = "DISCOVERY_ONLY_ACQUISITION_TARGET"
            types = sorted({z["action_type"] for z in zrows})
            missing = (f"original issuer notice or NEPSE/CDSC/SEBON/NRB "
                       f"document corroborating {','.join(types)} for {sym} "
                       f"FY{bs_fy}; zeuton rows are discovery-only")
        else:
            cls = "NO_EVIDENCE_HELD"
            missing = (f"any period-specific CA evidence for {sym} FY{bs_fy}; "
                       "absence unknown, not proven")
        counts[cls] += 1
        results[key] = {
            "symbol": sym, "bs_fy": bs_fy, "n_fields": g["n_fields"],
            "zeuton_discovery": zrows,
            "held_declarations": hrows,
            "held_ca_notices_for_symbol": notices,
            "classification": cls,
            "missing_artifact": missing,
        }
    OUT.write_text(json.dumps({
        "artifact": "p_agent4_ca_acquisition_group_resolution",
        "generated": "2026-12-03", "agent": 4, "task": "T04",
        "inputs": {"zeuton_join": JOIN.name, "zeuton_csv_sha256": "f7e69b6ae32ff15e168ca2742f6b88e4bb63c4de04bc37849446694c9e19b37e",
                   "consolidated_events": CONSOL.name, "archive_handoff": HANDOFF.name},
        "totals": {"groups": len(groups), "by_class": dict(counts)},
        "note": "zeuton = discovery/secondary only; declarations held are DECLARED_UNATTESTED; no ex-dates inferred",
        "admitted_records": 0,
        "groups": results,
    }, indent=1))
    print(json.dumps(dict(counts), indent=1))


if __name__ == "__main__":
    main()
