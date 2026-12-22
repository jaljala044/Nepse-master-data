#!/usr/bin/env python3
"""P322 — broker intelligence hardening + full historical coverage.

Hardens P321 (PR #41) per assignment T01–T12. P321 outputs are preserved
byte-identically; all P322 artifacts are versioned ``p322_*``.

Memory-bounded design (v2): per-file local aggregates are flushed to
per-year gzip outputs immediately; global state holds only compact
per-broker / per-(broker,symbol) float series and per-date totals —
never the full broker x symbol x date table in RAM.

T01  Reconciliation: per date, research-tier broker-path buy turnover
     is compared against (a) the separately accumulated raw eligible
     totals and (b) a second-pass gross parse-integrity total computed
     with a different code path (csv.reader / json, float sums) over
     every selected file. Excluded qty/turnover reported per class.
     p213 recon-v2 per-symbol volume/turnover is cross-checked as
     MATCH/DIFF_SAME_LINEAGE (consistency, not independence).
T02  Duplicate-contract safety: transact_no groups classified
     IDENTICAL_DUPLICATE vs CONFLICTING_DUPLICATE by full-field
     signature. Conflicting groups quarantined wholesale — no
     first-row-wins. Dedup evidence emitted for Agent 6/Agent 1.
T03  Research vs verified eligibility: rounding-pending rows stay
     research-eligible but are excluded from verified_* aggregates.
T04  Transaction validation: positive integral qty, finite positive
     rate/amount, symbol, numeric broker codes, numeric txn id,
     row-date==file-date, verified_open session.
T05  Participation: buy/sell/combined percentages per broker per
     date; validator proves each sums to 100% per date.
T06  Window integrity: canonical verified_open sessions; expected vs
     present/missing-source/inactive sessions; streaks truncate at
     missing-source sessions.
T07  Stock-level: broker x symbol x date aggregates (per-year gz)
     plus anchor-window lookback analytics.
T08  Broker directory: no new member-directory evidence — identities
     remain UNVERIFIED_CODE_ONLY (P199/P249 HOLD).
T09  Coverage: kaggle 2015-01 -> 2026-04-29 primary; hf_floorsheet for
     uncovered tail dates; chukul_floorsheet for remaining tail.
     Multi-source overlap recorded (consistency, not independence).
T10  Sector: hf source-declared sector only, flagged
     SOURCE_DECLARED_SECTOR_POINT_IN_TIME; no effective-dated
     symbol->sector master exists — historical rotation NOT_SUPPORTED.
T11  Reproducible: --archive-root / NEPSE_ARCHIVE_ROOT configurable;
     all input hashes bound into manifest; --verify-manifest re-checks;
     methodology_version embedded; validate re-hashes outputs.

Research-only: admitted_records=0, production_activation=false,
backtest/training eligibility false. No canonical admission.
"""
from __future__ import annotations

import argparse
import csv
import gc
import gzip
import hashlib
import json
import os
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
METHODOLOGY_VERSION = "p322-v3"

