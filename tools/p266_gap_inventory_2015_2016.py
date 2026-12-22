#!/usr/bin/env python3
"""P266 — record-level gap inventory for 2015-2016 (owner directive P256).

Builds an EXACT record-level inventory of every known 2015-2016 exception
by aggregating committed evidence — nothing is estimated and no data is
recollected. Each row gets a unique gap_id and carries the full field set
required by the directive:

  gap_id, year, trade_date, symbol, permanent_identity, dataset_type,
  expected_value, actual_value, source_file, validation_status,
  reason_missing_or_disputed, required_evidence, recovery_method,
  owner, status, evidence_refs, admitted_records=0

Sources (all committed, read-only):
  - evidence/validation_2015_2026_2026-11-30.json      missing floorsheet dates
  - evidence/p198_session_exception_ledger_2026-12-01.csv  session exceptions
  - evidence/p157_ohlcv_coverage_2026-12-01.json      sessions missing all bars
  - evidence/p131_contract_exception_ledger_2026-11-30/exception_rows.csv
  - evidence/p240_reconciliation_register.csv + p226_ohlcv_reconciliation.csv
  - evidence/gap_key_floorsheet_presence_2026-11-29.csv
  - evidence/calendar_gap_final_adjudication_2026-11-29.json  phantom dates
  - evidence/p131_lifecycle_first_trade_sweep_2026-11-30/lifecycle_review_queue.csv
  - upstream special cases (PR #499/#500/#507/#525) as reference rows

Session-level gaps described by both p198 and p157 are merged into ONE gap
with both evidence refs — never double-counted.

Usage:
  python3 tools/p266_gap_inventory_2015_2016.py run
"""
import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
SCOPE_YEARS = ("2015", "2016")
STAMP = "2026-12-01"
OUT_CSV = EVID / f"p266_gap_inventory_2015_2016_{STAMP}.csv"
OUT_JSON = EVID / f"p266_gap_inventory_2015_2016_{STAMP}.json"

VALIDATION_JSON = EVID / "validation_2015_2026_2026-11-30.json"
P198_CSV = EVID / "p198_session_exception_ledger_2026-12-01.csv"
P157_JSON = EVID / "p157_ohlcv_coverage_2026-12-01.json"
CONTRACT_CSV = EVID / "p131_contract_exception_ledger_2026-11-30" / \
    "exception_rows.csv"
P240_CSV = EVID / "p240_reconciliation_register.csv"
P226_CSV = EVID / "p226_ohlcv_reconciliation.csv"
PRESENCE_CSV = EVID / "gap_key_floorsheet_presence_2026-11-29.csv"
CAL_JSON = EVID / "calendar_gap_final_adjudication_2026-11-29.json"
LIFE_CSV = EVID / "p131_lifecycle_first_trade_sweep_2026-11-30" / \
    "lifecycle_review_queue.csv"

OHLCV_CONFLICT_CLASSES = {
    "price_mismatch", "mixed_mismatch",
    "close_semantics_difference", "volume_mismatch",
}

# Directive agent coordination -> per-category default owner.
OWNER_BY_CATEGORY = {
    "FS_DATE_MISSING": "gemini",
    "SESSION_NO_BARS": "gemini",
    "SESSION_CALENDAR_CONFLICT": "chatgpt",
    "CONTRACT_ROW_EXCEPTION": "devin",
    "OHLCV_RECONCILIATION_CONFLICT": "devin",
    "FLOORSHEET_PRESENCE_GAP": "gemini",
    "CALENDAR_PHANTOM_DATE": "chatgpt",
    "LIFECYCLE_REVIEW": "chatgpt",
    "SPECIAL_CASE_REFERENCE": "chatgpt",
}

RECOVERY_BY_CATEGORY = {
    "FS_DATE_MISSING":
        "priority: local archives -> repo mirrors -> captured responses -> "
        "public permitted providers -> independent secondary evidence",
    "SESSION_NO_BARS":
        "search alternate OHLCV providers for the session; if none, "
        "document as unrecoverable missing session",
    "SESSION_CALENDAR_CONFLICT":
        "adjudicate with NEPSE calendar/holiday evidence; canonical write "
        "requires authorization",
    "CONTRACT_ROW_EXCEPTION":
        "re-fetch or re-validate the source floorsheet row; preserve raw "
        "bytes; quarantine unresolved rows",
    "OHLCV_RECONCILIATION_CONFLICT":
        "field-level adjudication vs official controls; check CA "
        "adjustment semantics before declaring defect",
    "FLOORSHEET_PRESENCE_GAP":
        "determine no-trade vs missing evidence via alternate floorsheet "
        "sources; preserve unresolved as gap",
    "CALENDAR_PHANTOM_DATE":
        "confirm phantom classification; exclude from canonical calendar",
    "LIFECYCLE_REVIEW":
        "obtain contemporaneous NEPSE listing/commencement evidence",
    "SPECIAL_CASE_REFERENCE":
        "tracked in upstream PR evidence packages; adjudicate there",
}

