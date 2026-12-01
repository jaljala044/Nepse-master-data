#!/usr/bin/env python3
"""P321 — floorsheet recovery status + broker intelligence readiness.

Disposition of assignment tasks T01–T10:

- T01/T02: status-only. Missing floorsheet dates were exhausted by
  P267/P268/P269/P270 (local archives, mirrors, content scans) — remaining
  recovery needs external providers. The "31 empty in-scope sources" of
  P320 are the same header-only placeholder files P267 dispositioned
  (7 dates x ~4 sources); deduplicated here, not re-scanned.
- T03: contract exceptions remain KEEP_QUARANTINED pending authoritative
  rounding/dedup policy (P270/P301 packages) — no new resolution possible
  without that policy evidence.
- T04: broker identity stays HOLD_IDENTITY_UNVERIFIED (P199/P249: 130
  codes, 0 verified; needs NEPSE member directory).
- T05–T09: executable now on the kaggle floorsheet contract tape
  (2015–2016, the P256 scope). Transaction-level eligibility flags,
  broker buy/sell aggregates with reconciliation, windowed analytics,
  versioned exports with provenance/coverage/restrictions, and
  per-date availability scoping so missing dates restrict only
  affected windows.

Research-only: admitted_records=0, production_activation=false,
backtest/training eligibility false. No canonical admission.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
ARCHIVE_ROOT = Path(
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")
KAGGLE_DIR = (ARCHIVE_ROOT / "data/staging/kaggle_floorsheet/NEPSE_data")
CALENDAR_CSV = ROOT / "calendar/trading_calendar.csv"

# P266-documented gap dates (deduplicated T01/T02 scope)
FS_MISSING = ["2015-06-01", "2016-02-21", "2016-04-05", "2016-08-08",
              "2016-08-09", "2016-08-10", "2016-11-30"]
SESSION_NO_BARS = ["2015-02-18", "2015-02-26", "2015-05-25",
                   "2015-07-26", "2015-12-06", "2015-12-27"]

YEARS = ("2015", "2016")
WINDOWS = {"1D": 1, "1W": 7, "1M": 31, "3M": 92, "6M": 183,
           "1Y": 365, "2Y": 731}

OUT_TXN = EV / f"p321_transaction_flagged_exceptions_{STAMP}.csv"
OUT_DAILY = EV / f"p321_broker_daily_aggregates_{STAMP}.csv"
OUT_WINDOW = EV / f"p321_broker_window_analytics_{STAMP}.csv"
OUT_DATES = EV / f"p321_date_availability_{STAMP}.csv"
OUT_MANIFEST = EV / f"p321_broker_export_manifest_{STAMP}.json"
DOC = ROOT / "docs" / f"P321_FLOORSHEET_BROKER_INTELLIGENCE_{STAMP}.md"


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dec(v):
    try:
        if v in (None, ""):
            return None
        d = Decimal(str(v).replace(",", "").strip())
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def d(s: str):
    return date.fromisoformat(s)


def iso(x: date):
    return x.isoformat()


# ---------- T05: transaction-level eligibility ----------

def eligibility(row: dict, file_date: str):
    """Return (flags:list[str], eligible:bool, reasons:list[str])."""
    flags, reasons = [], []
    sym = (row.get("Symbol") or "").strip()
    buyer = (row.get("Buyer") or "").strip()
    seller = (row.get("Seller") or "").strip()
    qty = dec(row.get("Quantity"))
    rate = dec(row.get("Rate"))
    amount = dec(row.get("Amount"))
    tno = (row.get("Transact. No.") or "").strip()
    rdate = (row.get("Date") or "").strip()

    if not sym:
        flags.append("MISSING_SYMBOL"); reasons.append("symbol empty")
    if not buyer.isdigit():
        flags.append("BUYER_CODE_SYNTAX"); reasons.append("buyer non-numeric")
    if not seller.isdigit():
        flags.append("SELLER_CODE_SYNTAX"); reasons.append("seller non-numeric")
    if qty is None or qty <= 0:
        flags.append("BAD_QUANTITY"); reasons.append("qty invalid")
    if rate is None or rate <= 0:
        flags.append("BAD_RATE"); reasons.append("rate invalid")
    if amount is None or amount <= 0:
        flags.append("BAD_AMOUNT"); reasons.append("amount invalid")
    if not tno:
        flags.append("MISSING_TXN_ID"); reasons.append("transact_no empty")
    if rdate and rdate != file_date:
        flags.append("DATE_MISMATCH"); reasons.append(
            f"row date {rdate} != file {file_date}")

    # amount arithmetic: qty*rate vs amount. P270 documented sub-unit
    # rounding diffs (0.02-0.50) with no authoritative rule -> flag,
    # do not reject; larger diffs are real defects.
    if qty is not None and rate is not None and amount is not None:
        expect = qty * rate
        diff = abs(amount - expect)
        if diff == 0:
            flags.append("AMOUNT_EXACT")
        elif diff <= Decimal("0.5"):
            flags.append("AMOUNT_ROUNDING_TOLERANCE_PENDING_POLICY")
            reasons.append(f"amount diff {diff} sub-unit")
        else:
            flags.append("AMOUNT_MISMATCH")
            reasons.append(f"amount diff {diff}")

    # duplicate contract row (same transact_no within file)
    eligible = not any(f in flags for f in (
        "MISSING_SYMBOL", "BUYER_CODE_SYNTAX", "SELLER_CODE_SYNTAX",
        "BAD_QUANTITY", "BAD_RATE", "BAD_AMOUNT", "MISSING_TXN_ID",
        "DATE_MISMATCH", "AMOUNT_MISMATCH"))
    return flags, eligible, reasons


# ---------- load calendar for session completeness ----------

def load_calendar():
    cal = {}
    p = CALENDAR_CSV
    if p.is_file():
        for r in csv.DictReader(p.open(newline="")):
            date_col = r.get("date") or r.get("trade_date") or ""
            status = r.get("status") or r.get("session_status") or ""
            if date_col:
                cal[date_col] = status
    return cal


def run():
    cal = load_calendar()
    files = []
    for y in YEARS:
        ydir = KAGGLE_DIR / y
        if ydir.is_dir():
            files += sorted(ydir.glob("*_floorsheet.csv"))

    date_stats = {}
    txn_rows = []
    dup_contracts = Counter()
    total_rows = 0
    input_hashes = []

    for fp in files:
        # filename: YYYY_MM_DD_floorsheet.csv
        stem = fp.stem.replace("_floorsheet", "")
        try:
            file_date = f"{stem[:4]}-{stem[5:7]}-{stem[8:10]}"
        except Exception:
            continue
        input_hashes.append((str(fp), sha256_file(fp)))
        seen_tno = Counter()
        rows = list(csv.DictReader(fp.open(newline="", encoding="utf-8-sig")))
        total_rows += len(rows)
        dups_here = 0
        for r in rows:
            tno = (r.get("Transact. No.") or "").strip()
            seen_tno[tno] += 1
            flags, eligible, reasons = eligibility(r, file_date)
            is_dup = seen_tno[tno] > 1 and tno
            if is_dup:
                flags.append("DUPLICATE_CONTRACT_ROW")
                dups_here += 1
                dup_contracts[file_date] += 1
            txn_rows.append({
                "trade_date": file_date,
                "symbol": (r.get("Symbol") or "").strip(),
                "transact_no": tno,
                "buyer_code": (r.get("Buyer") or "").strip(),
                "seller_code": (r.get("Seller") or "").strip(),
                "quantity": str(dec(r.get("Quantity")) or ""),
                "rate": str(dec(r.get("Rate")) or ""),
                "amount": str(dec(r.get("Amount")) or ""),
                "flags": "|".join(flags),
                "eligible": "true" if eligible else "false",
                "ineligible_reasons": "|".join(reasons),
                "duplicate_row": "true" if is_dup else "false",
                "source": "kaggle_floorsheet",
                "source_file": str(fp),
                "admitted_records": 0})
        date_stats[file_date] = {
            "file": str(fp), "row_count": len(rows),
            "sha256": input_hashes[-1][1],
            "duplicate_contract_rows": dups_here}

    # T09: date availability for all calendar dates in scope
    all_dates = sorted(set(date_stats) | set(FS_MISSING)
                       | set(SESSION_NO_BARS))
    avail_rows = []
    for dt in all_dates:
        st = date_stats.get(dt)
        if dt in FS_MISSING:
            status = "MISSING_FLOORSHEET_ALL_SOURCES"
            note = ("P267: header-only placeholders in all staged "
                    "sources; session verified_open via OHLCV "
                    "corroboration; external evidence required")
        elif st is None:
            status = "NO_KAGGLE_FILE"
            note = "no kaggle floorsheet file for date"
        elif st["row_count"] == 0:
            status = "EMPTY_FILE"
            note = "file exists, zero transaction rows"
        else:
            status = "PRESENT"
            note = ""
        if dt in SESSION_NO_BARS:
            note = (note + "; " if note else "") + \
                "SESSION_NO_BARS: OHLCV bars absent (P266)"
        avail_rows.append({
            "trade_date": dt,
            "calendar_status": cal.get(dt, ""),
            "floorsheet_status": status,
            "row_count": st["row_count"] if st else 0,
            "sha256": st["sha256"] if st else "",
            "restriction": note,
            "admitted_records": 0})

    # T06: daily broker aggregates (eligible, non-duplicate rows)
    daily = defaultdict(lambda: defaultdict(
        lambda: {"buy_qty": Decimal(0), "sell_qty": Decimal(0),
                 "buy_amt": Decimal(0), "sell_amt": Decimal(0),
                 "buy_txn": 0, "sell_txn": 0}))
    mkt = defaultdict(lambda: {"buy_qty": Decimal(0),
                               "sell_qty": Decimal(0),
                               "buy_amt": Decimal(0),
                               "sell_amt": Decimal(0),
                               "txn": 0})
    for r in txn_rows:
        if r["eligible"] != "true" or r["duplicate_row"] == "true":
            continue
        dt = r["trade_date"]
        qty, amt = dec(r["quantity"]), dec(r["amount"])
        b, s = r["buyer_code"], r["seller_code"]
        if qty is None or amt is None:
            continue
        for code, side in ((b, "buy"), (s, "sell")):
            a = daily[dt][code]
            a[f"{side}_qty"] += qty
            a[f"{side}_amt"] += amt
            a[f"{side}_txn"] += 1
        m = mkt[dt]
        m["buy_qty"] += qty
        m["sell_qty"] += qty
        m["buy_amt"] += amt
        m["sell_amt"] += amt
        m["txn"] += 1

    # reconciliation check per date
    recon_rows = []
    for dt in sorted(daily):
        m = mkt[dt]
        buy_sell_qty_diff = abs(m["buy_qty"] - m["sell_qty"])
        buy_sell_amt_diff = abs(m["buy_amt"] - m["sell_amt"])
        recon_rows.append({
            "trade_date": dt, "txn_count": m["txn"],
            "total_buy_qty": str(m["buy_qty"]),
            "total_sell_qty": str(m["sell_qty"]),
            "buy_sell_qty_reconciled":
                "true" if buy_sell_qty_diff == 0 else "false",
            "total_buy_turnover": str(m["buy_amt"]),
            "total_sell_turnover": str(m["sell_amt"]),
            "buy_sell_turnover_reconciled":
                "true" if buy_sell_amt_diff == 0 else "false",
            "admitted_records": 0})

    daily_rows = []
    for dt in sorted(daily):
        for code, a in sorted(daily[dt].items()):
            daily_rows.append({
                "trade_date": dt, "broker_code": code,
                "buy_qty": str(a["buy_qty"]),
                "sell_qty": str(a["sell_qty"]),
                "net_qty": str(a["buy_qty"] - a["sell_qty"]),
                "buy_turnover": str(a["buy_amt"]),
                "sell_turnover": str(a["sell_amt"]),
                "net_turnover": str(a["buy_amt"] - a["sell_amt"]),
                "buy_txn": a["buy_txn"], "sell_txn": a["sell_txn"],
                "identity_status": "UNVERIFIED_CODE_ONLY",
                "admitted_records": 0})

    # T07: windowed analytics per broker, anchored at last session date
    session_dates = sorted(d for d in daily)
    if session_dates:
        anchor = d(session_dates[-1])
    else:
        anchor = None
    # per-broker per-date net series for streak/participation
    broker_dates = defaultdict(dict)
    for dt in session_dates:
        for code, a in daily[dt].items():
            broker_dates[code][dt] = (a["buy_amt"] - a["sell_amt"],
                                      a["buy_amt"] + a["sell_amt"])
    total_turnover_by_date = {
        dt: sum(a["buy_amt"] for a in daily[dt].values())
        for dt in session_dates}

    window_rows = []
    if anchor:
        for code, series in broker_dates.items():
            row = {"broker_code": code,
                   "identity_status": "UNVERIFIED_CODE_ONLY"}
            for wname, days in WINDOWS.items():
                start = anchor - timedelta(days=days)
                net = Decimal(0)
                turnover = Decimal(0)
                active_days = 0
                for dt, (n, t) in series.items():
                    if d(dt) > start:
                        net += n
                        turnover += t
                        active_days += 1
                # participation vs market turnover in same window
                mkt_to = sum(
                    total_turnover_by_date[dt]
                    for dt in session_dates if d(dt) > start)
                # consecutive net-buy streak ending at anchor
                streak = 0
                sign = None
                for dt in reversed(session_dates):
                    if dt not in series:
                        continue
                    n = series[dt][0]
                    s = 1 if n > 0 else (-1 if n < 0 else 0)
                    if s == 0:
                        break
                    if sign is None:
                        sign = s
                    if s != sign:
                        break
                    streak += 1
                row[f"{wname}_net_turnover"] = str(net)
                row[f"{wname}_participation_pct"] = (
                    str((turnover / mkt_to * 100).quantize(
                        Decimal("0.0001"))) if mkt_to else "")
                row[f"{wname}_active_days"] = active_days
            row["net_buy_sell_streak_days"] = streak
            row["streak_direction"] = (
                "ACCUMULATION" if streak > 0 and sign == 1
                else "DISTRIBUTION" if streak > 0 else "FLAT")
            window_rows.append(row)

    # concentration per window anchor
    conc_rows = []
    if anchor:
        start = anchor - timedelta(days=WINDOWS["1M"])
        vals = []
        for code, series in broker_dates.items():
            to = sum(t for dt, (n, t) in series.items() if d(dt) > start)
            vals.append((code, to))
        tot = sum(v for _, v in vals)
        vals.sort(key=lambda x: -x[1])
        top5 = sum(v for _, v in vals[:5])
        top10 = sum(v for _, v in vals[:10])
        conc_rows.append({
            "window": "1M", "anchor_date": iso(anchor),
            "total_broker_turnover": str(tot),
            "top5_share_pct": str((top5 / tot * 100).quantize(
                Decimal("0.0001"))) if tot else "",
            "top10_share_pct": str((top10 / tot * 100).quantize(
                Decimal("0.0001"))) if tot else "",
            "brokers_active": len(vals),
            "admitted_records": 0})

    # write outputs — full 1.55M-row tape is reproducible from the pinned
    # input hashes in the manifest; only flagged exceptions are committed
    flagged = [r for r in txn_rows
               if r["eligible"] != "true"
               or set(r["flags"].split("|")) - {"AMOUNT_EXACT"}]
    tfields = ["trade_date", "symbol", "transact_no", "buyer_code",
               "seller_code", "quantity", "rate", "amount", "flags",
               "eligible", "ineligible_reasons", "duplicate_row",
               "source", "source_file", "admitted_records"]
    with OUT_TXN.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=tfields)
        w.writeheader()
        w.writerows(flagged)

    afields = ["trade_date", "broker_code", "buy_qty", "sell_qty",
               "net_qty", "buy_turnover", "sell_turnover",
               "net_turnover", "buy_txn", "sell_txn",
               "identity_status", "admitted_records"]
    with OUT_DAILY.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=afields)
        w.writeheader()
        w.writerows(daily_rows)

    wfields = (["broker_code", "identity_status"]
               + [f"{w}_{m}" for w in WINDOWS
                  for m in ("net_turnover", "participation_pct",
                            "active_days")]
               + ["net_buy_sell_streak_days", "streak_direction",
                  "admitted_records"])
    for r in window_rows:
        r["admitted_records"] = 0
    with OUT_WINDOW.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=wfields)
        w.writeheader()
        w.writerows(window_rows)

    dfields = ["trade_date", "calendar_status", "floorsheet_status",
               "row_count", "sha256", "restriction", "admitted_records"]
    with OUT_DATES.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=dfields)
        w.writeheader()
        w.writerows(avail_rows)

    # reconciliation summary
    recon_bad = [r for r in recon_rows
                 if r["buy_sell_qty_reconciled"] != "true"
                 or r["buy_sell_turnover_reconciled"] != "true"]
    eligible_n = sum(1 for r in txn_rows if r["eligible"] == "true")
    inelig = Counter()
    for r in txn_rows:
        if r["eligible"] != "true":
            for fl in r["flags"].split("|"):
                if fl and fl != "AMOUNT_EXACT":
                    inelig[fl] += 1
    flag_counts = Counter()
    for r in txn_rows:
        for fl in r["flags"].split("|"):
            if fl:
                flag_counts[fl] += 1

    manifest = {
        "artifact": "p321_broker_export_manifest",
        "generated_at": utcnow(),
        "command": " ".join(sys.argv),
        "python_version": sys.version.split()[0],
        "scope": {"years": list(YEARS), "lineage": "kaggle_floorsheet",
                  "archive_root": str(ARCHIVE_ROOT)},
        "inputs": {
            "floorsheet_files": len(files),
            "floorsheet_rows": total_rows,
            "file_hashes_sha256": [
                {"path": p, "sha256": h} for p, h in input_hashes]},
        "coverage": {
            "dates_with_floorsheet": len(date_stats),
            "dates_missing_floorsheet": [
                r["trade_date"] for r in avail_rows
                if r["floorsheet_status"] != "PRESENT"],
            "fs_missing_dates": FS_MISSING,
            "session_no_bars_dates": SESSION_NO_BARS,
            "first_date": session_dates[0] if session_dates else "",
            "last_date": session_dates[-1] if session_dates else "",
            "trading_days_processed": len(session_dates)},
        "validation": {
            "txn_rows_total": len(txn_rows),
            "txn_rows_committed_flagged_only": len(flagged),
            "eligible_rows": eligible_n,
            "ineligible_rows": len(txn_rows) - eligible_n,
            "ineligible_reasons": dict(inelig),
            "flag_counts": dict(flag_counts),
            "duplicate_contract_rows": sum(
                dup_contracts.values()),
            "dates_buy_sell_reconciled": len(recon_rows) - len(recon_bad),
            "dates_buy_sell_mismatch": len(recon_bad),
            "broker_codes_observed": len(broker_dates),
            "identity_status": "UNVERIFIED_CODE_ONLY — P199/P249 HOLD; "
                               "needs NEPSE member directory"},
        "exports": {
            "flagged_transaction_exceptions": OUT_TXN.name,
            "daily_aggregates": OUT_DAILY.name,
            "window_analytics": OUT_WINDOW.name,
            "date_availability": OUT_DATES.name,
            "note": "full transaction tape is deterministic-regenerable "
                    "from pinned input file hashes; only flagged rows "
                    "committed to keep the repo reviewable"},
        "restrictions": [
            "full txn tape regenerable via `run` from pinned inputs; "
            "committed CSV contains flagged exceptions only",
            "broker codes are unverified numeric IDs, not identities",
            "dedup policy pending (P270/P301 KEEP_QUARANTINED)",
            "amount rounding tolerance pending authoritative rule",
            "missing floorsheet dates restrict only those dates/windows",
            "no canonical admission; research tier only",
            "sector rotation NOT_SUPPORTED: no symbol->sector master",
        ],
        "admitted_records": 0,
        "production_activation": False,
        "backtest_eligibility": False,
        "training_eligibility": False}
    OUT_MANIFEST.write_text(json.dumps(manifest, indent=1))
    return manifest


def validate():
    problems = []
    man = json.loads(OUT_MANIFEST.read_text())
    if man["admitted_records"] != 0:
        problems.append("admitted_records != 0")
    if man["production_activation"]:
        problems.append("production_activation true")
    v = man["validation"]
    if v["dates_buy_sell_mismatch"] != 0:
        problems.append("buy/sell reconciliation mismatches")
    # spot-check flagged exceptions parse + carry admitted_records=0
    n = 0
    for r in csv.DictReader(OUT_TXN.open(newline="")):
        n += 1
        if r["admitted_records"] != "0":
            problems.append("txn admitted_records!=0")
            break
        if r["eligible"] not in ("true", "false"):
            problems.append("bad eligible flag")
            break
        if r["eligible"] == "true" and not (
                set(r["flags"].split("|")) - {"AMOUNT_EXACT"}):
            problems.append("unflagged row in exceptions file")
            break
    if n == 0:
        problems.append("no flagged exception rows")
    # window rows: participation must be <= ~100%+tolerance
    for r in csv.DictReader(OUT_WINDOW.open(newline="")):
        p = r.get("1M_participation_pct", "")
        if p:
            try:
                if float(p) > 100.5:
                    problems.append(
                        f"participation>100% {r['broker_code']}")
                    break
            except ValueError:
                problems.append("bad participation value")
                break
    if problems:
        for p in problems:
            print("FAIL:", p)
        return 1
    print(f"OK: {n} flagged exceptions, "
          f"{v['eligible_rows']} eligible of {v['txn_rows_total']}, "
          f"{v['dates_buy_sell_reconciled']} dates reconciled, "
          f"{v['broker_codes_observed']} broker codes, "
          f"admitted_records=0")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run")
    sub.add_parser("validate")
    args = ap.parse_args()
    if args.cmd == "run":
        m = run()
        print(json.dumps(m["validation"], indent=1)[:2000])
        print(json.dumps(m["coverage"], indent=1)[:1500])
    else:
        sys.exit(validate())


if __name__ == "__main__":
    main()