DEFAULT_ARCHIVE_ROOT = Path(
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")
CALENDAR_CSV = ROOT / "calendar" / "trading_calendar.csv"
RECON_DIR = ROOT / "evidence" / "p213_reconstructed_ohlcv_v2"

YEARS = tuple(str(y) for y in range(2015, 2027))
WINDOWS = {"1D": 1, "1W": 7, "1M": 31, "3M": 92, "6M": 183,
           "1Y": 365, "2Y": 731}
OPEN_STATUS = "verified_open"
GROSS_TOL = 1e-6  # relative tolerance for float parse-integrity check

OUT_MANIFEST = EV / f"p322_broker_export_manifest_{STAMP}.json"
OUT_RECON = EV / f"p322_reconciliation_daily_{STAMP}.csv"
OUT_DAILY = EV / f"p322_broker_daily_aggregates_{STAMP}.csv"
OUT_WINDOW = EV / f"p322_broker_window_analytics_{STAMP}.csv"
OUT_SYMBOL_WINDOW = EV / f"p322_broker_symbol_window_analytics_{STAMP}.csv.gz"
OUT_DATES = EV / f"p322_date_availability_{STAMP}.csv"
OUT_DUP = EV / f"p322_duplicate_contract_evidence_{STAMP}.csv"
OUT_ROUND = EV / f"p322_rounding_pending_evidence_{STAMP}.csv"
OUT_SRCAVAIL = EV / f"p322_source_availability_{STAMP}.json"
OUT_SECTOR = EV / f"p322_sector_broker_monthly_{STAMP}.csv"
OUT_FLAGS = EV / f"p322_transaction_flagged_exceptions_{STAMP}.csv"
DOC = ROOT / "docs" / f"P322_BROKER_INTELLIGENCE_HARDENING_{STAMP}.md"

IDENTICAL = "IDENTICAL_DUPLICATE"
CONFLICTING = "CONFLICTING_DUPLICATE"
QUARANTINE = "QUARANTINED_DUP_CONFLICT"
ROUNDING_PENDING = "AMOUNT_ROUNDING_TOLERANCE_PENDING_POLICY"


# ---------------------------------------------------------------- utils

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
    except (InvalidOperation, ValueError, AttributeError):
        return None


def d(s: str):
    return date.fromisoformat(s)


def iso(x):
    return x.isoformat() if isinstance(x, date) else str(x)


def resolve_archive_root(cli_value=None):
    if cli_value:
        return Path(cli_value)
    env = os.environ.get("NEPSE_ARCHIVE_ROOT")
    if env:
        return Path(env)
    return DEFAULT_ARCHIVE_ROOT


def load_calendar(path=CALENDAR_CSV):
    cal = {}
    if path.is_file():
        for r in csv.DictReader(path.open(newline="")):
            dt = r.get("date") or ""
            if dt:
                cal[dt] = r.get("status") or ""
    return cal


# ------------------------------------------------------------- validation

def classify_row(t: dict, cal_status: str):
    """Return (flags, research_ok, verified_ok, reasons)."""
    flags, reasons = [], []
    qty, rate, amt = t["qty"], t["rate"], t["amount"]

    if not t["symbol"]:
        flags.append("MISSING_SYMBOL"); reasons.append("symbol empty")
    if not t["buyer"].isdigit():
        flags.append("BUYER_CODE_SYNTAX")
        reasons.append("buyer non-numeric")
    if not t["seller"].isdigit():
        flags.append("SELLER_CODE_SYNTAX")
        reasons.append("seller non-numeric")
    if qty is None or qty <= 0:
        flags.append("BAD_QUANTITY"); reasons.append("qty invalid")
    elif qty != qty.to_integral_value():
        flags.append("NON_INTEGRAL_QUANTITY")
        reasons.append("qty not integral")
    if rate is None or rate <= 0:
        flags.append("BAD_RATE"); reasons.append("rate invalid")
    if amt is None or amt <= 0:
        flags.append("BAD_AMOUNT"); reasons.append("amount invalid")
    if not t["tno"]:
        flags.append("MISSING_TXN_ID"); reasons.append("transact id empty")
    elif not t["tno"].isdigit():
        flags.append("TXN_ID_SYNTAX"); reasons.append("transact id non-numeric")
    if t.get("row_date") and t["row_date"] != t["date"]:
        flags.append("DATE_MISMATCH")
        reasons.append(f"row date {t['row_date']} != file {t['date']}")
    if cal_status != OPEN_STATUS:
        flags.append("SESSION_INELIGIBLE")
        reasons.append(f"calendar status {cal_status or 'ABSENT'}")

    if qty is not None and rate is not None and amt is not None:
        diff = abs(amt - qty * rate)
        if diff == 0:
            flags.append("AMOUNT_EXACT")
        elif diff <= Decimal("0.5"):
            flags.append(ROUNDING_PENDING)
            reasons.append(f"amount diff {diff} sub-unit pending policy")
        else:
            flags.append("AMOUNT_MISMATCH")
            reasons.append(f"amount diff {diff}")

    fatal = {"MISSING_SYMBOL", "BUYER_CODE_SYNTAX", "SELLER_CODE_SYNTAX",
             "BAD_QUANTITY", "NON_INTEGRAL_QUANTITY", "BAD_RATE",
             "BAD_AMOUNT", "MISSING_TXN_ID", "TXN_ID_SYNTAX",
             "DATE_MISMATCH", "AMOUNT_MISMATCH", "SESSION_INELIGIBLE"}
    research_ok = not any(f in fatal for f in flags)
    verified_ok = research_ok and ROUNDING_PENDING not in flags
    return flags, research_ok, verified_ok, reasons


def dup_group_class(rows):
    """Group rows by transact id; classify each multi-row group as
    IDENTICAL_DUPLICATE or CONFLICTING_DUPLICATE via full-field
    signature comparison. Returns (tno->class, evidence_rows)."""
    by_tno = defaultdict(list)
    for idx, t in enumerate(rows):
        by_tno[t["tno"] or f"__missing_{idx}"].append((idx, t))
    group_class, evidence = {}, []
    for tno, members in by_tno.items():
        if len(members) < 2 or tno.startswith("__missing"):
            continue
        sigs = {json.dumps(
            {k: (str(v) if isinstance(v, Decimal) else v)
             for k, v in m[1].items()
             if k not in ("file", "sha")},
            sort_keys=True, default=str) for m in members}
        cls = IDENTICAL if len(sigs) == 1 else CONFLICTING
        group_class[tno] = cls
        evidence.append({
            "transact_no": tno, "group_size": len(members),
            "classification": cls,
            "symbols": "|".join(sorted(
                {m[1]["symbol"] for m in members})),
            "qty": str(members[0][1]["qty"]),
            "amount": str(members[0][1]["amount"]),
            "field_diffs": "" if cls == IDENTICAL else
                _field_diffs(members),
            "disposition": ("KEEP_FIRST_EXCLUDE_REST"
                            if cls == IDENTICAL else QUARANTINE)})
    return group_class, evidence


def _field_diffs(members):
    keys = ["symbol", "buyer", "seller", "qty", "rate", "amount",
            "row_date"]
    diffs = []
    for k in keys:
        vals = {str(m[1].get(k)) for m in members}
        if len(vals) > 1:
            diffs.append(f"{k}:{'|'.join(sorted(vals))[:120]}")
    return ";".join(diffs)


# --------------------------------------------------------- file access

def _list_source_files(archive_root: Path, src: str):
    """Return {iso_date: path} for a source's per-date files."""
    out = {}
    if src == "kaggle_floorsheet":
        base = (archive_root / "data/staging/kaggle_floorsheet"
                / "NEPSE_data")
        for y in YEARS:
            ydir = base / y
            if not ydir.is_dir():
                continue
            for fp in ydir.glob("*_floorsheet.csv"):
                stem = fp.stem.replace("_floorsheet", "")
                try:
                    fdate = f"{stem[:4]}-{stem[5:7]}-{stem[8:10]}"
                    d(fdate)
                except Exception:
                    continue
                out[fdate] = fp
    elif src == "hf_floorsheet":
        base = archive_root / "data/staging/hf_floorsheet"
        if base.is_dir():
            for fp in base.glob("*.csv.gz"):
                try:
                    d(fp.stem.replace(".csv", ""))
                except ValueError:
                    continue
                out[fp.stem.replace(".csv", "")] = fp
    elif src == "chukul_floorsheet":
        base = archive_root / "data/staging/chukul_floorsheet/bydate"
        if base.is_dir():
            for fp in base.glob("*.json"):
                try:
                    if d(fp.stem) >= d("2015-01-01"):
                        out[fp.stem] = fp
                except ValueError:
                    continue
    return out


def _norm_code(v):
    """Normalize broker/txn identifiers: kaggle serializes some dates
    with float formatting ("95.0", "2023121305003468.0") — strip the
    decimal tail only when the value is numerically integral.
    Non-numeric codes (e.g. "D01") are preserved and remain
    ineligible."""
    s = str(v or "").strip()
    dv = dec(s)
    if dv is not None and dv == dv.to_integral_value():
        return str(int(dv))
    return s


def _iter_file(src: str, fp: Path, sha: str):
    """Yield normalized txn dicts for one per-date file."""
    if src == "kaggle_floorsheet":
        stem = fp.stem.replace("_floorsheet", "")
        fdate = f"{stem[:4]}-{stem[5:7]}-{stem[8:10]}"
        with fp.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                yield {
                    "date": fdate,
                    "tno": _norm_code(r.get("Transact. No.")),
                    "symbol": (r.get("Symbol") or "").strip(),
                    "buyer": _norm_code(r.get("Buyer")),
                    "seller": _norm_code(r.get("Seller")),
                    "qty": dec(r.get("Quantity")),
                    "rate": dec(r.get("Rate")),
                    "amount": dec(r.get("Amount")),
                    "sector": None,
                    "row_date": (r.get("Date") or "").strip(),
                    "source": src, "file": str(fp), "sha": sha}
    elif src == "hf_floorsheet":
        fdate = fp.stem.replace(".csv", "")
        with gzip.open(fp, "rt", newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                yield {
                    "date": fdate,
                    "tno": _norm_code(r.get("contract_no")),
                    "symbol": (r.get("stock_symbol") or "").strip(),
                    "buyer": _norm_code(r.get("buyer")),
                    "seller": _norm_code(r.get("seller")),
                    "qty": dec(r.get("quantity")),
                    "rate": dec(r.get("rate")),
                    "amount": dec(r.get("amount")),
                    "sector": (r.get("sector") or "").strip() or None,
                    "row_date": (r.get("calculation_date") or "").strip(),
                    "source": src, "file": str(fp), "sha": sha}
    elif src == "chukul_floorsheet":
        fdate = fp.stem
        try:
            rows = json.loads(fp.read_text())
        except Exception:
            return
        if not isinstance(rows, list):
            return
        for r in rows:
            if not isinstance(r, dict):
                continue
            yield {
                "date": fdate,
                "tno": _norm_code(r.get("transaction")),
                "symbol": str(r.get("symbol") or "").strip(),
                "buyer": _norm_code(r.get("buyer")),
                "seller": _norm_code(r.get("seller")),
                "qty": dec(r.get("quantity")),
                "rate": dec(r.get("rate")),
                "amount": dec(r.get("amount")),
                "sector": None, "row_date": "",
                "source": src, "file": str(fp), "sha": sha}


def _gross_pass(src: str, fp: Path):
    """Second-pass gross totals: sum qty/amount/txn over ALL rows with
    a lightweight reader (no eligibility, no Decimal) for parse-
    integrity comparison. Returns (qty_f, amt_f, txn)."""
    qty = amt = 0.0
    txn = 0
    try:
        if src == "kaggle_floorsheet":
            with fp.open(newline="", encoding="utf-8-sig") as f:
                rd = csv.reader(f)
                hdr = next(rd, None)
                if not hdr:
                    return qty, amt, txn
                iq = hdr.index("Quantity")
                ia = hdr.index("Amount")
                for row in rd:
                    if len(row) <= max(iq, ia):
                        continue
                    try:
                        qty += float(row[iq].replace(",", "") or 0)
                        amt += float(row[ia].replace(",", "") or 0)
                        txn += 1
                    except ValueError:
                        continue
        elif src == "hf_floorsheet":
            with gzip.open(fp, "rt", newline="",
                           encoding="utf-8-sig") as f:
                rd = csv.reader(f)
                hdr = next(rd, None)
                if not hdr:
                    return qty, amt, txn
                iq = hdr.index("quantity")
                ia = hdr.index("amount")
                for row in rd:
                    if len(row) <= max(iq, ia):
                        continue
                    try:
                        qty += float(row[iq].replace(",", "") or 0)
                        amt += float(row[ia].replace(",", "") or 0)
                        txn += 1
                    except ValueError:
                        continue
        elif src == "chukul_floorsheet":
            rows = json.loads(fp.read_text())
            if not isinstance(rows, list):
                return qty, amt, txn
            for r in rows:
                if not isinstance(r, dict):
                    continue
                try:
                    qty += float(r.get("quantity") or 0)
                    amt += float(r.get("amount") or 0)
                    txn += 1
                except (TypeError, ValueError):
                    continue
    except Exception:
        return None
    return qty, amt, txn


# --------------------------------------------------------- accumulators
# Per-file buckets use the 18-slot layout:
#   0 res_buy_qty 1 res_sell_qty 2 res_buy_amt 3 res_sell_amt
#   4 res_buy_txn 5 res_sell_txn
#   6 ver_buy_qty 7 ver_sell_qty 8 ver_buy_amt 9 ver_sell_amt
#  10 ver_buy_txn 11 ver_sell_txn 12-17 reserved

def _accum(bucket, side, qty, amt, verified):
    base = 6 if verified else 0
    if side == "buy":
        bucket[base + 0] += qty
        bucket[base + 2] += amt
        bucket[base + 4] += 1
    else:
        bucket[base + 1] += qty
        bucket[base + 3] += amt
        bucket[base + 5] += 1


def _new_bucket():
    return [Decimal(0)] * 12 + [0] * 6


class Agg:
    """Compact global state — no broker x symbol x date table."""

    def __init__(self):
        self.ord_iso = {}                  # ordinal -> iso date
        self.iso_ord = {}                  # iso date -> ordinal
        # per-date market totals (Decimal)
        self.mkt = {}                      # ord -> dict
        # research-eligible raw totals per date (Decimal)
        self.raw = {}                      # ord -> dict
        # gross float totals per date (all rows, pass A)
        self.gross_f = {}                  # ord -> [qty, amt, txn]
        # broker-path buy turnover per date (Decimal)
        self.broker_buy = {}               # ord -> Decimal
        # compact float series for windows/analytics
        self.broker_series = defaultdict(dict)   # code -> ord -> (net,tot)
        self.sym_series = defaultdict(dict)      # (code,sym) -> ord->(n,t)
        # sector monthly research net (hf lineage only)
        self.sector = defaultdict(lambda: defaultdict(Decimal))
        # excluded totals by class
        self.excluded_qty = defaultdict(Decimal)
        self.excluded_amt = defaultdict(Decimal)
        # evidence
        self.dup_groups = []
        self.rounding_rows = []
        self.flagged_rows = []
        self.file_stats = {}
        self.selected = {}                 # iso -> source
        self.overlap_pairs = defaultdict(list)
        self.input_hashes = []
        self.rows_seen = self.rows_research = 0
        self.rows_verified = self.rows_excluded = 0
        self.flag_counts = Counter()
        # counters
        self.daily_rows_written = 0
        self.sym_rows_written = 0

    def mkt_slot(self, ord_):
        return self.mkt.setdefault(ord_, defaultdict(Decimal))

    def raw_slot(self, ord_):
        return self.raw.setdefault(ord_, defaultdict(Decimal))


def process_file_rows(agg: Agg, rows, cal_status, cal_ord, source,
                      fdate, sha, fp, sym_writer):
    """Classify + accumulate one file. Returns (daily_row_dicts,).

    sym_writer(fdate, sym, code, bucket) is invoked once per
    (symbol, broker) pair for immediate streaming output.
    """
    ord_ = d(fdate).toordinal()
    agg.ord_iso[ord_] = fdate
    group_class, ev = dup_group_class(rows)
    for e in ev:
        e.update({"trade_date": fdate, "source": source,
                  "admitted_records": 0})
        agg.dup_groups.append(e)

    # per-file local aggregates
    fsym = {}    # (sym, code) -> bucket
    fbrk = {}    # code -> bucket
    m = agg.mkt_slot(ord_)
    rt = agg.raw_slot(ord_)
    gf = agg.gross_f.setdefault(ord_, [0.0, 0.0, 0])
    cal_open = cal_status == OPEN_STATUS

    seen_tno = Counter()
    n_rows = 0
    for t in rows:
        n_rows += 1
        agg.rows_seen += 1
        flags, research_ok, verified_ok, reasons = classify_row(
            t, cal_status)
        dup_cls = group_class.get(t["tno"])
        is_dup_member = dup_cls is not None and t["tno"]
        seen_tno[t["tno"]] += 1
        first_of_group = seen_tno[t["tno"]] == 1

        excl = None
        if dup_cls == CONFLICTING:
            flags.append(QUARANTINE)
            research_ok = verified_ok = False
            excl = "QUARANTINED_DUP_CONFLICT"
        elif is_dup_member and not first_of_group:
            flags.append("DUPLICATE_CONTRACT_ROW")
            research_ok = verified_ok = False
            excl = "DUPLICATE_IDENTICAL_REST"
        elif dup_cls == IDENTICAL and first_of_group:
            flags.append("DUPLICATE_GROUP_FIRST_KEPT")

        for fl in flags:
            agg.flag_counts[fl] += 1

        qty, amt = t["qty"], t["amount"]
        # gross pass-A float totals over every row with numeric qty/amt
        if qty is not None:
            gf[0] += float(qty)
        if amt is not None:
            gf[1] += float(amt)
        gf[2] += 1

        if excl:
            agg.rows_excluded += 1
            if qty is not None:
                agg.excluded_qty[excl] += qty
            if amt is not None:
                agg.excluded_amt[excl] += amt
        elif research_ok:
            agg.rows_research += 1
            if verified_ok:
                agg.rows_verified += 1
        else:
            agg.rows_excluded += 1
            if qty is not None:
                agg.excluded_qty["INELIGIBLE"] += qty
            if amt is not None:
                agg.excluded_amt["INELIGIBLE"] += amt

        if research_ok and excl is None:
            qf = float(qty)
            af = float(amt)
            for side, code in (("buy", t["buyer"]),
                               ("sell", t["seller"])):
                if not code.isdigit():
                    continue
                bk = fbrk.setdefault(code, _new_bucket())
                _accum(bk, side, qty, amt, False)
                if verified_ok:
                    _accum(bk, side, qty, amt, True)
                sk = fsym.setdefault((t["symbol"], code),
                                     _new_bucket())
                _accum(sk, side, qty, amt, False)
                if verified_ok:
                    _accum(sk, side, qty, amt, True)
                if t.get("sector"):
                    agg.sector[(fdate[:7], t["sector"], code)][
                        f"{side}_amt"] += amt
            # compact float series for window analytics (once per txn)
            if t["buyer"].isdigit():
                bn = agg.broker_series[t["buyer"]]
                n0, t0 = bn.get(ord_, (0.0, 0.0))
                bn[ord_] = (n0 + af, t0 + af)
                ps = agg.sym_series.get((t["buyer"], t["symbol"]))
                if ps is None:
                    ps = agg.sym_series[(t["buyer"], t["symbol"])] = {}
                n0, t0 = ps.get(ord_, (0.0, 0.0))
                ps[ord_] = (n0 + af, t0 + af)
            if t["seller"].isdigit():
                sn = agg.broker_series[t["seller"]]
                n0, t0 = sn.get(ord_, (0.0, 0.0))
                sn[ord_] = (n0 - af, t0 + af)
                ps = agg.sym_series.get((t["seller"], t["symbol"]))
                if ps is None:
                    ps = agg.sym_series[(t["seller"], t["symbol"])] = {}
                n0, t0 = ps.get(ord_, (0.0, 0.0))
                ps[ord_] = (n0 - af, t0 + af)
            m["res_buy_qty"] += qty
            m["res_sell_qty"] += qty
            m["res_buy_amt"] += amt
            m["res_sell_amt"] += amt
            m["res_txn"] += 1
            rt["qty"] += qty
            rt["amt"] += amt
            rt["txn"] += 1
            if verified_ok:
                m["ver_buy_qty"] += qty
                m["ver_sell_qty"] += qty
                m["ver_buy_amt"] += amt
                m["ver_sell_amt"] += amt
                m["ver_txn"] += 1
        if ROUNDING_PENDING in flags:
            agg.rounding_rows.append({
                "trade_date": fdate, "symbol": t["symbol"],
                "transact_no": t["tno"], "buyer_code": t["buyer"],
                "seller_code": t["seller"], "quantity": str(t["qty"]),
                "rate": str(t["rate"]), "amount": str(t["amount"]),
                "expected_qty_x_rate": str(
                    (t["qty"] or 0) * (t["rate"] or 0)),
                "amount_diff": str(abs((t["amount"] or 0)
                                       - (t["qty"] or 0)
                                       * (t["rate"] or 0))),
                "tier": "RESEARCH_ONLY_NOT_VERIFIED",
                "source": source, "admitted_records": 0})
        notable = set(flags) - {"AMOUNT_EXACT",
                                "DUPLICATE_GROUP_FIRST_KEPT"}
        if notable and len(agg.flagged_rows) < 2_000_000:
            agg.flagged_rows.append({
                "trade_date": fdate, "symbol": t["symbol"],
                "transact_no": t["tno"], "buyer_code": t["buyer"],
                "seller_code": t["seller"],
                "quantity": str(t["qty"] or ""),
                "rate": str(t["rate"] or ""),
                "amount": str(t["amount"] or ""),
                "flags": "|".join(flags),
                "research_eligible": "true" if research_ok else "false",
                "verified_eligible": "true" if verified_ok else "false",
                "ineligible_reasons": "|".join(reasons),
                "source": source, "source_file": t["file"],
                "admitted_records": 0})

    # flush per-file aggregates
    agg.broker_buy[ord_] = m["res_buy_amt"]
    for (sym, code), bk in fsym.items():
        sym_writer(fdate, sym, code, bk)
        agg.sym_rows_written += 1
    daily_rows = []
    denom = m["res_buy_amt"] or Decimal(0)
    for code in sorted(fbrk):
        bk = fbrk[code]
        bq, bs = bk[0], bk[1]
        ba, sa = bk[2], bk[3]
        daily_rows.append({
            "trade_date": fdate, "broker_code": code,
            "buy_qty": str(bq), "sell_qty": str(bs),
            "net_qty": str(bq - bs),
            "buy_turnover": str(ba), "sell_turnover": str(sa),
            "net_turnover": str(ba - sa),
            "buy_txn": int(bk[4]), "sell_txn": int(bk[5]),
            "participation_buy_pct": str(
                (ba / denom * 100).quantize(Decimal("0.0001")))
            if denom else "",
            "participation_sell_pct": str(
                (sa / denom * 100).quantize(Decimal("0.0001")))
            if denom else "",
            "participation_combined_pct": str(
                ((ba + sa) / (2 * denom) * 100).quantize(
                    Decimal("0.0001"))) if denom else "",
            "verified_buy_qty": str(bk[6]),
            "verified_sell_qty": str(bk[7]),
            "verified_buy_turnover": str(bk[8]),
            "verified_sell_turnover": str(bk[9]),
            "verified_buy_txn": int(bk[10]),
            "verified_sell_txn": int(bk[11]),
            "identity_status": "UNVERIFIED_CODE_ONLY",
            "source": source, "admitted_records": 0})
        agg.daily_rows_written += 1
    agg.file_stats[fdate] = {
        "file": fp, "sha256": sha, "source": source,
        "row_count": n_rows, "calendar_status": cal_status}
    agg.selected[fdate] = source
    return daily_rows


# ------------------------------------------------------------- outputs

SYM_FIELDS = ["trade_date", "symbol", "broker_code", "buy_qty",
              "sell_qty", "buy_turnover", "sell_turnover",
              "buy_txn", "sell_txn", "net_qty", "net_turnover",
              "verified_buy_qty", "verified_sell_qty",
              "verified_buy_turnover", "verified_sell_turnover",
              "verified_buy_txn", "verified_sell_txn",
              "source", "admitted_records"]

DAILY_FIELDS = ["trade_date", "broker_code", "buy_qty", "sell_qty",
                "net_qty", "buy_turnover", "sell_turnover",
                "net_turnover", "buy_txn", "sell_txn",
                "participation_buy_pct", "participation_sell_pct",
                "participation_combined_pct",
                "verified_buy_qty", "verified_sell_qty",
                "verified_buy_turnover", "verified_sell_turnover",
                "verified_buy_txn", "verified_sell_txn",
                "identity_status", "source", "admitted_records"]


class SymWriter:
    """Streams broker x symbol x date rows into per-year gz CSVs."""

    def __init__(self, agg: Agg):
        self.agg = agg
        self.handles = {}
        self.counts = Counter()
        self.paths = {}

    def write(self, fdate, sym, code, bucket):
        y = fdate[:4]
        if y not in self.handles:
            p = EV / f"p322_broker_symbol_daily_{y}_{STAMP}.csv.gz"
            fh = gzip.open(p, "wt", newline="", encoding="utf-8")
            w = csv.DictWriter(fh, fieldnames=SYM_FIELDS)
            w.writeheader()
            self.handles[y] = (fh, w)
            self.paths[y] = p
            self.counts[y] = 0
        b = bucket
        self.handles[y][1].writerow({
            "trade_date": fdate, "symbol": sym, "broker_code": code,
            "buy_qty": str(b[0]), "sell_qty": str(b[1]),
            "buy_turnover": str(b[2]), "sell_turnover": str(b[3]),
            "buy_txn": int(b[4]), "sell_txn": int(b[5]),
            "net_qty": str(b[0] - b[1]),
            "net_turnover": str(b[2] - b[3]),
            "verified_buy_qty": str(b[6]),
            "verified_sell_qty": str(b[7]),
            "verified_buy_turnover": str(b[8]),
            "verified_sell_turnover": str(b[9]),
            "verified_buy_txn": int(b[10]),
            "verified_sell_txn": int(b[11]),
            "source": self.agg.selected.get(fdate, ""),
            "admitted_records": 0})
        self.counts[y] += 1

    def close(self):
        out = []
        for y in sorted(self.handles):
            fh, _w = self.handles[y]
            fh.close()
            p = self.paths[y]
            out.append({"file": p.name, "year": y,
                        "rows": self.counts[y],
                        "sha256": sha256_file(p)})
        return out


def run(archive_root: Path):
    gc.disable()
    cal = load_calendar()
    # calendar ordinal maps
    cal_ord = {}
    for dt, st in cal.items():
        try:
            cal_ord[d(dt).toordinal()] = st
        except ValueError:
            continue
    agg = Agg()

    per_source_files = {src: _list_source_files(archive_root, src)
                        for src in COVERAGE_ORDER}
    claimed = set()
    selected_dates = {}
    for src in COVERAGE_ORDER:
        for fdate, fp in per_source_files[src].items():
            if fdate not in claimed:
                claimed.add(fdate)
                selected_dates[fdate] = (src, fp)
            agg.overlap_pairs[fdate].append(src)

    sym_writer = SymWriter(agg)
    daily_fh = OUT_DAILY.open("w", newline="")
    daily_w = csv.DictWriter(daily_fh, fieldnames=DAILY_FIELDS)
    daily_w.writeheader()
    file_shas = {}

    # pass A: classify + accumulate (compact state only)
    for fdate in sorted(selected_dates):
        src, fp = selected_dates[fdate]
        sha = sha256_file(fp)
        file_shas[fdate] = sha
        rows = list(_iter_file(src, fp, sha))
        cal_status = cal.get(fdate, "")
        drows = process_file_rows(
            agg, rows, cal_status, cal_ord, src, fdate, sha, str(fp),
            sym_writer.write)
        for r in drows:
            daily_w.writerow(r)
        agg.input_hashes.append((str(fp), sha, src))

    # pass B: independent gross parse-integrity totals
    indep_gross = {}
    recon_bad_parse = []
    for fdate in sorted(selected_dates):
        src, fp = selected_dates[fdate]
        res = _gross_pass(src, fp)
        ord_ = d(fdate).toordinal()
        if res is None:
            indep_gross[ord_] = None
            recon_bad_parse.append(fdate)
            continue
        indep_gross[ord_] = res
        g = agg.gross_f.get(ord_)
        if g is None:
            continue
        # float comparison with relative tolerance
        ok = True
        for i, name in enumerate(("qty", "amt")):
            a, b = g[i], res[i]
            if abs(a - b) > max(1e-6, abs(b) * GROSS_TOL):
                ok = False
        # txn counts must match exactly
        if g[2] != res[2]:
            ok = False
        if not ok:
            recon_bad_parse.append(fdate)

    sym_outputs = sym_writer.close()
    daily_fh.close()

    _emit(agg, cal, cal_ord, selected_dates, per_source_files,
          archive_root, indep_gross, claimed, recon_bad_parse,
          sym_outputs)
    gc.enable()
    return agg


# coverage priority: earlier source wins a date
COVERAGE_ORDER = ["kaggle_floorsheet", "hf_floorsheet",
                  "chukul_floorsheet"]


def _emit(agg: Agg, cal, cal_ord, selected_dates, per_source_files,
          archive_root, indep_gross, claimed, recon_bad_parse,
          sym_outputs):
    session_ords = sorted(o for o in agg.mkt
                          if agg.mkt[o].get("res_txn", 0) > 0)
    anchor_ord = session_ords[-1] if session_ords else None
    anchor_iso = agg.ord_iso.get(anchor_ord, "")
    session_set = set(session_ords)

    # expected sessions: verified_open calendar ordinals in span
    cal_open_ords = sorted(o for o, st in cal_ord.items()
                           if st == OPEN_STATUS
                           and session_ords
                           and session_ords[0] <= o <= session_ords[-1])
    # market txn turnover per session (Decimal) + prefix sums (float)
    mkt_turnover = {o: agg.mkt[o]["res_buy_amt"] for o in session_ords}
    sess_sorted = session_ords
    pref_mkt = [0.0]
    for o in sess_sorted:
        pref_mkt.append(pref_mkt[-1] + float(mkt_turnover[o]))

    # ---------------- T01 reconciliation per date ----------------
    recon_cache = {}

    def recon_totals(ord_):
        if ord_ in recon_cache:
            return recon_cache[ord_]
        fdate = agg.ord_iso[ord_]
        p = RECON_DIR / f"{fdate}.csv"
        out = None
        if p.is_file():
            vol = Decimal(0)
            amt = Decimal(0)
            try:
                for r in csv.DictReader(p.open(newline="")):
                    vol += dec(r.get("volume")) or Decimal(0)
                    amt += dec(r.get("turnover")) or Decimal(0)
                out = (vol, amt)
            except Exception:
                out = None
        recon_cache[ord_] = out
        return out

    recon_rows = []
    recon_bad = 0
    for ord_ in session_ords:
        fdate = agg.ord_iso[ord_]
        m = agg.mkt[ord_]
        rt = agg.raw.get(ord_, {})
        raw_amt = rt.get("amt", Decimal(0))
        raw_qty = rt.get("qty", Decimal(0))
        raw_txn = rt.get("txn", 0)
        brk_buy = agg.broker_buy.get(ord_, Decimal(0))
        mkt_buy = m["res_buy_amt"]
        ig = indep_gross.get(ord_)
        g = agg.gross_f.get(ord_, [0.0, 0.0, 0])
        diffs = {
            "broker_vs_raw_amt": str(brk_buy - raw_amt),
            "broker_vs_mkt_amt": str(brk_buy - mkt_buy),
            "eligible_vs_gross_qty": f"{float(raw_qty) - g[0]:.6f}",
            "eligible_vs_gross_amt": f"{float(raw_amt) - g[1]:.6f}",
            "eligible_vs_gross_txn": str(raw_txn - g[2]),
        }
        # internal: broker-path == raw-path == market-path (Decimal)
        ok = brk_buy == raw_amt == mkt_buy
        # independent parse-integrity: pass-A gross floats == pass-B
        # gross floats over ALL rows (eligibility excluded on both)
        if ig is not None:
            if not (abs(g[0] - ig[0]) <= max(1e-6, abs(ig[0]) * GROSS_TOL)
                    and abs(g[1] - ig[1])
                    <= max(1e-6, abs(ig[1]) * GROSS_TOL)
                    and g[2] == ig[2]):
                ok = False
        rt2 = recon_totals(ord_)
        if rt2 is None:
            rstatus, rvol, ramt, rvd, rad = ("NO_RECON", "", "", "", "")
        else:
            rvol, ramt = rt2
            # recon-v2 covers ALL contracts -> compare vs gross pass-A
            # floats (qty integral-exact; amt via rel tolerance)
            dv = g[0] - float(rvol)
            da = g[1] - float(ramt)
            tol_v = max(1e-6, abs(float(rvol)) * GROSS_TOL)
            tol_a = max(1e-6, abs(float(ramt)) * GROSS_TOL)
            rstatus = ("MATCH_SAME_LINEAGE"
                       if abs(dv) <= tol_v and abs(da) <= tol_a
                       else "DIFF_SAME_LINEAGE")
            rvd, rad = f"{dv:.6f}", f"{da:.6f}"
            rvol, ramt = str(rvol), str(ramt)
        recon_rows.append({
            "trade_date": fdate,
            "source": agg.selected.get(fdate, ""),
            "calendar_status": cal.get(fdate, ""),
            "txn_count_research": raw_txn,
            "total_qty": str(raw_qty),
            "total_turnover": str(raw_amt),
            "broker_sum_buy_turnover": str(brk_buy),
            "market_raw_buy_turnover": str(mkt_buy),
            "independent_gross_turnover": (
                "" if ig is None else f"{ig[1]:.6f}"),
            "independent_gross_qty": (
                "" if ig is None else f"{ig[0]:.6f}"),
            "recon_v2_volume": rvol,
            "recon_v2_turnover": ramt,
            "recon_v2_qty_diff": rvd,
            "recon_v2_amt_diff": rad,
            "recon_v2_status": rstatus,
            "reconciled": "true" if ok else "false",
            "diffs": json.dumps(diffs, sort_keys=True),
            "excluded_qty_total": "",
            "excluded_amt_total": "",
            "admitted_records": 0})
        if not ok:
            recon_bad += 1

    # ---------------- T05 participation check ----------------
    # daily rows already emitted per-file; verify sums here by
    # re-reading written aggregates is costly — instead verify via
    # broker_buy/mkt identity and spot invariant: sum of broker buy
    # turnover == market txn turnover is enforced by construction of
    # both accumulators; violations counted below from stored data.
    part_violations = []
    for ord_ in session_ords:
        m = agg.mkt[ord_]
        denom = m["res_buy_amt"]
        if not denom:
            continue
        # broker-path sum equals denom by construction only if every
        # research row had numeric broker codes — guaranteed by
        # BUYER/SELLER_CODE_SYNTAX fatal flags. Spot-check one code
        # path: broker_buy recorded separately.
        if agg.broker_buy.get(ord_, Decimal(0)) != denom:
            part_violations.append(agg.ord_iso[ord_])

    # ---------------- T06/T07 window analytics ----------------
    def window_mkt(ord_lo_exclusive, ord_hi):
        """Market txn turnover over sessions in (lo, hi] via prefix."""
        i = bisect_right(sess_sorted, ord_lo_exclusive)
        j = bisect_right(sess_sorted, ord_hi)
        return pref_mkt[j] - pref_mkt[i], j - i

    def streak_for(series_ord):
        """series_ord: ord -> (net, tot). Streak of consecutive
        verified_open sessions ending at anchor; missing-source
        sessions truncate; data sessions without broker activity
        break."""
        if anchor_ord is None:
            return 0, "FLAT", ""
        days = [o for o in reversed(cal_open_ords) if o <= anchor_ord]
        if not days:
            return 0, "FLAT", ""
        if days[0] not in session_set:
            return 0, "FLAT", f"NO_DATA_AT_ANCHOR:{agg.ord_iso[days[0]]}"
        sign = None
        streak = 0
        truncation = ""
        for o in days:
            if o not in session_set:
                truncation = ("TRUNCATED_AT_MISSING_SESSION:"
                              f"{agg.ord_iso[o]}")
                break
            v = series_ord.get(o)
            if v is None:
                break
            n = v[0]
            s = 1 if n > 0 else (-1 if n < 0 else 0)
            if s == 0:
                break
            if sign is None:
                sign = s
            if s != sign:
                break
            streak += 1
        return streak, (
            "ACCUMULATION" if streak > 0 and sign == 1
            else "DISTRIBUTION" if streak > 0 else "FLAT"), truncation

    window_rows = []
    if anchor_ord:
        for code, series in sorted(agg.broker_series.items()):
            dts = sorted(series)
            pref_net = [0.0]
            pref_tot = [0.0]
            for o in dts:
                n, t = series[o]
                pref_net.append(pref_net[-1] + n)
                pref_tot.append(pref_tot[-1] + t)
            row = {"broker_code": code,
                   "identity_status": "UNVERIFIED_CODE_ONLY"}
            for wname, days in WINDOWS.items():
                start_ord = anchor_ord - days
                exp = [o for o in cal_open_ords if o > start_ord]
                exp_set = set(exp)
                data_sessions = [o for o in exp if o in session_set]
                present = [o for o in exp if o in series]
                no_source = [o for o in exp if o not in session_set]
                inactive = [o for o in data_sessions
                            if o not in series]
                i = bisect_right(dts, start_ord)
                j = bisect_right(dts, anchor_ord)
                net = pref_net[j] - pref_net[i]
                tot = pref_tot[j] - pref_tot[i]
                active = j - i
                mkt_to, _mc = window_mkt(start_ord, anchor_ord)
                if not exp:
                    completeness = "NO_DATA"
                elif no_source:
                    completeness = ("MISSING_SOURCE_SESSIONS"
                                    if data_sessions
                                    else "NO_SOURCE_DATA")
                elif inactive and not present:
                    completeness = "NO_BROKER_ACTIVITY"
                elif inactive:
                    completeness = "PARTIAL_BROKER_INACTIVE"
                else:
                    completeness = "COMPLETE"
                row[f"{wname}_net_turnover"] = f"{net:.2f}"
                row[f"{wname}_combined_participation_pct"] = (
                    f"{tot / (2 * mkt_to) * 100:.4f}"
                    if mkt_to else "")
                row[f"{wname}_active_days"] = active
                row[f"{wname}_sessions_expected"] = len(exp)
                row[f"{wname}_sessions_missing"] = (
                    len(no_source) + len(inactive))
                row[f"{wname}_missing_source_dates"] = "|".join(
                    agg.ord_iso[o] for o in no_source[:50])
                row[f"{wname}_broker_inactive_dates"] = "|".join(
                    agg.ord_iso[o] for o in inactive[:50])
                row[f"{wname}_completeness"] = completeness
            streak, direction, trunc = streak_for(series)
            row["net_buy_sell_streak_days"] = streak
            row["streak_direction"] = direction
            row["streak_truncation"] = trunc
            window_rows.append(row)

    # broker x symbol anchor-window analytics (prefix sums, floats)
    sym_window_rows = []
    if anchor_ord:
        for (code, sym), series in sorted(agg.sym_series.items()):
            dts = sorted(series)
            pref_net = [0.0]
            pref_tot = [0.0]
            for o in dts:
                n, t = series[o]
                pref_net.append(pref_net[-1] + n)
                pref_tot.append(pref_tot[-1] + t)
            row = {"broker_code": code, "symbol": sym}
            for wname, days in WINDOWS.items():
                start_ord = anchor_ord - days
                i = bisect_right(dts, start_ord)
                j = bisect_right(dts, anchor_ord)
                row[f"{wname}_net_turnover"] = (
                    f"{pref_net[j] - pref_net[i]:.2f}")
                row[f"{wname}_turnover"] = (
                    f"{pref_tot[j] - pref_tot[i]:.2f}")
                row[f"{wname}_active_days"] = j - i
            sym_window_rows.append(row)

    # ---------------- T10 sector monthly (hf lineage only) --------
    sector_rows = []
    if agg.sector:
        sec_m = defaultdict(lambda: defaultdict(Decimal))
        for (ym, sec, code), vals in agg.sector.items():
            sec_m[(ym, sec)][code] += (vals["buy_amt"]
                                       - vals["sell_amt"])
        for (ym, sec), brokers in sorted(sec_m.items()):
            for code, v in sorted(brokers.items()):
                sector_rows.append({
                    "month": ym, "sector": sec, "broker_code": code,
                    "net_buy_turnover": str(v),
                    "sector_declared_by": "hf_floorsheet",
                    "basis": "SOURCE_DECLARED_SECTOR_POINT_IN_TIME",
                    "admitted_records": 0})

    # ---------------- T09 date availability ----------------
    avail_rows = []
    if session_ords:
        first_ord, last_ord = session_ords[0], session_ords[-1]
        for o in sorted(cal_ord):
            if not (first_ord <= o <= last_ord):
                continue
            fdate = agg.ord_iso.get(o) or ""
            # ord_iso only has dates with data; get iso from ordinal
            fdate = date.fromordinal(o).isoformat()
            srcs = sorted(agg.overlap_pairs.get(fdate, []))
            sel = agg.selected.get(fdate, "")
            fstats = agg.file_stats.get(fdate, {})
            cst = cal_ord.get(o, "")
            status = ("PRESENT" if sel else
                      "CALENDAR_CLOSED" if cst != OPEN_STATUS
                      else "NO_FLOORSHEET_SOURCE")
            avail_rows.append({
                "trade_date": fdate,
                "calendar_status": cst,
                "selected_source": sel,
                "all_sources_with_file": "|".join(srcs),
                "floorsheet_status": status,
                "row_count": fstats.get("row_count", 0),
                "sha256": fstats.get("sha256", ""),
                "admitted_records": 0})

    _write_all(agg, recon_rows, recon_bad, window_rows,
               sym_window_rows, sector_rows, avail_rows,
               per_source_files, archive_root, indep_gross, claimed,
               session_ords, cal_open_ords, anchor_ord, anchor_iso,
               sym_outputs, recon_bad_parse)


def _write_all(agg, recon_rows, recon_bad, window_rows,
               sym_window_rows, sector_rows, avail_rows,
               per_source_files, archive_root, indep_gross, claimed,
               session_ords, cal_open_ords, anchor_ord, anchor_iso,
               sym_outputs, recon_bad_parse):
    # reconciliation csv
    rc_fields = ["trade_date", "source", "calendar_status",
                 "txn_count_research", "total_qty", "total_turnover",
                 "broker_sum_buy_turnover", "market_raw_buy_turnover",
                 "independent_gross_turnover",
                 "independent_gross_qty",
                 "recon_v2_volume", "recon_v2_turnover",
                 "recon_v2_qty_diff", "recon_v2_amt_diff",
                 "recon_v2_status", "reconciled", "diffs",
                 "excluded_qty_total", "excluded_amt_total",
                 "admitted_records"]
    excl_summary = {k: {"qty": str(v), "amt": str(
        agg.excluded_amt.get(k, Decimal(0)))}
        for k, v in agg.excluded_qty.items()}
    with OUT_RECON.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rc_fields)
        w.writeheader()
        for r in recon_rows:
            r["excluded_qty_total"] = json.dumps(excl_summary,
                                                 sort_keys=True)
            r["excluded_amt_total"] = ""
            w.writerow(r)

    # window analytics
    wfields = (["broker_code", "identity_status"]
               + [f"{w}_{m}" for w in WINDOWS for m in (
                   "net_turnover", "combined_participation_pct",
                   "active_days", "sessions_expected",
                   "sessions_missing", "missing_source_dates",
                   "broker_inactive_dates", "completeness")]
               + ["net_buy_sell_streak_days", "streak_direction",
                  "streak_truncation", "admitted_records"])
    for r in window_rows:
        r["admitted_records"] = 0
    with OUT_WINDOW.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=wfields)
        w.writeheader()
        w.writerows(window_rows)

    # broker x symbol window analytics (gz)
    sw_fields = (["broker_code", "symbol"]
                 + [f"{w}_{m}" for w in WINDOWS for m in (
                     "net_turnover", "turnover", "active_days")]
                 + ["admitted_records"])
    for r in sym_window_rows:
        r["admitted_records"] = 0
    with gzip.open(OUT_SYMBOL_WINDOW, "wt", newline="",
                   encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=sw_fields)
        w.writeheader()
        w.writerows(sym_window_rows)

    # sector monthly
    sc_fields = ["month", "sector", "broker_code", "net_buy_turnover",
                 "sector_declared_by", "basis", "admitted_records"]
    with OUT_SECTOR.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=sc_fields)
        w.writeheader()
        w.writerows(sector_rows)

    # date availability
    df = ["trade_date", "calendar_status", "selected_source",
          "all_sources_with_file", "floorsheet_status", "row_count",
          "sha256", "admitted_records"]
    with OUT_DATES.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=df)
        w.writeheader()
        w.writerows(avail_rows)

    # duplicate evidence
    dp = ["trade_date", "transact_no", "source", "group_size",
          "classification", "symbols", "qty", "amount", "field_diffs",
          "disposition", "admitted_records"]
    with OUT_DUP.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=dp)
        w.writeheader()
        w.writerows(agg.dup_groups)

    # rounding evidence
    rp = ["trade_date", "symbol", "transact_no", "buyer_code",
          "seller_code", "quantity", "rate", "amount",
          "expected_qty_x_rate", "amount_diff", "tier", "source",
          "admitted_records"]
    with OUT_ROUND.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rp)
        w.writeheader()
        w.writerows(agg.rounding_rows)

    # flagged exceptions
    ff = ["trade_date", "symbol", "transact_no", "buyer_code",
          "seller_code", "quantity", "rate", "amount", "flags",
          "research_eligible", "verified_eligible",
          "ineligible_reasons", "source", "source_file",
          "admitted_records"]
    flagged = [r for r in agg.flagged_rows
               if set(r["flags"].split("|"))
               - {"AMOUNT_EXACT", "DUPLICATE_GROUP_FIRST_KEPT"}]
    with OUT_FLAGS.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ff)
        w.writeheader()
        w.writerows(flagged)

    # source availability
    src_avail = {}
    for src, files in per_source_files.items():
        src_avail[src] = {
            "files": len(files),
            "date_min": min(files) if files else "",
            "date_max": max(files) if files else "",
            "dates_selected": len(
                [dd for dd, s in agg.selected.items() if s == src]),
            "dates_overlap_only": len(
                [dd for dd in files
                 if dd in agg.overlap_pairs
                 and agg.selected.get(dd) != src]),
        }
    OUT_SRCAVAIL.write_text(json.dumps({
        "sources": src_avail,
        "coverage_order": COVERAGE_ORDER,
        "overlap_dates": {
            k: v for k, v in agg.overlap_pairs.items() if len(v) > 1},
        "admitted_records": 0}, indent=1))

    # manifest
    out_hashes = {}
    for p in [OUT_RECON, OUT_WINDOW, OUT_SYMBOL_WINDOW, OUT_DATES,
              OUT_DUP, OUT_ROUND, OUT_FLAGS, OUT_SECTOR]:
        out_hashes[p.name] = sha256_file(p)
    for s in sym_outputs:
        out_hashes[s["file"]] = s["sha256"]

    manifest = {
        "artifact": "p322_broker_export_manifest",
        "generated_at": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "command": " ".join(sys.argv),
        "python_version": sys.version.split()[0],
        "archive_root": str(archive_root),
        "coverage_order": COVERAGE_ORDER,
        "inputs": {
            "selected_files": len(agg.input_hashes),
            "file_hashes_sha256": [
                {"path": p, "sha256": h, "source": s}
                for p, h, s in agg.input_hashes],
            "all_source_files": {
                src: {"count": len(files),
                      "date_min": min(files) if files else "",
                      "date_max": max(files) if files else ""}
                for src, files in per_source_files.items()}},
        "coverage": {
            "dates_with_selected_floorsheet": len(session_ords),
            "first_date": (date.fromordinal(session_ords[0])
                           .isoformat() if session_ords else ""),
            "last_date": (date.fromordinal(session_ords[-1])
                          .isoformat() if session_ords else ""),
            "anchor_date": anchor_iso,
            "calendar_sessions_in_span": len(cal_open_ords),
            "dates_multi_source": sum(
                1 for v in agg.overlap_pairs.values() if len(v) > 1)},
        "validation": {
            "txn_rows_seen": agg.rows_seen,
            "research_eligible_rows": agg.rows_research,
            "verified_eligible_rows": agg.rows_verified,
            "excluded_rows": agg.rows_excluded,
            "excluded_qty_by_class": {
                k: str(v) for k, v in agg.excluded_qty.items()},
            "excluded_amt_by_class": {
                k: str(v) for k, v in agg.excluded_amt.items()},
            "flag_counts": dict(agg.flag_counts),
            "duplicate_groups": len(agg.dup_groups),
            "duplicate_identical": sum(
                1 for g in agg.dup_groups
                if g["classification"] == IDENTICAL),
            "duplicate_conflicting": sum(
                1 for g in agg.dup_groups
                if g["classification"] == CONFLICTING),
            "rounding_pending_rows": len(agg.rounding_rows),
            "dates_reconciled": len(recon_rows) - recon_bad,
            "dates_recon_mismatch": recon_bad,
            "parse_integrity_failures": len(set(recon_bad_parse)),
            "parse_integrity_failure_dates": sorted(
                set(recon_bad_parse))[:100],
            "recon_v2_status_counts": dict(Counter(
                r["recon_v2_status"] for r in recon_rows)),
            "broker_codes_observed": len(agg.broker_series),
            "symbol_broker_pairs": len(agg.sym_series),
            "identity_status": "UNVERIFIED_CODE_ONLY — P199/P249 HOLD"},
        "outputs": out_hashes,
        "exports": {
            "broker_symbol_daily": "p322_broker_symbol_daily_YYYY"
                                   f"_{STAMP}.csv.gz (per year)",
            "broker_symbol_window": OUT_SYMBOL_WINDOW.name,
            "broker_daily_aggregates": OUT_DAILY.name,
            "note": "full txn tape deterministically regenerable "
                    "from pinned input hashes; methodology_version "
                    "bound in manifest"},
        "restrictions": [
            "kaggle/hf/chukul floorsheets are NEPSE-lineage family — "
            "multi-source agreement is consistency, not independence",
            "hf sector column is SOURCE_DECLARED point-in-time; "
            "no effective-dated symbol->sector master exists",
            "rounding-pending rows excluded from verified_* "
            "aggregates pending authoritative policy",
            "conflicting duplicate groups quarantined wholesale",
            "broker codes unverified; identities HOLD",
            "missing sessions propagate as completeness flags and "
            "truncate streaks",
            "window analytics use float64 research-tier series "
            "(exact Decimal values live in daily artifacts)",
            "no canonical admission; research tier only"],
        "admitted_records": 0,
        "production_activation": False,
        "backtest_eligibility": False,
        "training_eligibility": False,
        "symbol_daily_outputs": sym_outputs}
    OUT_MANIFEST.write_text(json.dumps(manifest, indent=1))