FIELDS = [
    "gap_id", "category", "year", "trade_date", "symbol",
    "permanent_identity", "dataset_type", "expected_value", "actual_value",
    "source_file", "validation_status", "reason_missing_or_disputed",
    "required_evidence", "recovery_method", "owner", "status",
    "evidence_refs", "admitted_records",
]


def _in_scope(date_str: str) -> bool:
    return bool(date_str) and date_str[:4] in SCOPE_YEARS


def _row(gap_id, category, trade_date, symbol="", identity="",
         dataset="", expected="", actual="", source_file="",
         status="UNRESOLVED", reason="", required="",
         refs=None):
    return {
        "gap_id": gap_id, "category": category,
        "year": trade_date[:4] if trade_date else "",
        "trade_date": trade_date, "symbol": symbol,
        "permanent_identity": identity, "dataset_type": dataset,
        "expected_value": expected, "actual_value": actual,
        "source_file": source_file, "validation_status": status,
        "reason_missing_or_disputed": reason,
        "required_evidence": required,
        "recovery_method": RECOVERY_BY_CATEGORY[category],
        "owner": OWNER_BY_CATEGORY[category],
        "status": "UNRESOLVED",
        "evidence_refs": "|".join(refs or []),
        "admitted_records": 0,
    }


def collect(rows: list[dict]) -> dict:
    """Aggregate all committed 2015-2016 exception evidence into gap rows."""
    added = Counter()

    def add(r):
        rows.append(r)
        added[r["category"]] += 1

    # 1. Missing floorsheet dates for verified-open sessions.
    val = json.loads(VALIDATION_JSON.read_text())
    fs_missing = [d for d in val["floorsheet"].get("missing_dates", [])
                  if _in_scope(d)]
    for d in fs_missing:
        add(_row(f"P266-FS-{d}", "FS_DATE_MISSING", d,
                 dataset="floorsheet_transactions",
                 expected="floorsheet file for verified-open session",
                 actual="0 files across all staged sources "
                        "(kaggle/rajeevpaudel/hf/yonepse/mazinod13/samir/"
                        "chukul/nepalstock/wayback)",
                 source_file="evidence/validation_2015_2026_2026-11-30.json",
                 status="MISSING_ALL_SOURCES",
                 reason="verified open session; OHLCV bars exist but zero "
                        "transaction tape in every staged source",
                 required="NEPSE official floorsheet or independent "
                          "transaction tape for the date",
                 refs=[VALIDATION_JSON.name]))

    # 2. Session exceptions (p198) merged with p157 missing-bars list.
    p157_missing = set()
    if P157_JSON.is_file():
        p157 = json.loads(P157_JSON.read_text())
        p157_missing = {d for d in p157.get("sessions_missing_all_bars", [])
                        if _in_scope(d)}
    p198_rows = []
    if P198_CSV.is_file():
        with P198_CSV.open(newline="") as fh:
            p198_rows = [r for r in csv.DictReader(fh)
                         if _in_scope(r.get("date", ""))]
    no_bars_dates = set()
    for r in p198_rows:
        d, exc, st = r["date"], r["exception"], r["status"]
        if exc == "open_session_no_bars":
            no_bars_dates.add(d)
            refs = [P198_CSV.name]
            if d in p157_missing:
                refs.append(P157_JSON.name)
            add(_row(f"P266-SES-{d}", "SESSION_NO_BARS", d,
                     dataset="ohlcv_bars",
                     expected="OHLCV bars for verified-open session",
                     actual="0 bars across all OHLCV sources",
                     source_file=P198_CSV.name, status=st,
                     reason="calendar-verified open session with no bars "
                            "in any staged source",
                     required="alternate OHLCV provider coverage or "
                              "official NEPSE daily data for the session",
                     refs=refs))
        else:
            add(_row(f"P266-SEC-{d}", "SESSION_CALENDAR_CONFLICT", d,
                     dataset="trading_calendar+floorsheet",
                     expected="consistent calendar vs floorsheet evidence",
                     actual=f"{exc} ({st})",
                     source_file=P198_CSV.name, status=st,
                     reason="floorsheet/session evidence conflicts with "
                            "calendar classification",
                     required="NEPSE holiday-calendar or exchange notice "
                              "for the date",
                     refs=[P198_CSV.name]))
    # p157 dates not already covered by p198 (defensive; currently none).
    for d in sorted(p157_missing - no_bars_dates):
        add(_row(f"P266-SES-{d}", "SESSION_NO_BARS", d,
                 dataset="ohlcv_bars",
                 expected="OHLCV bars for verified-open session",
                 actual="0 bars across all OHLCV sources",
                 source_file=P157_JSON.name,
                 status="HOLD_MISSING_EVIDENCE",
                 reason="session missing all bars (p157 coverage audit)",
                 required="alternate OHLCV provider coverage",
                 refs=[P157_JSON.name]))

    # 3. Contract-level exception rows (record-level).
    if CONTRACT_CSV.is_file():
        with CONTRACT_CSV.open(newline="") as fh:
            for r in csv.DictReader(fh):
                d = r.get("trade_date", "")
                if not _in_scope(d):
                    continue
                cid = r.get("contract_id", "")
                add(_row(
                    f"P266-CON-{d}-{cid or r.get('row_number','')}",
                    "CONTRACT_ROW_EXCEPTION", d,
                    symbol=r.get("symbol", ""),
                    dataset="floorsheet_contracts",
                    expected=(f"amount={r.get('expected_amount')} "
                              f"(qty {r.get('qty')} x rate {r.get('rate')})"
                              if r.get("exception") ==
                              "AMOUNT_ARITHMETIC_MISMATCH"
                              else f"unique contract_id {cid}"),
                    actual=(f"amount={r.get('amount')} diff="
                            f"{r.get('amount_diff')}"
                            if r.get("exception") ==
                            "AMOUNT_ARITHMETIC_MISMATCH"
                            else f"{r.get('exception')} at row "
                                 f"{r.get('row_number')}"),
                    source_file=r.get("file_path", ""),
                    status="QUARANTINED_EXCEPTION",
                    reason=f"{r.get('exception')} in {r.get('file_path')} "
                           f"row {r.get('row_number')}",
                    required="source-row revalidation or official "
                             "floorsheet correction",
                    refs=[CONTRACT_CSV.name]))

    # 4. OHLCV reconciliation conflicts (p240 register + p226 fields).
    p226_fields = {}
    if P226_CSV.is_file():
        with P226_CSV.open(newline="") as fh:
            for r in csv.DictReader(fh):
                if _in_scope(r.get("date", "")):
                    p226_fields[(r["symbol"], r["date"])] = \
                        r.get("mismatch_fields", "")
    if P240_CSV.is_file():
        with P240_CSV.open(newline="") as fh:
            for r in csv.DictReader(fh):
                d = r.get("date", "")
                if not _in_scope(d) or r.get("class") not in \
                        OHLCV_CONFLICT_CLASSES:
                    continue
                sym = r.get("symbol", "")
                add(_row(
                    f"P266-OHV-{d}-{sym}",
                    "OHLCV_RECONCILIATION_CONFLICT", d, symbol=sym,
                    dataset="ohlcv_bars",
                    expected="reconstructed_v2 == official control",
                    actual=f"class={r.get('class')} fields="
                           f"{p226_fields.get((sym, d), r.get('fields',''))}",
                    source_file=P240_CSV.name,
                    status="CONFLICT_REVIEW",
                    reason="reconstruction vs official-control "
                           f"{r.get('class')} on {r.get('fields','')}",
                    required="official NEPSE daily summary control or "
                             "CA-adjustment adjudication",
                    refs=[P240_CSV.name, P226_CSV.name]))

    # 5. Floorsheet presence gaps.
    if PRESENCE_CSV.is_file():
        with PRESENCE_CSV.open(newline="") as fh:
            for r in csv.DictReader(fh):
                d = r.get("trade_date", "")
                if not _in_scope(d):
                    continue
                sym = r.get("symbol", "")
                add(_row(
                    f"P266-FSP-{d}-{sym}",
                    "FLOORSHEET_PRESENCE_GAP", d, symbol=sym,
                    dataset="floorsheet_presence",
                    expected="floorsheet transaction presence determined",
                    actual=r.get("floorsheet_presence_class", ""),
                    source_file=PRESENCE_CSV.name,
                    status=r.get("adjudication", "UNRESOLVED"),
                    reason="OHLCV gap key lacks floorsheet coverage; "
                           "no-trade vs missing evidence unresolved",
                    required="alternate floorsheet source for "
                             f"{sym} on {d}",
                    refs=[PRESENCE_CSV.name]))

    # 6. Phantom chukul dates (2015 subset of calendar adjudication).
    if CAL_JSON.is_file():
        cal = json.loads(CAL_JSON.read_text())
        for d, info in sorted(
                cal.get("phantom_chukul_dates", {}).items()):
            if not _in_scope(d):
                continue
            add(_row(f"P266-CAL-{d}", "CALENDAR_PHANTOM_DATE", d,
                     dataset="ohlcv_bars",
                     expected="no bars (non-session date)",
                     actual=f"chukul phantom bars "
                            f"({info.get('chukul_rows')} rows, dup_of="
                            f"{info.get('duplicate_of')})",
                     source_file=CAL_JSON.name,
                     status="PHANTOM_CONFIRMED_REVIEW",
                     reason="chukul publishes bars on a non-session date; "
                            "must be excluded from canonical data",
                     required="confirmation against NEPSE calendar; "
                              "ingest filter already documented",
                     refs=[CAL_JSON.name]))

    # 7. Lifecycle review queue rows touching 2015-2016.
    if LIFE_CSV.is_file():
        date_fields = ("earliest_observed_positive_volume_date",
                       "exchange_reported_trading_start_date",
                       "lifecycle_valid_from", "official_listing_date")
        with LIFE_CSV.open(newline="") as fh:
            for r in csv.DictReader(fh):
                hit = any(_in_scope(r.get(f, "")) for f in date_fields)
                if not hit:
                    # earlier independent observations may hold 2015-16 dates
                    for v in (r.get("earlier_independent_observations", "")
                              + r.get("earlier_unresolved_observations", "")
                              ).replace("{", "").replace("}", "").split(","):
                        if any(y in v for y in ('"2015', '"2016')):
                            hit = True
                            break
                if not hit:
                    continue
                sym = r.get("symbol", "")
                add(_row(f"P266-LIFE-{sym}", "LIFECYCLE_REVIEW", "",
                         symbol=sym,
                         dataset="security_lifecycle",
                         expected="verified first-trade / lifecycle start",
                         actual=f"proposed={r.get('proposed_first_executed_trade_date','')} "
                                f"observed={r.get('earliest_observed_positive_volume_date','')} "
                                f"reported={r.get('exchange_reported_trading_start_date','')}",
                         source_file=LIFE_CSV.name,
                         status=r.get("coverage_era", "REVIEW"),
                         reason="; ".join(x for x in
                                         r.get("review_reasons", "").split("|")
                                         if x),
                         required="contemporaneous NEPSE listing / "
                                  "trading-commencement evidence",
                         refs=[LIFE_CSV.name]))

    # 8. Upstream special cases (reference rows; evidence in upstream PRs).
    specials = [
        ("P266-SPC-2016-04-05-SKDBL", "2016-04-05", "SKDBL",
         "invalid OHLC + security identity question",
         "upstream PR #499 (open) — pinned rearchive candidate",
         "adjudicate OHLC validity and SKDBL->SAPDBL identity boundary"),
        ("P266-SPC-2016-09-03", "2016-09-03", "",
         "calendar date-label conflict (Sat schedule vs floorsheet)",
         "upstream PRs #497 (merged) / #500 (open)",
         "independent review verdict CONFIRM_PROPOSED_CLOSED; "
         "canonical write needs authorization"),
        ("P266-SPC-2016-09-04", "2016-09-04", "",
         "floorsheet contract-count shortfall (8972 unique vs 9082 "
         "reported; 110-contract difference)",
         "upstream PRs #500/#525 (open) — staged-archive evidence package",
         "recover original contract rows or document unrecoverable"),
    ]
    for gid, d, sym, what, src, req in specials:
        add(_row(gid, "SPECIAL_CASE_REFERENCE", d, symbol=sym,
                 dataset="mixed", expected="resolved special case",
                 actual=what, source_file=src,
                 status="UPSTREAM_EVIDENCE_PENDING_REVIEW",
                 reason=what, required=req, refs=[src]))

    return {"rows": rows, "added": added}


