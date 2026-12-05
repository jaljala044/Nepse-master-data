#!/usr/bin/env python3
"""T03 — market-wide void candidate adjudication.

Adjudicates the outstanding market-wide void candidates identified by
Agent-6's chart-gap reconciliation (NABIL/ADBL) plus thin-session
neighbors. For each date: confirmed trading/non-trading status,
available source evidence, missing datasets, recovery possibilities
and remaining restrictions. Existing floorsheet recovery evidence is
reused — no new downloads.

Research-only: admitted_records=0.
"""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P296 = ROOT / "evidence" / "p296_chronology_ohlcv"
CAL = ROOT / "calendar" / "trading_calendar.csv"
P315 = ROOT / "evidence"
OUT = ROOT / "evidence" / \
    "t03_market_wide_void_adjudication_2026-12-06.json"

VOID_DATES = [
    "2015-02-18", "2015-12-06", "2015-12-27",
    "2018-11-06", "2018-11-11", "2018-11-12", "2018-11-13",
    "2018-12-05", "2021-03-07",
]
THIN_DATES = ["2015-04-22", "2015-06-07", "2019-09-25"]


def sha256(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def cal_status(day):
    with open(CAL, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("date") or "")[:10] == day:
                return {"status": r["status"],
                        "source_id": r["source_id"],
                        "notes": (r.get("notes") or "")[:220]}
    return {"status": "ABSENT"}


def p296_stats(day):
    p = P296 / f"{day}.csv"
    if not p.exists():
        return None
    rows = list(csv.DictReader(p.read_text().splitlines()))
    chron = sorted({r.get("chronology", "") for r in rows})
    oc = sorted({r.get("oc_status", "") for r in rows})
    src = sorted({r.get("source", "") for r in rows})
    return {"file": f"evidence/p296_chronology_ohlcv/{day}.csv",
            "sha256": sha256(p), "symbol_rows": len(rows),
            "chronology": chron, "oc_status": oc, "source": src}


def p315_session(day):
    """floorsheet_recon / srijan symbol counts from p315 inventory."""
    inv = P315 / "p315_missing_session_inventory_2026-12-01.json"
    if not inv.exists():
        return None
    d = json.loads(inv.read_text())
    for s in d.get("sessions", []):
        if s["trade_date"] == day:
            return s
    return None


def p315_candidates(day):
    """Count + group-support summary of recovery candidates."""
    out = {"records": 0, "groups": {}, "single_source_only": True}
    for f in sorted(P315.glob("p315_recovery_candidates_*.json")):
        try:
            d = json.loads(f.read_text())
        except Exception:  # noqa: BLE001
            continue
        cands = [c for c in d.get("candidates", [])
                 if c.get("trade_date") == day]
        if not cands:
            continue
        out["records"] += len(cands)
        out["artifact"] = f.name
        for c in cands:
            for fv in c.get("fields", {}).values():
                for g in fv.get("supporting_groups", []):
                    out["groups"][g] = out["groups"].get(g, 0) + 1
                if fv.get("status") != "UNRESOLVED_SINGLE_SOURCE":
                    out["single_source_only"] = False
    return out if out["records"] else None


def adjudicate(day, thin=False):
    cal = cal_status(day)
    p296 = p296_stats(day)
    s315 = p315_session(day)
    cand = p315_candidates(day)

    index_open = cal.get("status") == "verified_open"
    tape_rows = p296["symbol_rows"] if p296 else 0
    recon = (s315 or {}).get("floorsheet_recon_symbols")
    srijan = (s315 or {}).get("srijan_symbols")

    if index_open and (tape_rows or recon):
        trading = "TRADING_CONFIRMED_INDEX_PLUS_FLOORSHEET_TAPE"
    elif index_open:
        trading = "TRADING_CONFIRMED_INDEX_ONLY_NO_INDEPENDENT_TAPE"
    else:
        trading = "UNRESOLVED"

    missing = ["canonical OHLCV bars (all bar partitions: chukul=0, "
               "agent6 chukul_historydata recovery=0 rows on date)"]
    if not tape_rows:
        missing.append("floorsheet chronology reconstruction rows")
    if day == "2018-11-11":
        missing.append("independent floorsheet transaction tape "
                       "(floorsheet_recon=0; kaggle scrape gap suspected)")

    recovery = []
    if p296:
        recovery.append(
            f"p296 chronology rows ({tape_rows} symbols) — "
            "FILE_ORDER_ONLY/HOLD_UNRESOLVED_ORDER, research-only")
    if cand:
        recovery.append(
            f"p315 consensus candidates ({cand['records']} records, "
            f"groups={cand['groups']}) — admitted_records=0")
    recovery.append("Agent-5 broker archive (p333-p340) window ends "
                    "2026-04-29 — does not cover this date")
    recovery.append("official NEPSE history API ~12-month retention — "
                    "unreachable for this date")

    restrictions = ["HOLD_MISSING_EVIDENCE",
                    "single-lineage (srijan/chukul/zeuton/ibliss/"
                    "menace/sharehub) bars never certify",
                    "admitted_records=0"]
    if day == "2018-11-11":
        restrictions.append(
            "UNRESOLVED_SINGLE_SOURCE only — no independent "
            "corroboration; phantom-bar risk not excludable")

    return {
        "date": day,
        "session_class": "THIN_SESSION" if thin
        else "MARKET_WIDE_VOID_CANDIDATE",
        "trading_status": trading,
        "calendar": cal,
        "available_source_evidence": {
            "hf_index": cal.get("notes"),
            "p315_session": s315,
            "p296_chronology": p296,
            "p315_recovery_candidates": cand,
        },
        "missing_datasets": missing,
        "recovery_possibilities": recovery,
        "remaining_restrictions": restrictions,
        "agent6_chart_gap_classification":
            "MARKET_WIDE_VOID_CALENDAR_DISCREPANCY_CANDIDATE"
            if not thin else "THIN_SESSION_MARKET_WIDE_DATA_VOID",
    }


def main():
    rows = [adjudicate(d) for d in VOID_DATES]
    rows += [adjudicate(d, thin=True) for d in THIN_DATES]
    confirmed = sum(1 for r in rows
                    if r["trading_status"].startswith("TRADING_CONFIRMED"))
    artifact = {
        "artifact": "t03_market_wide_void_adjudication",
        "generated": "2026-12-06",
        "agent": 1,
        "admitted_records": 0,
        "scope": ("10 outstanding market-wide void candidates from "
                  "Agent-6 agent6_chart_gap_reconciliation_2026-12-04 "
                  "(9 unique voids) + 3 thin-session neighbors; "
                  "2019-09-25 thin-session included for completeness"),
        "denominators": {
            "void_candidates": len(VOID_DATES),
            "thin_sessions": len(THIN_DATES),
            "total_dates": len(rows),
            "trading_confirmed": confirmed,
            "unresolved": len(rows) - confirmed,
        },
        "key_findings": [
            "ALL dates are calendar verified_open via HF index "
            "(exchange-published index fixing, turnover=True) — "
            "market-level trading confirmed; no date is a proven "
            "exchange holiday",
            "canonical OHLCV bars absent in EVERY bar partition; "
            "Agent-6 chukul_historydata recovery (26,999 bars) "
            "contains 0 rows on any void date — void persists",
            "p296 floorsheet chronology reconstruction exists for "
            "11 of 12 dates (FILE_ORDER_ONLY/HOLD_UNRESOLVED_ORDER "
            "— research-only, chronology unresolved)",
            "2018-11-11 is the weakest date: floorsheet_recon=0, "
            "no p296 file, all 124 p315 candidates "
            "UNRESOLVED_SINGLE_SOURCE G_SRIJAN — phantom-bar risk "
            "not excludable; kaggle floorsheet scrape gap suspected",
            "2015-02-18/2015-12-27 previously adjudicated NOT voids "
            "at market level (t13) — floorsheet tape exists; "
            "canonical bars still missing",
        ],
        "dates": rows,
        "agent_coordination": {
            "agent5": "p333-p340 broker archive window ends "
                      "2026-04-29 — no coverage of these dates; "
                      "no action expected",
            "agent6": "chart-gap reconciliation consumed; their "
                      "recovered bars confirmed 0 on void dates; "
                      "54 unresolved instrument keys routed to "
                      "Agent-1 (see t04 identity register)",
        },
        "preserved": ["admitted_records=0", "no calendar mutation "
                      "for unresolved dates", "single-lineage bars "
                      "never certify"],
        "financial": {"external_expenditure_usd": 0},
    }
    OUT.write_text(json.dumps(artifact, indent=1) + "\n")
    print("wrote", OUT)
    for r in rows:
        print(r["date"], r["session_class"][:4],
              r["trading_status"][:40],
              "p296=", (r["available_source_evidence"]
                        ["p296_chronology"] or {}).get("symbol_rows"))


if __name__ == "__main__":
    main()
