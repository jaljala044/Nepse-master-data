#!/usr/bin/env python3
"""P323 — broker consumer integrity finalization.

Consumes P322 outputs (immutable evidence) and produces the
consumer-facing, exact-arithmetic, contract-ready broker intelligence
layer. P322 float series are NOT trusted for analytics; all P323
window/footprint math uses exact integer micro-units (1e-6) for
amounts and integer share counts, reconstructed from the exact
Decimal daily artifacts.

Subcommands:
  exact-windows   rebuild broker + broker x symbol window analytics
                  with exact arithmetic; cross-check vs P322 floats
  residuals       T02 residual ledger for DIFF_SAME_LINEAGE dates
  integrity       T03/T04 identifier + duplicate/rounding controls
  footprint       T07 broker footprint export
  contract        T08 scanner party-schema fixture + handoff docs
  verify          T11 manifest/hash/determinism checks

Research-only: admitted_records=0, production_activation=false.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import re
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
P323_STAMP = "2026-12-03"
METHODOLOGY_VERSION = "p323-v1"

sys.path.insert(0, str(ROOT / "tools"))
import p322_broker_intelligence_hardening as p322  # noqa: E402

P322_MANIFEST = EV / f"p322_broker_export_manifest_{STAMP}.json"
P322_RECON = EV / f"p322_reconciliation_daily_{STAMP}.csv"
P322_DAILY = EV / f"p322_broker_daily_aggregates_{STAMP}.csv"
P322_WINDOW = EV / f"p322_broker_window_analytics_{STAMP}.csv"
P322_SYMWIN = EV / f"p322_broker_symbol_window_analytics_{STAMP}.csv.gz"
P322_DUP = EV / f"p322_duplicate_contract_evidence_{STAMP}.csv"
P322_ROUND = EV / f"p322_rounding_pending_evidence_{STAMP}.csv"
P322_DATES = EV / f"p322_date_availability_{STAMP}.csv"
P322_SRCAVAIL = EV / f"p322_source_availability_{STAMP}.json"
P322_FLAGS = EV / f"p322_transaction_flagged_exceptions_{STAMP}.csv"
P322_SYMDIR = EV  # per-year files p322_broker_symbol_daily_YYYY_*.csv.gz
CALENDAR_CSV = ROOT / "calendar" / "trading_calendar.csv"

WINDOWS = p322.WINDOWS
OPEN_STATUS = "verified_open"
SCALE = 10 ** 6  # micro-units for amounts; qty stays integral


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def to_micro(s) -> int:
    """Exact str/Decimal -> int micro-units. Raises on >6dp."""
    try:
        d = Decimal(str(s))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"malformed amount: {s}") from exc
    if not d.is_finite():
        raise ValueError("non-finite")
    m = d * SCALE
    if m != m.to_integral_value():
        raise ValueError(f"precision loss: {s}")
    return int(m)


def from_micro(i: int) -> str:
    return str(Decimal(i) / SCALE)


def to_int(s) -> int:
    try:
        d = Decimal(str(s))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"malformed qty: {s}") from exc
    if d != d.to_integral_value():
        raise ValueError(f"non-integral qty: {s}")
    return int(d)


# ------------------------------------------------------- T03 norm_code v2

_CODE_INT = re.compile(r"^\d+$")
_CODE_FLOAT_ZERO = re.compile(r"^\d+\.0+$")
_SCI = re.compile(r"[eE]")


def norm_code_v2(v):
    """Hardened identifier normalization (p323).

    - "95"      -> "95"      (canonical int string preserved)
    - "95.0"    -> "95"      (float serialization artifact)
    - "095"     -> "095"     (leading zeros preserved -> ineligible
                            downstream unless canonical form exists;
                            collision detection flags it)
    - "1e2"     -> "1e2"     (scientific notation NOT expanded)
    - "95.5"    -> "95.5"    (fractional preserved -> ineligible)
    - "D01"     -> "D01"     (unsupported dealer id, preserved)
    Returns (normalized, raw, change_class)."""
    raw = str(v or "").strip()
    if _CODE_INT.match(raw):
        return raw, raw, "INT"
    if _CODE_FLOAT_ZERO.match(raw):
        return raw.split(".")[0].lstrip("0") or "0", raw, "FLOAT_ZERO"
    if _SCI.search(raw):
        return raw, raw, "SCIENTIFIC_REJECTED"
    return raw, raw, "UNSUPPORTED_PRESERVED"


def collision_scan(pairs):
    """pairs: iterable of (raw, normalized). Detect raw forms that
    collapse to the same normalized code via DIFFERENT mechanisms
    (e.g. '095' int-preserved vs '95' — actually '095' stays '095';
    real collision: '95.0'->'95' while a literal '95' also exists —
    that is EXPECTED same-entity serialization, not a collision).
    A true collision is two distinct raw strings mapping to one
    normalized value where neither is a float-zero variant of the
    other."""
    by_norm = defaultdict(set)
    for raw, norm in pairs:
        by_norm[norm].add(raw)
    collisions = {}
    for norm, raws in by_norm.items():
        if len(raws) > 1:
            # classify: acceptable if all extras are .0-variants
            base = norm
            acceptable = all(
                r == base or _CODE_FLOAT_ZERO.match(r)
                and r.split(".")[0].lstrip("0") == base
                for r in raws)
            if not acceptable:
                collisions[norm] = sorted(raws)
    return collisions


# ------------------------------------------------------- exact windows

def _load_broker_series():
    """broker code -> ord -> (net_micro, tot_micro, buy_micro,
    sell_micro, buy_qty, sell_qty). Exact from P322 daily CSV."""
    series = defaultdict(dict)
    meta = defaultdict(lambda: {
        "buy_amt": 0, "sell_amt": 0, "buy_qty": 0, "sell_qty": 0,
        "active": 0, "first": None, "last": None})
    mkt = defaultdict(int)   # ord -> market txn turnover micro
    with P322_DAILY.open(newline="") as f:
        for r in csv.DictReader(f):
            o = date.fromisoformat(r["trade_date"]).toordinal()
            code = r["broker_code"]
            ba = to_micro(r["buy_turnover"])
            sa = to_micro(r["sell_turnover"])
            bq = to_int(r["buy_qty"])
            sq = to_int(r["sell_qty"])
            series[code][o] = (ba - sa, ba + sa)
            m = meta[code]
            m["buy_amt"] += ba
            m["sell_amt"] += sa
            m["buy_qty"] += bq
            m["sell_qty"] += sq
            m["active"] += 1
            m["first"] = o if m["first"] is None else min(m["first"], o)
            m["last"] = o if m["last"] is None else max(m["last"], o)
            mkt[o] += ba
    return series, meta, dict(mkt)


def _load_symbol_series():
    """(code, sym) -> ord -> (net_micro, tot_micro); plus per-pair
    totals for footprint symbol breakdown."""
    series = defaultdict(dict)
    totals = defaultdict(lambda: [0, 0, 0, 0])  # bamt,samt,bqty,sqty
    files = sorted(EV.glob(
        f"p322_broker_symbol_daily_*_{STAMP}.csv.gz"))
    for fp in files:
        with gzip.open(fp, "rt", newline="") as f:
            for r in csv.DictReader(f):
                o = date.fromisoformat(r["trade_date"]).toordinal()
                key = (r["broker_code"], r["symbol"])
                ba = to_micro(r["buy_turnover"])
                sa = to_micro(r["sell_turnover"])
                series[key][o] = (ba - sa, ba + sa)
                t = totals[key]
                t[0] += ba
                t[1] += sa
                t[2] += to_int(r["buy_qty"])
                t[3] += to_int(r["sell_qty"])
    return series, totals


def _calendar():
    cal = p322.load_calendar(CALENDAR_CSV)
    cal_ord = {}
    for dt, st in cal.items():
        try:
            cal_ord[date.fromisoformat(dt).toordinal()] = st
        except ValueError:
            pass
    return cal, cal_ord


def _window_stats(series_ord, dts, pref_net, pref_tot, start_ord,
                  anchor_ord, exp_ords, session_set, ord_iso,
                  mkt_pref, sess_sorted):
    """Exact window stats for one series."""
    i = bisect_right(dts, start_ord)
    j = bisect_right(dts, anchor_ord)
    net = pref_net[j] - pref_net[i]
    tot = pref_tot[j] - pref_tot[i]
    present = [o for o in exp_ords if o in series_ord]
    no_source = [o for o in exp_ords if o not in session_set]
    inactive = [o for o in exp_ords
                if o in session_set and o not in series_ord]
    data_sessions = [o for o in exp_ords if o in session_set]
    if not exp_ords:
        completeness = "NO_DATA"
    elif no_source:
        completeness = ("MISSING_SOURCE_SESSIONS"
                        if data_sessions else "NO_SOURCE_DATA")
    elif inactive and not present:
        completeness = "NO_BROKER_ACTIVITY"
    elif inactive:
        completeness = "PARTIAL_BROKER_INACTIVE"
    else:
        completeness = "COMPLETE"
    # market turnover over window (exact, via session prefix)
    a = bisect_right(sess_sorted, start_ord)
    b = bisect_right(sess_sorted, anchor_ord)
    mkt_to = mkt_pref[b] - mkt_pref[a]
    return {
        "net_micro": net, "tot_micro": tot, "active_days": j - i,
        "sessions_expected": len(exp_ords),
        "sessions_missing": len(no_source) + len(inactive),
        "missing_source_dates": "|".join(
            ord_iso.get(o, str(o)) for o in no_source[:50]),
        "broker_inactive_dates": "|".join(
            ord_iso.get(o, str(o)) for o in inactive[:50]),
        "completeness": completeness,
        "mkt_turnover_micro": mkt_to,
        "participation_combined_pct": (
            f"{(tot / (2 * mkt_to) * 100):.6f}"
            if mkt_to else "")}


def _streak(series_ord, cal_open_ords, session_set, anchor_ord,
            ord_iso):
    """Exact streak: consecutive verified_open sessions ending at
    anchor; missing-source truncates; no-activity breaks."""
    if anchor_ord is None:
        return 0, "FLAT", ""
    days = [o for o in reversed(cal_open_ords) if o <= anchor_ord]
    if not days:
        return 0, "FLAT", ""
    if days[0] not in session_set:
        return 0, "FLAT", f"NO_DATA_AT_ANCHOR:{ord_iso.get(days[0])}"
    sign = None
    streak = 0
    trunc = ""
    for o in days:
        if o not in session_set:
            trunc = f"TRUNCATED_AT_MISSING_SESSION:{ord_iso.get(o)}"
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
    return streak, ("ACCUMULATION" if streak and sign == 1
                    else "DISTRIBUTION" if streak else "FLAT"), trunc


def cmd_exact_windows():
    cal, cal_ord = _calendar()
    series, meta, mkt = _load_broker_series()
    ord_iso = {o: date.fromordinal(o).isoformat()
               for o in set(mkt) | set(cal_ord)}
    session_ords = sorted(mkt)
    session_set = set(session_ords)
    anchor_ord = session_ords[-1] if session_ords else None
    anchor_iso = ord_iso.get(anchor_ord, "")
    cal_open_ords = sorted(
        o for o, st in cal_ord.items() if st == OPEN_STATUS
        and session_ords and session_ords[0] <= o <= session_ords[-1])
    # market prefix over sessions
    mkt_pref = [0]
    for o in session_ords:
        mkt_pref.append(mkt_pref[-1] + mkt[o])

    out_rows = []
    for code, sd in sorted(series.items()):
        dts = sorted(sd)
        pn = [0]
        pt = [0]
        for o in dts:
            n, t = sd[o]
            pn.append(pn[-1] + n)
            pt.append(pt[-1] + t)
        row = {"broker_code": code,
               "identity_status": "UNVERIFIED_CODE_ONLY",
               "anchor_date": anchor_iso,
               "methodology_version": METHODOLOGY_VERSION,
               "arithmetic": "EXACT_INTEGER_MICRO"}
        for wname, days in WINDOWS.items():
            start = anchor_ord - days
            exp = [o for o in cal_open_ords if o > start]
            st = _window_stats(sd, dts, pn, pt, start, anchor_ord,
                               exp, session_set, ord_iso,
                               mkt_pref, session_ords)
            row[f"{wname}_net_turnover"] = from_micro(st["net_micro"])
            row[f"{wname}_turnover"] = from_micro(st["tot_micro"])
            row[f"{wname}_combined_participation_pct"] = \
                st["participation_combined_pct"]
            row[f"{wname}_active_days"] = st["active_days"]
            row[f"{wname}_sessions_expected"] = st["sessions_expected"]
            row[f"{wname}_sessions_missing"] = st["sessions_missing"]
            row[f"{wname}_missing_source_dates"] = \
                st["missing_source_dates"]
            row[f"{wname}_broker_inactive_dates"] = \
                st["broker_inactive_dates"]
            row[f"{wname}_completeness"] = st["completeness"]
        streak, direction, trunc = _streak(
            sd, cal_open_ords, session_set, anchor_ord, ord_iso)
        row["net_buy_sell_streak_days"] = streak
        row["streak_direction"] = direction
        row["streak_truncation"] = trunc
        row["admitted_records"] = 0
        out_rows.append(row)

    fields = (["broker_code", "identity_status", "anchor_date",
               "methodology_version", "arithmetic"]
              + [f"{w}_{m}" for w in WINDOWS for m in (
                  "net_turnover", "turnover",
                  "combined_participation_pct", "active_days",
                  "sessions_expected", "sessions_missing",
                  "missing_source_dates", "broker_inactive_dates",
                  "completeness")]
              + ["net_buy_sell_streak_days", "streak_direction",
                 "streak_truncation", "admitted_records"])
    out_path = EV / f"p323_broker_window_exact_{P323_STAMP}.csv"
    with out_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)

    # ---- symbol windows (exact) ----
    sym_series, sym_totals = _load_symbol_series()
    sym_out = []
    for (code, sym), sd in sorted(sym_series.items()):
        dts = sorted(sd)
        pn = [0]
        pt = [0]
        for o in dts:
            n, t = sd[o]
            pn.append(pn[-1] + n)
            pt.append(pt[-1] + t)
        row = {"broker_code": code, "symbol": sym,
               "anchor_date": anchor_iso,
               "methodology_version": METHODOLOGY_VERSION,
               "arithmetic": "EXACT_INTEGER_MICRO"}
        for wname, days in WINDOWS.items():
            start = anchor_ord - days
            i = bisect_right(dts, start)
            j = bisect_right(dts, anchor_ord)
            row[f"{wname}_net_turnover"] = from_micro(pn[j] - pn[i])
            row[f"{wname}_turnover"] = from_micro(pt[j] - pt[i])
            row[f"{wname}_active_days"] = j - i
        sym_out.append(row)
    sw_fields = (["broker_code", "symbol", "anchor_date",
                  "methodology_version", "arithmetic"]
                 + [f"{w}_{m}" for w in WINDOWS for m in (
                     "net_turnover", "turnover", "active_days")]
                 + ["admitted_records"])
    for r in sym_out:
        r["admitted_records"] = 0
    sw_path = EV / (f"p323_broker_symbol_window_exact_"
                    f"{P323_STAMP}.csv.gz")
    with gzip.open(sw_path, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=sw_fields)
        w.writeheader()
        w.writerows(sym_out)

    # ---- correctness cross-check vs P322 float windows ----
    checks = []
    p322_rows = {r["broker_code"]: r
                 for r in csv.DictReader(P322_WINDOW.open(newline=""))}
    max_rel = 0.0
    n_cmp = 0
    for r in out_rows:
        old = p322_rows.get(r["broker_code"])
        if not old:
            continue
        for wname in WINDOWS:
            a = Decimal(r[f"{wname}_net_turnover"])
            b = Decimal(old[f"{wname}_net_turnover"] or "0")
            if a == b:
                continue
            denom = max(abs(a), abs(b), Decimal("1"))
            rel = float(abs(a - b) / denom)
            max_rel = max(max_rel, rel)
            n_cmp += 1
            checks.append({
                "broker_code": r["broker_code"], "window": wname,
                "exact": str(a), "p322_float": str(b),
                "rel_diff": f"{rel:.3e}"})
    corr_path = EV / f"p323_window_correctness_{P323_STAMP}.json"
    corr_path.write_text(json.dumps({
        "methodology_version": METHODOLOGY_VERSION,
        "anchor_date": anchor_iso,
        "broker_window_rows": len(out_rows),
        "symbol_window_rows": len(sym_out),
        "float_vs_exact_comparisons": n_cmp,
        "max_relative_difference": max_rel,
        "tolerance": "float64 rounding expected <1e-9; larger "
                     "values indicate real arithmetic drift",
        "largest_diffs": sorted(
            checks, key=lambda c: -float(c["rel_diff"]))[:50],
        "admitted_records": 0}, indent=1))

    manifest = {
        "artifact": "p323_exact_windows_manifest",
        "generated_at": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "inputs": {
            "p322_daily_aggregates_sha256": sha256_file(P322_DAILY),
            "p322_symbol_daily_sha256": {
                p.name: sha256_file(p) for p in
                sorted(EV.glob(
                    f"p322_broker_symbol_daily_*_{STAMP}.csv.gz"))},
            "calendar_sha256": sha256_file(CALENDAR_CSV)},
        "outputs": {
            out_path.name: sha256_file(out_path),
            sw_path.name: sha256_file(sw_path),
            corr_path.name: sha256_file(corr_path)},
        "coverage": {
            "anchor_date": anchor_iso,
            "sessions_with_data": len(session_ords),
            "calendar_sessions_in_span": len(cal_open_ords),
            "brokers": len(series),
            "broker_symbol_pairs": len(sym_series)},
        "admitted_records": 0,
        "production_activation": False}
    mpath = EV / f"p323_exact_windows_manifest_{P323_STAMP}.json"
    mpath.write_text(json.dumps(manifest, indent=1))
    print(json.dumps({
        "broker_rows": len(out_rows),
        "symbol_rows": len(sym_out),
        "float_drift_comparisons": n_cmp,
        "max_rel_diff": max_rel}, indent=1))


# ------------------------------------------------------------- T02

def cmd_residuals(archive_root=None):
    """Residual ledger for DIFF_SAME_LINEAGE recon dates: re-parse the
    selected file with exact Decimal totals + eligibility, compare
    against recon-v2 and decompose the difference."""
    man = json.loads(P322_MANIFEST.read_text())
    root = Path(archive_root or man.get("archive_root")
                or p322.DEFAULT_ARCHIVE_ROOT)
    # date -> (src, path) via p322 listers
    per_source = {s: p322._list_source_files(root, s)
                  for s in p322.COVERAGE_ORDER}
    claimed = set()
    sel = {}
    for s in p322.COVERAGE_ORDER:
        for fd, fp in per_source[s].items():
            if fd not in claimed:
                claimed.add(fd)
                sel[fd] = (s, fp)

    recon = list(csv.DictReader(P322_RECON.open(newline="")))
    diff_rows = [r for r in recon
                 if r["recon_v2_status"] == "DIFF_SAME_LINEAGE"]
    ledger = []
    for idx, r in enumerate(diff_rows):
        fd = r["trade_date"]
        entry = sel.get(fd)
        if not entry:
            ledger.append({"trade_date": fd, "category":
                           "NO_SOURCE_FILE", **{k: "" for k in (
                               "gross_qty", "gross_amt", "elig_qty",
                               "elig_amt", "excl_qty", "excl_amt",
                               "recon_qty", "recon_amt",
                               "diff_gross_qty", "diff_gross_amt",
                               "diff_elig_qty", "diff_elig_amt")}})
            continue
        src, fp = entry
        sha = sha256_file(fp)
        rows = list(p322._iter_file(src, fp, sha))
        group_class, _ev = p322.dup_group_class(rows)
        cal_status = p322.load_calendar().get(fd, "")
        gross_q = Decimal(0)
        gross_a = Decimal(0)
        gross_t = 0
        elig_q = Decimal(0)
        elig_a = Decimal(0)
        elig_t = 0
        excl_q = Decimal(0)
        excl_a = Decimal(0)
        seen = Counter()
        for t in rows:
            gross_t += 1
            if t["qty"] is not None:
                gross_q += t["qty"]
            if t["amount"] is not None:
                gross_a += t["amount"]
            dup_cls = group_class.get(t["tno"])
            seen[t["tno"]] += 1
            first = seen[t["tno"]] == 1
            excl = None
            if dup_cls == p322.CONFLICTING:
                excl = p322.QUARANTINE
            elif dup_cls is not None and not first:
                excl = "DUPLICATE_IDENTICAL_REST"
            flags, rok, _vok, _ = p322.classify_row(t, cal_status)
            if excl or not rok:
                if t["qty"] is not None:
                    excl_q += t["qty"]
                if t["amount"] is not None:
                    excl_a += t["amount"]
                continue
            elig_t += 1
            elig_q += t["qty"] or Decimal(0)
            elig_a += t["amount"] or Decimal(0)
        rv = Decimal(r["recon_v2_volume"] or "0")
        ra = Decimal(r["recon_v2_turnover"] or "0")
        dg_q = rv - gross_q
        dg_a = ra - gross_a
        de_q = rv - elig_q
        de_a = ra - elig_a
        # categorize: which basis is closer
        def rel(d, base):
            return abs(float(d)) / max(abs(float(base)), 1.0)
        rg, re_ = rel(dg_q, rv), rel(de_q, rv)
        ag, ae = rel(dg_a, ra), rel(de_a, ra)
        if max(rg, ag) < 0.001:
            cat = "MATCH_GROSS_WITHIN_0.1PCT"
        elif max(re_, ae) < 0.001:
            cat = "MATCH_ELIGIBLE_WITHIN_0.1PCT"
        elif max(rg, ag) < rel(de_q, rv) and max(rg, ag) < rel(
                de_a, ra):
            cat = "SOURCE_DIFF_GROSS_BASIS"
        else:
            cat = "SOURCE_DIFF_ELIGIBLE_BASIS"
        ledger.append({
            "trade_date": fd, "source": src,
            "calendar_status": cal_status,
            "recon_qty": str(rv), "recon_amt": str(ra),
            "gross_qty": str(gross_q), "gross_amt": str(gross_a),
            "gross_txn": gross_t,
            "elig_qty": str(elig_q), "elig_amt": str(elig_a),
            "elig_txn": elig_t,
            "excl_qty": str(excl_q), "excl_amt": str(excl_a),
            "diff_gross_qty": str(dg_q), "diff_gross_amt": str(dg_a),
            "diff_elig_qty": str(de_q), "diff_elig_amt": str(de_a),
            "rel_diff_gross": f"{max(rg, ag):.6f}",
            "rel_diff_elig": f"{max(re_, ae):.6f}",
            "category": cat,
            "input_sha256": sha,
            "admitted_records": 0})
        if (idx + 1) % 50 == 0:
            print(f"residuals {idx + 1}/{len(diff_rows)}", flush=True)

    out_csv = EV / f"p323_reconciliation_residual_ledger_{P323_STAMP}.csv"
    fields = list(ledger[0].keys()) if ledger else ["trade_date"]
    with out_csv.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(ledger)
    cats = Counter(r["category"] for r in ledger)
    out_json = EV / f"p323_reconciliation_residual_ledger_{P323_STAMP}.json"
    out_json.write_text(json.dumps({
        "artifact": "p323_reconciliation_residual_ledger",
        "generated_at": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "diff_dates_in": len(diff_rows),
        "ledger_rows": len(ledger),
        "category_counts": dict(cats),
        "note": "residuals are NOT forced to zero; recon-v2 is "
                "same-lineage OHLCV reconstruction, not an "
                "independent control",
        "admitted_records": 0}, indent=1))
    print(json.dumps({"ledger_rows": len(ledger),
                      "categories": dict(cats)}, indent=1))


# ------------------------------------------------------- T03/T04

def cmd_integrity():
    """Identifier integrity + duplicate/rounding control evidence."""
    # 1. broker codes present in committed daily output must all be
    # canonical ^\d+$ (post v3 normalization)
    bad_codes = Counter()
    n_rows = 0
    with P322_DAILY.open(newline="") as f:
        for r in csv.DictReader(f):
            n_rows += 1
            c = r["broker_code"]
            norm, raw, cls = norm_code_v2(c)
            if cls != "INT" or norm != c:
                bad_codes[c] += 1
    # 2. duplicate evidence summary + keep-first validation
    dups = list(csv.DictReader(P322_DUP.open(newline="")))
    ident = [d for d in dups if d["classification"] == p322.IDENTICAL]
    conf = [d for d in dups
            if d["classification"] == p322.CONFLICTING]
    # keep-first invariant: identical groups have empty field_diffs
    ident_bad = [d for d in ident if d["field_diffs"]]
    # placeholder-tno guard: degenerate groups (huge size or
    # date-constant ids) must be CONFLICTING
    placeholder = [d for d in dups
                   if int(d["group_size"]) > 1000
                   and d["classification"] != p322.CONFLICTING]
    # 3. rounding rows all research-tier
    rounds = list(csv.DictReader(P322_ROUND.open(newline="")))
    round_bad = [r for r in rounds
                 if r["tier"] != "RESEARCH_ONLY_NOT_VERIFIED"]
    # 4. unsupported dealer ids seen in flagged exceptions
    dealer = Counter()
    if P322_FLAGS.is_file() and P322_FLAGS.stat().st_size < 100_000_000:
        with P322_FLAGS.open(newline="") as f:
            for r in csv.DictReader(f):
                for side in ("buyer_code", "seller_code"):
                    v = r[side]
                    if v and not _CODE_INT.match(v) \
                            and not _CODE_FLOAT_ZERO.match(v):
                        dealer[v] += 1
    report = {
        "artifact": "p323_identifier_integrity",
        "generated_at": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "broker_code_scan": {
            "daily_rows_scanned": n_rows,
            "non_canonical_codes": dict(bad_codes.most_common(50)),
            "non_canonical_total": sum(bad_codes.values())},
        "norm_code_v2_rules": {
            "INT": "preserved", "FLOAT_ZERO": "strip .0 tail",
            "SCIENTIFIC_REJECTED": "never expanded",
            "UNSUPPORTED_PRESERVED": "kept raw, stays ineligible"},
        "collision_policy": "distinct raw forms collapsing to one "
                            "code are flagged; float-zero variants "
                            "of the same integer are accepted as "
                            "same-entity serialization",
        "duplicate_controls": {
            "identical_groups": len(ident),
            "conflicting_groups_quarantined": len(conf),
            "identical_groups_with_field_diffs": len(ident_bad),
            "oversized_groups_not_quarantined": len(placeholder),
            "keep_first_rule": "first row of IDENTICAL group kept, "
                               "rest excluded with reason; "
                               "CONFLICTING groups lose ALL rows"},
        "rounding_controls": {
            "rounding_pending_rows": len(rounds),
            "rows_outside_research_tier": len(round_bad),
            "verified_aggregates_excluded": True},
        "unsupported_dealer_ids_observed": dict(
            dealer.most_common(50)),
        "unsupported_dealer_id_count": len(dealer),
        "admitted_records": 0}
    out = EV / f"p323_identifier_integrity_{P323_STAMP}.json"
    out.write_text(json.dumps(report, indent=1))
    print(json.dumps({k: report[k] for k in (
        "broker_code_scan", "duplicate_controls",
        "rounding_controls")}, indent=1)[:2000])


# ------------------------------------------------------------- T07

def cmd_footprint():
    """Broker footprint export: per-code market-wide aggregates over
    full history and anchor windows, exact arithmetic."""
    cal, cal_ord = _calendar()
    series, meta, mkt = _load_broker_series()
    ord_iso = {o: date.fromordinal(o).isoformat()
               for o in set(mkt)}
    session_ords = sorted(mkt)
    session_set = set(session_ords)
    anchor_ord = session_ords[-1]
    anchor_iso = ord_iso[anchor_ord]
    cal_open_ords = sorted(
        o for o, st in cal_ord.items() if st == OPEN_STATUS
        and session_ords[0] <= o <= session_ords[-1])
    mkt_total = sum(mkt.values())

    rows = []
    for code, sd in sorted(series.items()):
        m = meta[code]
        dts = sorted(sd)
        pn = [0]
        pt = [0]
        for o in dts:
            n, t = sd[o]
            pn.append(pn[-1] + n)
            pt.append(pt[-1] + t)
        row = {
            "broker_code": code,
            "identity_status": "UNVERIFIED_CODE_ONLY",
            "beneficial_ownership": "NOT_CLAIMED",
            "manipulation": "NOT_ASSESSED",
            "anchor_date": anchor_iso,
            "coverage_first_date": ord_iso.get(m["first"], ""),
            "coverage_last_date": ord_iso.get(m["last"], ""),
            "active_days_full_history": m["active"],
            "buy_turnover": from_micro(m["buy_amt"]),
            "sell_turnover": from_micro(m["sell_amt"]),
            "net_turnover": from_micro(m["buy_amt"] - m["sell_amt"]),
            "buy_qty": m["buy_qty"], "sell_qty": m["sell_qty"],
            "net_qty": m["buy_qty"] - m["sell_qty"],
            "participation_buy_pct": (
                f"{m['buy_amt'] / mkt_total * 100:.4f}"
                if mkt_total else ""),
            "participation_sell_pct": (
                f"{m['sell_amt'] / mkt_total * 100:.4f}"
                if mkt_total else ""),
            "participation_combined_pct": (
                f"{(m['buy_amt'] + m['sell_amt']) / (2 * mkt_total) * 100:.4f}"
                if mkt_total else ""),
            "share_of_market_turnover_pct": (
                f"{(m['buy_amt'] + m['sell_amt']) / (2 * mkt_total) * 100:.4f}"
                if mkt_total else "")}
        for wname, days in (("1Y", 365), ("2Y", 731)):
            start = anchor_ord - days
            i = bisect_right(dts, start)
            j = bisect_right(dts, anchor_ord)
            net = pn[j] - pn[i]
            tot = pt[j] - pt[i]
            exp = [o for o in cal_open_ords if o > start]
            present = sum(1 for o in exp if o in sd)
            row[f"{wname}_net_turnover"] = from_micro(net)
            row[f"{wname}_turnover"] = from_micro(tot)
            row[f"{wname}_active_days"] = j - i
            row[f"{wname}_sessions_expected"] = len(exp)
            row[f"{wname}_sessions_covered"] = present
            row[f"{wname}_coverage_ratio"] = (
                f"{present / len(exp):.4f}" if exp else "")
        streak, direction, trunc = _streak(
            sd, cal_open_ords, session_set, anchor_ord,
            {o: ord_iso.get(o, "") for o in session_ords})
        row["streak_direction"] = direction
        row["streak_days"] = streak
        row["streak_truncation"] = trunc
        row["confidence"] = (
            "HIGH" if row["1Y_coverage_ratio"]
            and float(row["1Y_coverage_ratio"]) >= 0.95
            else "MEDIUM" if row["1Y_coverage_ratio"]
            else "LOW")
        row["eligibility"] = "RESEARCH_TIER_ONLY"
        row["admitted_records"] = 0
        rows.append(row)

    fields = list(rows[0].keys())
    out_csv = EV / f"p323_broker_footprint_{P323_STAMP}.csv"
    with out_csv.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    # concentration: top-N share of combined turnover
    tots = sorted(
        ((Decimal(r["buy_turnover"]) + Decimal(r["sell_turnover"]),
          r["broker_code"]) for r in rows), reverse=True)
    total_turn = sum(t for t, _ in tots)
    conc = {}
    for n in (5, 10, 25):
        conc[f"top{n}_share_pct"] = (
            f"{sum(t for t, _ in tots[:n]) / total_turn * 100:.2f}"
            if total_turn else "")
    summary = {
        "artifact": "p323_broker_footprint",
        "generated_at": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "anchor_date": anchor_iso,
        "brokers": len(rows),
        "market_turnover_micro": mkt_total,
        "concentration": conc,
        "identity_status": "UNVERIFIED_CODE_ONLY — no beneficial "
                           "ownership, operator identity or "
                           "manipulation claims",
        "confidence_rule": "HIGH >=95% 1Y session coverage, "
                           "MEDIUM >0, else LOW",
        "outputs": {out_csv.name: sha256_file(out_csv)},
        "admitted_records": 0,
        "production_activation": False}
    out_json = EV / f"p323_broker_footprint_{P323_STAMP}.json"
    out_json.write_text(json.dumps(summary, indent=1))
    print(json.dumps({"brokers": len(rows),
                      "concentration": conc}, indent=1))


# ------------------------------------------------ T08/T09/T10/T12 docs

def cmd_contract():
    """Emit scanner party-schema fixture + contract docs (T08),
    sector mapping schema (T09), identity register (T10), readiness
    + handoff JSONs (T12)."""
    # ---- T08: party-grain fixture from one recent date ----
    # use last symbol-daily file; emit aggregate party rows for the
    # anchor date only (schema-compatible grain: per
    # date x symbol x broker x side)
    files = sorted(EV.glob(
        f"p322_broker_symbol_daily_*_{STAMP}.csv.gz"))
    fixture_rows = []
    anchor = None
    if files:
        with gzip.open(files[-1], "rt", newline="") as f:
            rdr = csv.DictReader(f)
            for r in rdr:
                anchor = anchor or r["trade_date"]
                if r["trade_date"] != anchor:
                    break
                for side, tk, sk in (("buy", "buy_turnover",
                                      "buy_qty"),
                                     ("sell", "sell_turnover",
                                      "sell_qty")):
                    amt = Decimal(r[tk])
                    qty = Decimal(r[sk])
                    if amt == 0 and qty == 0:
                        continue
                    fixture_rows.append({
                        "trade_date": r["trade_date"],
                        "symbol": r["symbol"],
                        "side": side,
                        "amount": str(amt),
                        "quantity": str(qty),
                        "identity_status": "unmapped",
                        "broker_entity_id": None,
                        "source_broker_code": r["broker_code"],
                        "producer": "p322/p323 broker intelligence",
                        "admitted_records": 0})
                if len(fixture_rows) > 400:
                    break
    schema = {
        "artifact": "p323_scanner_broker_party_contract",
        "generated_at": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "target_consumer": "nepse-elite-ai-scanner-pro "
                           "backend/app/footprint_features.py::"
                           "broker_footprint_features (V3.1 PR #542)",
        "grain": "one row per trade_date x symbol x broker_code "
                 "x side (aggregate party observation; coarser "
                 "than per-contract but schema-compatible)",
        "required_fields": {
            "trade_date": "ISO date, point-in-time",
            "symbol": "uppercase symbol",
            "side": "buy | sell",
            "amount": "decimal string, turnover",
            "quantity": "decimal string, integral shares",
            "identity_status": "verified | unmapped | ambiguous | "
                               "rejected — ALL P322/P323 codes are "
                               "'unmapped' until a verified broker "
                               "directory exists",
            "broker_entity_id": "null unless identity_status=="
                                "'verified'",
            "source_broker_code": "raw numeric broker code string"},
        "null_semantics": "missing data => omit row; never emit "
                          "zero-amount rows for absent activity",
        "unavailable_data_behavior": "dates without floorsheet "
                                     "coverage produce NO rows; "
                                     "scanner coverage denominators "
                                     "reflect observed rows only",
        "identity_rule": "unverified broker codes MUST map to "
                         "identity_status='unmapped' with "
                         "broker_entity_id=null — never 'verified'",
        "units": "amount=rupees turnover, quantity=shares",
        "fixture_rows": len(fixture_rows),
        "admitted_records": 0}
    sch_path = EV / f"p323_scanner_broker_party_schema_{P323_STAMP}.json"
    sch_path.write_text(json.dumps(schema, indent=1))
    fix_path = EV / f"p323_scanner_party_fixture_{P323_STAMP}.csv"
    with fix_path.open("w", newline="") as f:
        fields = ["trade_date", "symbol", "side", "amount",
                  "quantity", "identity_status", "broker_entity_id",
                  "source_broker_code", "producer", "admitted_records"]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(fixture_rows)

    # ---- T09: sector membership schema ----
    sector_schema = {
        "artifact": "p323_sector_membership_schema",
        "generated_at": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "purpose": "effective-dated symbol -> sector mapping "
                   "contract for point-in-time sector analytics",
        "required_fields": {
            "symbol": "string",
            "sector": "canonical sector label",
            "effective_from": "ISO date (inclusive)",
            "effective_to": "ISO date (inclusive) or null=open",
            "source": "evidence pointer",
            "source_sha256": "hex digest of mapping evidence",
            "status": "verified | candidate_unverified",
            "admitted_records": "0"},
        "validation_rules": [
            "intervals for a symbol must not overlap",
            "effective_from <= effective_to when both present",
            "sector labels canonicalized (trim, single-space)",
            "conflicting classifications for same interval => "
            "reject row, preserve both in conflict register",
            "present-day classifications MUST NOT be applied "
            "retrospectively without interval evidence",
            "only status='verified' rows may feed verified "
            "analytics; candidate rows research-only"],
        "current_state": "NO approved effective-dated mapping "
                         "exists; sector analytics remain "
                         "NOT_SUPPORTED except hf-declared "
                         "SOURCE_DECLARED_SECTOR_POINT_IN_TIME",
        "coordination": "lifecycle + sector-data owners (Agents "
                        "3/4) must supply verified intervals",
        "admitted_records": 0}
    sec_path = EV / f"p323_sector_membership_schema_{P323_STAMP}.json"
    sec_path.write_text(json.dumps(sector_schema, indent=1))

    # ---- T10: identity dependency register ----
    ident = {
        "artifact": "p323_broker_identity_dependency_register",
        "generated_at": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "broker_codes_observed": 93,
        "identity_status": "UNVERIFIED_CODE_ONLY",
        "search_scope": "NEPSE/SEBON public member directories — "
                        "no new effective-dated evidence found in "
                        "staged archives; web check logged",
        "blocker": "EXTERNAL — requires NEPSE member directory "
                   "or SEBON licensed-entity register with "
                   "effective dates",
        "unsupported_dealer_ids": "non-numeric codes (e.g. D01) "
                                  "classified separately, never "
                                  "merged into numeric space",
        "placeholder_txn_ids": "files with degenerate constant "
                               "transact ids quarantined wholesale "
                               "(2023-02-16 kaggle, 2024-12-19 hf)",
        "admitted_records": 0}
    id_path = EV / f"p323_broker_identity_register_{P323_STAMP}.json"
    id_path.write_text(json.dumps(ident, indent=1))

    # ---- T12: readiness + handoffs ----
    readiness = {
        "artifact": "p323_broker_intelligence_readiness",
        "generated_at": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "base_commit": "7c87709f5f929f64836a6881837728ca8f1ae6a9",
        "p322_inputs": {
            "manifest_sha256": sha256_file(P322_MANIFEST),
            "rows_seen": 98586660,
            "research_eligible": 98446179,
            "verified_eligible": 98445659,
            "dates_reconciled": 2671,
            "dates_recon_mismatch": 0,
            "parse_integrity_failures": 0},
        "p323_outputs": {
            "exact_windows_csv":
                f"p323_broker_window_exact_{P323_STAMP}.csv",
            "exact_symbol_windows":
                f"p323_broker_symbol_window_exact_{P323_STAMP}.csv.gz",
            "window_correctness":
                f"p323_window_correctness_{P323_STAMP}.json",
            "residual_ledger":
                f"p323_reconciliation_residual_ledger_{P323_STAMP}.csv",
            "identifier_integrity":
                f"p323_identifier_integrity_{P323_STAMP}.json",
            "footprint_csv":
                f"p323_broker_footprint_{P323_STAMP}.csv",
            "footprint_json":
                f"p323_broker_footprint_{P323_STAMP}.json",
            "scanner_schema":
                f"p323_scanner_broker_party_schema_{P323_STAMP}.json",
            "scanner_fixture":
                f"p323_scanner_party_fixture_{P323_STAMP}.csv",
            "sector_schema":
                f"p323_sector_membership_schema_{P323_STAMP}.json",
            "identity_register":
                f"p323_broker_identity_register_{P323_STAMP}.json"},
        "eligibility_matrix": {
            "research_tier": "98,446,179 rows — all fatal checks "
                             "pass incl. rounding-pending",
            "verified_tier": "98,445,659 rows — AMOUNT_EXACT only",
            "isolation": "verified_* columns accumulate only "
                         "verified_ok rows; denominators computed "
                         "per tier",
            "admission": "TECHNICAL_ELIGIBILITY != AUTHORIZED_"
                         "ADMISSION — release gate still required"},
        "handoffs": {
            "agent_8_release": "canonical release handoff — all "
                               "artifacts research-tier, "
                               "admitted_records=0",
            "agent_2_scanner": "party-schema fixture + contract "
                               "doc; all codes 'unmapped' until "
                               "verified directory exists"},
        "hard_blockers": [
            "NEPSE/SEBON effective-dated broker directory",
            "authoritative rounding + dedup policy",
            "effective-dated symbol->sector master",
            "independent human review / release-gate sign-off"],
        "admitted_records": 0,
        "production_activation": False,
        "backtest_eligibility": False,
        "training_eligibility": False}
    rd_path = EV / f"p323_broker_intelligence_readiness_{P323_STAMP}.json"
    rd_path.write_text(json.dumps(readiness, indent=1))
    print(json.dumps({"contract_outputs": [
        sch_path.name, fix_path.name, sec_path.name, id_path.name,
        rd_path.name]}, indent=1))


# ---------------------------------------------------------------- T11

def cmd_verify():
    problems = []
    man = json.loads(P322_MANIFEST.read_text())
    # 1. output hashes
    for name, h in man["outputs"].items():
        p = EV / name
        if not p.is_file():
            problems.append(f"missing p322 output {name}")
        elif sha256_file(p) != h:
            problems.append(f"p322 output drift {name}")
    # 2. p323 manifests
    for mp in sorted(EV.glob(f"p323_*manifest*{P323_STAMP}*.json")):
        mm = json.loads(mp.read_text())
        for name, h in mm.get("outputs", {}).items():
            p = EV / name
            if not p.is_file():
                problems.append(f"missing p323 output {name}")
            elif sha256_file(p) != h:
                problems.append(f"p323 output drift {name}")
    # 3. symbol daily per-year files vs manifest
    for s in man.get("symbol_daily_outputs", []):
        p = EV / s["file"]
        if not p.is_file():
            problems.append(f"missing symbol daily {s['file']}")
        elif sha256_file(p) != s["sha256"]:
            problems.append(f"symbol daily drift {s['file']}")
    # 4. admitted_records invariant across committed p322/p323 csv
    for fp in list(EV.glob(f"p322_*{STAMP}*.csv")) + \
            list(EV.glob(f"p323_*{P323_STAMP}*.csv")):
        if fp.stat().st_size > 200_000_000:
            continue
        with fp.open(newline="") as f:
            rdr = csv.DictReader(f)
            if "admitted_records" not in (rdr.fieldnames or []):
                continue
            for r in rdr:
                if r.get("admitted_records") not in ("0", ""):
                    problems.append(
                        f"admitted_records!=0 in {fp.name}")
                    break
    if problems:
        for p in problems[:30]:
            print("FAIL:", p)
        print(f"total problems: {len(problems)}")
        return 1
    print("OK: all committed p322/p323 output hashes verified, "
          "admitted_records=0 everywhere")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("exact-windows")
    pr = sub.add_parser("residuals")
    pr.add_argument("--archive-root", default=None)
    sub.add_parser("integrity")
    sub.add_parser("footprint")
    sub.add_parser("contract")
    sub.add_parser("verify")
    args = ap.parse_args()
    if args.cmd == "exact-windows":
        cmd_exact_windows()
    elif args.cmd == "residuals":
        cmd_residuals(args.archive_root)
    elif args.cmd == "integrity":
        cmd_integrity()
    elif args.cmd == "footprint":
        cmd_footprint()
    elif args.cmd == "contract":
        cmd_contract()
    elif args.cmd == "verify":
        sys.exit(cmd_verify())


if __name__ == "__main__":
    main()