def cmd_run(args) -> int:
    rows: list[dict] = []
    result = collect(rows)
    # stable deterministic ordering
    rows.sort(key=lambda r: (r["category"], r["trade_date"],
                             r["symbol"], r["gap_id"]))
    counts = Counter(r["category"] for r in rows)
    years = Counter(r["year"] for r in rows if r["year"])

    with OUT_CSV.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow(r)

    summary = {
        "admitted_records": 0,
        "artifact": "p266_gap_inventory_2015_2016",
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat(timespec="seconds"),
        "scope": "2015-01-01..2016-12-31",
        "total_gap_rows": len(rows),
        "by_category": dict(sorted(counts.items())),
        "by_year": dict(sorted(years.items())),
        "sources": [p.name for p in (
            VALIDATION_JSON, P198_CSV, P157_JSON, CONTRACT_CSV,
            P240_CSV, P226_CSV, PRESENCE_CSV, CAL_JSON, LIFE_CSV)],
        "note": "record-level inventory of committed exception evidence; "
                "no recollection, no estimates, admitted_records=0",
    }
    OUT_JSON.write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    print(f"wrote {_rel(OUT_CSV)} ({len(rows)} rows) and {_rel(OUT_JSON)}")
    for k, v in sorted(counts.items()):
        print(f"  {k}: {v}")
    return 0


def _rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(p)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run")
    pr.set_defaults(fn=cmd_run)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