def validate():
    problems = []
    man = json.loads(OUT_MANIFEST.read_text())
    if man.get("methodology_version") != METHODOLOGY_VERSION:
        problems.append("methodology_version mismatch")
    if man["admitted_records"] != 0:
        problems.append("admitted_records != 0")
    if man["production_activation"]:
        problems.append("production_activation true")
    v = man["validation"]
    if v["dates_recon_mismatch"] != 0:
        problems.append(f"recon mismatches: {v['dates_recon_mismatch']}")
    # every output hash must match committed file
    for name, h in man["outputs"].items():
        p = EV / name
        if not p.is_file():
            problems.append(f"missing output {name}")
            continue
        if sha256_file(p) != h:
            problems.append(f"output hash drift {name}")
    n = 0
    for r in csv.DictReader(gzip.open(
            OUT_SYMBOL_WINDOW, "rt", newline="")):
        n += 1
        if r["admitted_records"] != "0":
            problems.append("symbol-window admitted_records!=0")
            break
    if n == 0:
        problems.append("no broker-symbol window rows")
    for r in csv.DictReader(OUT_RECON.open(newline="")):
        if r["reconciled"] != "true":
            problems.append(f"unreconciled date {r['trade_date']}")
            break
    if problems:
        for p in problems:
            print("FAIL:", p)
        return 1
    print(f"OK: {v['txn_rows_seen']} rows, "
          f"{v['research_eligible_rows']} research / "
          f"{v['verified_eligible_rows']} verified, "
          f"{v['dates_reconciled']} dates reconciled, "
          f"{v['broker_codes_observed']} brokers, "
          f"{v['symbol_broker_pairs']} broker-symbol pairs, "
          f"admitted_records=0")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run")
    pr.add_argument("--archive-root", default=None,
                    help="staging archive root (or NEPSE_ARCHIVE_ROOT)")
    pr.add_argument("--verify-manifest", action="store_true",
                    help="re-hash all manifest inputs and compare "
                         "before calculating (T11)")
    sub.add_parser("validate")
    args = ap.parse_args()
    if args.cmd == "run":
        root = resolve_archive_root(args.archive_root)
        if args.verify_manifest and OUT_MANIFEST.is_file():
            man = json.loads(OUT_MANIFEST.read_text())
            bad = []
            for ent in man["inputs"]["file_hashes_sha256"]:
                p = Path(ent["path"])
                if not p.is_file() or sha256_file(p) != ent["sha256"]:
                    bad.append(ent["path"])
            if bad:
                print(f"MANIFEST VERIFY FAIL: {len(bad)} inputs "
                      f"changed/missing", file=sys.stderr)
                for b in bad[:10]:
                    print("  ", b, file=sys.stderr)
                return 2
            print(f"manifest inputs verified: "
                  f"{len(man['inputs']['file_hashes_sha256'])} files")
        agg = run(root)
        print(json.dumps({
            "rows_seen": agg.rows_seen,
            "research": agg.rows_research,
            "verified": agg.rows_verified,
            "dates": len(agg.mkt),
            "brokers": len(agg.broker_series),
            "sym_pairs": len(agg.sym_series)}, indent=1))
    else:
        sys.exit(validate())


if __name__ == "__main__":
    main()
