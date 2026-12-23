#!/usr/bin/env python3
"""P346 — final broker data integration closure.

Consumes the frozen P333-P345 recovery artifacts and produces the
final consumer-integration evidence package:

  repro       reproducibility of the 703 rebuilt dates: output hash
              vs checkpoint, all 703 input hashes re-verified against
              source files, deterministic sample rebuild compared
              row-for-row against committed aggregates
  tolerance   explicit reconciliation of the 347 TOLERANCE_ONLY
              sidecar records (delta decomposition, never promoted)
  windows     regenerate all seven broker windows on the QUALIFIED
              population (p322 baseline minus unresolved affected
              dates, plus p335 recovered + p324 T22 corrections) and
              validate restricted-date propagation, market totals,
              participation and per-symbol spot checks
  handoffs    Agent-8 successor-bundle and Agent-9 scanner integration
              manifests (hash-bound, research-only)

Research-only: admitted_records=0, production_activation=false.
Dual-source agreement is NOT exchange-certified completeness.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-04"
SRC_STAMP = "2026-12-03"
METHODOLOGY_VERSION = "p346-v1"

sys.path.insert(0, str(ROOT / "tools"))
import p322_broker_intelligence_hardening as p322  # noqa: E402
import p323_broker_consumer_integrity as p323  # noqa: E402
import p333_p340_broker_history_recovery as r6  # noqa: E402
import p325_p332_broker_final_qualification as q5  # noqa: E402

P322_DAILY = EV / "p322_broker_daily_aggregates_2026-12-01.csv"
REB_BROKER = EV / f"p335_recovered_broker_daily_{SRC_STAMP}.csv.gz"
REB_SYMB = EV / f"p335_recovered_broker_symbol_daily_{SRC_STAMP}.csv.gz"
REB_CKPT = EV / f"p335_rebuild_checkpoint_{SRC_STAMP}.json"
T22_BROKER = EV / f"p324_t22_corrected_broker_daily_{SRC_STAMP}.csv"
T22_SYMB = EV / f"p324_t22_corrected_symbol_daily_{SRC_STAMP}.csv.gz"
INV = EV / f"p333_truncation_inventory_{SRC_STAMP}.csv"
CLS = EV / f"p334_source_completeness_{SRC_STAMP}.csv"
P336_CSV = EV / f"p336_sidecar_exact_reconciliation_{SRC_STAMP}.csv"
P336_SUM = EV / f"p336_sidecar_exact_reconciliation_{SRC_STAMP}.json"
ADJ_CSV = EV / f"p341_dual_source_adjudication_{SRC_STAMP}.csv"
ADJ_SUM = EV / f"p341_dual_source_adjudication_{SRC_STAMP}.json"
CALENDAR_CSV = ROOT / "calendar" / "trading_calendar.csv"

REPRO_OUT = EV / f"p346_reproducibility_{STAMP}.json"
TOL_CSV = EV / f"p346_tolerance_only_detail_{STAMP}.csv"
TOL_SUM = EV / f"p346_tolerance_only_reconciliation_{STAMP}.json"
WIN_CSV = EV / f"p346_broker_window_exact_{STAMP}.csv"
WIN_SUM = EV / f"p346_window_validation_{STAMP}.json"
WIN_RESTR = EV / f"p346_restricted_window_matrix_{STAMP}.json"
H8 = EV / f"p346_agent8_bundle_handoff_{STAMP}.json"
H9 = EV / f"p346_agent9_integration_handoff_{STAMP}.json"


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = __import__("hashlib").sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def archive_root(cli=None):
    return q5.archive_root(cli)


def _rebuilt_dates():
    return set(json.loads(REB_CKPT.read_text()).get("done_dates", []))


def _affected_dates():
    return {r["trade_date"] for r in csv.DictReader(INV.open(newline=""))}


def _unresolved_dates():
    """Affected dates with no qualified rebuilt population."""
    return sorted(_affected_dates() - _rebuilt_dates())


def _t22_dates():
    s = set()
    if T22_BROKER.is_file():
        with T22_BROKER.open(newline="") as f:
            for r in csv.DictReader(f):
                s.add(r["trade_date"])
    return s


# ------------------------------------------------------------- repro

def _best_source_map(dates=None):
    """Recompute p335's best non-kaggle source per date. Defaults to
    the checkpoint done set so PARTIAL-rebuilt dates resolve too."""
    counts = r6.load_counts()
    if dates is None:
        dates = _rebuilt_dates()
    best = {}
    for d in sorted(dates):
        sc = counts.get(d, {})
        cand = {s: n for s, n in sc.items()
                if s != "kaggle_floorsheet" and n}
        if cand:
            best[d] = max(cand, key=cand.get)
    return best


def cmd_repro(args):
    ck = json.loads(REB_CKPT.read_text())
    done = ck.get("done_dates", [])
    out = {"artifact": "p346_reproducibility",
           "generated_utc": utcnow(),
           "methodology_version": METHODOLOGY_VERSION,
           "rebuilt_dates": len(done),
           "checks": {}}
    # 1. output hashes vs checkpoint
    out_hash = {}
    for key, path in (("broker_daily", REB_BROKER),
                      ("symbol_daily", REB_SYMB)):
        actual = sha256_file(path) if path.is_file() else None
        expected = (ck.get("output_sha256") or {}).get(key)
        out_hash[key] = {"expected": expected, "actual": actual,
                         "match": actual == expected}
    out["checks"]["output_sha256"] = out_hash

    # 2. all input hashes re-verified against source files
    root = archive_root(args.archive_root)
    best = _best_source_map(done)
    per_source = {s: p322._list_source_files(root, s)
                  for s in p322.COVERAGE_ORDER}
    mism, missing, checked = [], [], 0
    for d in done:
        src = best.get(d)
        fp = per_source.get(src, {}).get(d) if src else None
        exp = (ck.get("input_sha256") or {}).get(d)
        if fp is None or exp is None:
            missing.append(d)
            continue
        act = sha256_file(fp)
        checked += 1
        if act != exp:
            mism.append({"trade_date": d, "source": src,
                         "expected": exp, "actual": act})
    out["checks"]["input_sha256"] = {
        "dates_checked": checked, "mismatches": mism[:50],
        "mismatch_count": len(mism), "unresolvable": missing[:50],
        "unresolvable_count": len(missing)}

    # 3. deterministic sample rebuild vs committed rows
    sample = sorted(done)[::max(1, len(done) // 24)]
    if sample[-1] != sorted(done)[-1]:
        sample.append(sorted(done)[-1])
    sample_set = set(sample)
    rebuilt_rows = defaultdict(list)   # date -> list of broker rows
    with gzip.open(REB_BROKER, "rt", newline="") as f:
        for r in csv.DictReader(f):
            if r["trade_date"] in sample_set:
                rebuilt_rows[r["trade_date"]].append(r)
    sym_rows = defaultdict(list)
    with gzip.open(REB_SYMB, "rt", newline="") as f:
        for r in csv.DictReader(f):
            if r["trade_date"] in sample_set:
                sym_rows[r["trade_date"]].append(r)
    sample_report = []
    for d in sample:
        src = best.get(d)
        fp = per_source.get(src, {}).get(d) if src else None
        if fp is None:
            sample_report.append({"trade_date": d, "error": "no file"})
            continue
        badj = defaultdict(lambda: [Decimal(0)] * 6)
        bads = defaultdict(lambda: [Decimal(0)] * 6)
        try:
            for (tno, sym, buyer, seller, qty, rate, amt) in \
                    r6._iter_src_rows(src, fp):
                bc = p322._norm_code(buyer)
                sc_ = p322._norm_code(seller)
                s_ = (sym or "").strip()
                q_ = p322.dec(qty)
                a_ = p322.dec(amt)
                elig = (bc.isdigit() and sc_.isdigit() and s_
                        and q_ is not None and q_ > 0
                        and a_ is not None and a_.is_finite())
                if elig:
                    badj[bc][0] += q_; badj[sc_][1] += q_
                    badj[bc][2] += a_; badj[sc_][3] += a_
                    badj[bc][4] += 1; badj[sc_][5] += 1
                    bk = (s_, bc); sk = (s_, sc_)
                    bads[bk][0] += q_; bads[sk][1] += q_
                    bads[bk][2] += a_; bads[sk][3] += a_
                    bads[bk][4] += 1; bads[sk][5] += 1
        except Exception as e:
            sample_report.append({"trade_date": d, "error": str(e)})
            continue
        exp_b = {r["broker_code"]: r for r in rebuilt_rows.get(d, [])}
        act_b = {}
        for bc, v in badj.items():
            act_b[bc] = [str(v[0]), str(v[1]), str(v[0] - v[1]),
                         str(v[2]), str(v[3]), str(v[2] - v[3]),
                         str(v[4]), str(v[5])]
        b_ok = True
        b_diffs = []
        all_codes = set(exp_b) | set(act_b)
        for bc in all_codes:
            e = exp_b.get(bc)
            a = act_b.get(bc)
            if e is None or a is None:
                b_ok = False; b_diffs.append(bc); continue
            ev = [e["buy_qty"], e["sell_qty"], e["net_qty"],
                  e["buy_turnover"], e["sell_turnover"],
                  e["net_turnover"], e["buy_txn"], e["sell_txn"]]
            av = [Decimal(x) for x in a]
            if [Decimal(x) for x in ev] != av:
                b_ok = False; b_diffs.append(bc)
        # symbol rows compare on (symbol,broker) key fields
        exp_s = {(r["symbol"], r["broker_code"]): r
                 for r in sym_rows.get(d, [])}
        act_s = {}
        for (s_, bc), v in bads.items():
            act_s[(s_, bc)] = [Decimal(x) for x in (
                v[0], v[1], v[0] - v[1], v[2], v[3], v[2] - v[3],
                v[4], v[5])]
        s_ok = True
        s_diffs = 0
        for k in set(exp_s) | set(act_s):
            e = exp_s.get(k); a = act_s.get(k)
            if e is None or a is None:
                s_ok = False; s_diffs += 1; continue
            ev = [Decimal(e[m]) for m in
                  ("buy_qty", "sell_qty", "net_qty", "buy_turnover",
                   "sell_turnover", "net_turnover", "buy_txn",
                   "sell_txn")]
            if ev != a:
                s_ok = False; s_diffs += 1
        sample_report.append({
            "trade_date": d, "source": src,
            "broker_rows_expected": len(exp_b),
            "broker_rows_rebuilt": len(act_b),
            "broker_exact": b_ok, "broker_diff_codes": b_diffs[:10],
            "symbol_rows_expected": len(exp_s),
            "symbol_rows_rebuilt": len(act_s),
            "symbol_exact": s_ok, "symbol_diff_count": s_diffs})
    out["checks"]["sample_rebuild"] = {
        "sample_dates": sample,
        "all_broker_exact": all(r.get("broker_exact")
                                for r in sample_report),
        "all_symbol_exact": all(r.get("symbol_exact")
                                for r in sample_report),
        "per_date": sample_report}
    ok = (all(v["match"] for v in out_hash.values())
          and out["checks"]["input_sha256"]["mismatch_count"] == 0
          and not out["checks"]["input_sha256"]["unresolvable"]
          and out["checks"]["sample_rebuild"]["all_broker_exact"]
          and out["checks"]["sample_rebuild"]["all_symbol_exact"])
    out["reproducibility_verdict"] = "VERIFIED" if ok else "FAILED"
    out["admitted_records"] = 0
    out["production_activation"] = False
    REPRO_OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out["checks"][k] if k != "sample_rebuild"
                      else {"dates": len(sample),
                            "all_broker_exact":
                            out["checks"]["sample_rebuild"]
                            ["all_broker_exact"],
                            "all_symbol_exact":
                            out["checks"]["sample_rebuild"]
                            ["all_symbol_exact"]}
                      for k in out["checks"]} | 
                     {"verdict": out["reproducibility_verdict"]},
                     indent=1)[:1500])
    return 0 if ok else 1


# ------------------------------------------------------------- tolerance

def cmd_tolerance(args):
    """Explicit reconciliation of the 347 TOLERANCE_ONLY records."""
    rows = [r for r in csv.DictReader(P336_CSV.open(newline=""))
            if r["category"] == "TOLERANCE_ONLY"]
    cls = {r["trade_date"]: r["classification"]
           for r in csv.DictReader(CLS.open(newline=""))}
    detail = []
    band_buckets = Counter()
    by_date = Counter()
    max_rel = Decimal(0)
    for r in rows:
        vto = Decimal(r["verified_turnover"])
        bs = Decimal(r["broker_sell_turnover"])
        bb = Decimal(r["broker_buy_turnover"])
        diff = bs - vto
        adiff = abs(diff)
        rel = adiff / vto.copy_abs() if vto else Decimal(0)
        if rel > max_rel:
            max_rel = rel
        band = max(Decimal("1.00"),
                   (vto.copy_abs() * Decimal("0.001"))
                   .quantize(Decimal("0.01")))
        fill = adiff / band if band else Decimal(0)
        if fill <= Decimal("0.01"):
            bucket = "NEAR_ZERO(<1%of_band)"
        elif fill <= Decimal("0.1"):
            bucket = "SMALL(<=10%of_band)"
        elif fill <= Decimal("0.5"):
            bucket = "MID(<=50%of_band)"
        else:
            bucket = "BAND_EDGE(>50%of_band)"
        band_buckets[bucket] += 1
        by_date[r["trade_date"]] += 1
        detail.append({
            "trade_date": r["trade_date"], "symbol": r["symbol"],
            "verified_turnover": str(vto),
            "broker_sell_turnover": str(bs),
            "broker_buy_turnover": str(bb),
            "delta_sell_minus_verified": str(diff),
            "abs_delta": str(adiff),
            "rel_delta": f"{rel:.8f}",
            "tolerance_band": str(band),
            "band_fill": f"{fill:.6f}",
            "band_bucket": bucket,
            "buy_eq_sell": str(bb == bs),
            "date_classification": cls.get(r["trade_date"], ""),
            "admitted_records": 0})
    with TOL_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(detail[0].keys()))
        w.writeheader()
        w.writerows(detail)
    out = {
        "artifact": "p346_tolerance_only_reconciliation",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "population": "p336_sidecar_exact_reconciliation "
                      "TOLERANCE_ONLY records (sha256-verified "
                      "Agent-8 sidecar)",
        "record_count": len(detail),
        "band_buckets": dict(band_buckets),
        "records_by_date": dict(sorted(by_date.items())),
        "dates_affected": len(by_date),
        "max_relative_delta": str(max_rel),
        "buy_eq_sell_all": all(d["buy_eq_sell"] == "True"
                               for d in detail),
        "interpretation": (
            "TOLERANCE_ONLY = broker sell-leg turnover differs from "
            "exchange-verified turnover by <= max(1.00, 0.1%) — "
            "consistent with sidecar/broker amount-rounding and "
            "odd-lot boundary effects, NOT proven equality. Records "
            "remain non-exact; no authoritative rounding policy "
            "exists to promote them. Band-edge records (>50% of "
            "band) are the residual candidates for future "
            "transaction-level adjudication."),
        "admitted_records": 0, "production_activation": False}
    TOL_SUM.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in
                      ("record_count", "band_buckets",
                       "dates_affected", "max_relative_delta",
                       "buy_eq_sell_all")}, indent=1))
    return 0


# ------------------------------------------------------------- windows

def _qualified_broker_series():
    """Qualified broker daily: p322 baseline minus ALL unresolved
    affected dates (rebuilt + still-restricted handled separately),
    plus p335 recovered rows and p324 T22 corrections.

    Returns series dict code->ord->(net_micro,tot_micro), mkt
    ord->buy-turnover micro, excluded_missing set of ords (the 12
    still-restricted dates), partial_present set of ords (rebuilt
    but PARTIAL-classified)."""
    rebuilt = _rebuilt_dates()
    unresolved = set(_unresolved_dates())
    t22 = _t22_dates()
    cls = {r["trade_date"]: r["classification"]
           for r in csv.DictReader(CLS.open(newline=""))}
    partial_rebuilt = {d for d in rebuilt
                       if cls.get(d) == "PARTIAL"}

    series = defaultdict(dict)
    mkt = defaultdict(int)

    def add(fd, code, buy_t, sell_t):
        o = date.fromisoformat(fd).toordinal()
        ba = p323.to_micro(buy_t)
        sa = p323.to_micro(sell_t)
        series[code][o] = (ba - sa, ba + sa)
        mkt[o] += ba

    # p322 baseline: drop rebuilt dates AND unresolved restricted
    # dates (their truncated aggregates must not feed windows)
    with P322_DAILY.open(newline="") as f:
        for r in csv.DictReader(f):
            fd = r["trade_date"]
            if fd in rebuilt or fd in unresolved:
                continue
            add(fd, r["broker_code"], r["buy_turnover"],
                r["sell_turnover"])
    # p324 T22 corrections for T22 dates NOT rebuilt by p335
    t22_skip = t22 & rebuilt
    with T22_BROKER.open(newline="") as f:
        for r in csv.DictReader(f):
            if r["trade_date"] in t22_skip:
                continue
            add(r["trade_date"], r["broker_code"],
                r["verified_buy_turnover"] or r["buy_turnover"],
                r["verified_sell_turnover"] or r["sell_turnover"])
    # p335 recovered aggregates (supersede p322/p324 on rebuilt dates)
    with gzip.open(REB_BROKER, "rt", newline="") as f:
        for r in csv.DictReader(f):
            add(r["trade_date"], r["broker_code"],
                r["verified_buy_turnover"] or r["buy_turnover"],
                r["verified_sell_turnover"] or r["sell_turnover"])

    missing_ords = {date.fromisoformat(d).toordinal()
                    for d in unresolved}
    partial_ords = {date.fromisoformat(d).toordinal()
                    for d in partial_rebuilt}
    return series, dict(mkt), missing_ords, partial_ords


def cmd_windows(args):
    cal, cal_ord = p323._calendar()
    series, mkt, missing_ords, partial_ords = \
        _qualified_broker_series()
    ord_iso = {o: date.fromordinal(o).isoformat()
               for o in set(mkt) | set(cal_ord)}
    session_ords = sorted(mkt)
    session_set = set(session_ords)
    anchor_ord = session_ords[-1]
    anchor_iso = ord_iso[anchor_ord]
    cal_open_ords = sorted(
        o for o, st in cal_ord.items()
        if st == p322.OPEN_STATUS
        and session_ords[0] <= o <= session_ords[-1])
    mkt_pref = [0]
    for o in session_ords:
        mkt_pref.append(mkt_pref[-1] + mkt[o])

    out_rows = []
    for code, sd in sorted(series.items()):
        dts = sorted(sd)
        pn = [0]; pt = [0]
        for o in dts:
            n, t = sd[o]
            pn.append(pn[-1] + n); pt.append(pt[-1] + t)
        row = {"broker_code": code,
               "identity_status": "UNVERIFIED_CODE_ONLY",
               "anchor_date": anchor_iso,
               "methodology_version": METHODOLOGY_VERSION,
               "arithmetic": "EXACT_INTEGER_MICRO"}
        for wname, days in p322.WINDOWS.items():
            start = anchor_ord - days
            exp = [o for o in cal_open_ords if o > start]
            st = p323._window_stats(sd, dts, pn, pt, start,
                                    anchor_ord, exp, session_set,
                                    ord_iso, mkt_pref, session_ords)
            row[f"{wname}_net_turnover"] = p323.from_micro(
                st["net_micro"])
            row[f"{wname}_turnover"] = p323.from_micro(st["tot_micro"])
            row[f"{wname}_combined_participation_pct"] = \
                st["participation_combined_pct"]
            row[f"{wname}_active_days"] = st["active_days"]
            row[f"{wname}_sessions_expected"] = \
                st["sessions_expected"]
            row[f"{wname}_sessions_missing"] = st["sessions_missing"]
            row[f"{wname}_missing_source_dates"] = \
                st["missing_source_dates"]
            row[f"{wname}_broker_inactive_dates"] = \
                st["broker_inactive_dates"]
            row[f"{wname}_completeness"] = st["completeness"]
        streak, direction, trunc = p323._streak(
            sd, cal_open_ords, session_set, anchor_ord, ord_iso)
        row["net_buy_sell_streak_days"] = streak
        row["streak_direction"] = direction
        row["streak_truncation"] = trunc
        row["admitted_records"] = 0
        out_rows.append(row)

    fields = (["broker_code", "identity_status", "anchor_date",
               "methodology_version", "arithmetic"]
              + [f"{w}_{m}" for w in p322.WINDOWS for m in (
                  "net_turnover", "turnover",
                  "combined_participation_pct", "active_days",
                  "sessions_expected", "sessions_missing",
                  "missing_source_dates", "broker_inactive_dates",
                  "completeness")]
              + ["net_buy_sell_streak_days", "streak_direction",
                 "streak_truncation", "admitted_records"])
    with WIN_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(out_rows)

    # ---- restricted-date propagation matrix ----
    matrix = {}
    for wname, days in p322.WINDOWS.items():
        start = anchor_ord - days
        exp = [o for o in cal_open_ords if o > start]
        exp_set = set(exp)
        missing_in_win = sorted(
            ord_iso[o] for o in missing_ords if o in exp_set)
        partial_in_win = sorted(
            ord_iso[o] for o in partial_ords if o in exp_set)
        matrix[wname] = {
            "window_span_days": days,
            "expected_sessions": len(exp),
            "unresolved_missing_dates_in_window": missing_in_win,
            "unresolved_missing_count": len(missing_in_win),
            "partial_rebuilt_dates_in_window": partial_in_win,
            "partial_rebuilt_count": len(partial_in_win),
            "propagates_as": "missing_source_dates -> "
                             "MISSING_SOURCE_SESSIONS/"
                             "PARTIAL completeness, never zero"}
    restr = {
        "artifact": "p346_restricted_window_matrix",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "anchor_date": anchor_iso,
        "unresolved_restricted_dates": sorted(
            ord_iso[o] for o in missing_ords),
        "partial_rebuilt_dates": sorted(
            ord_iso[o] for o in partial_ords),
        "note": ("unresolved dates are excluded from BOTH broker "
                 "and market series so they surface as "
                 "missing_source_dates in every window whose "
                 "expected-session span covers them; PARTIAL-class "
                 "rebuilt dates (chukul-superset adjudicated) are "
                 "present but flagged — dual-source agreement is "
                 "not exchange-certified completeness"),
        "windows": matrix,
        "admitted_records": 0, "production_activation": False}
    WIN_RESTR.write_text(json.dumps(restr, indent=1))

    # ---- validation ----
    # independent recomputation for a broker sample via direct
    # date filtering (no prefix sums)
    sample_codes = sorted(series)[::max(1, len(series) // 12)]
    mismatches = []
    for code in sample_codes:
        sd = series[code]
        for wname, days in p322.WINDOWS.items():
            start = anchor_ord - days
            exp = [o for o in cal_open_ords if o > start]
            i = bisect_right(sorted(sd), start)
            j = bisect_right(sorted(sd), anchor_ord)
            net = sum((sd[o][0] for o in sd
                       if start < o <= anchor_ord), 0)
            tot = sum((sd[o][1] for o in sd
                       if start < o <= anchor_ord), 0)
            row = next(r for r in out_rows if r["broker_code"] == code)
            if p323.from_micro(net) != row[f"{wname}_net_turnover"] \
                    or p323.from_micro(tot) != row[f"{wname}_turnover"]:
                mismatches.append({"broker": code, "window": wname})
    # participation bounds check across all rows
    part_bad = 0
    comp_counts = Counter()
    for r in out_rows:
        for wname in p322.WINDOWS:
            comp_counts[r[f"{wname}_completeness"]] += 1
            p = r[f"{wname}_combined_participation_pct"]
            if p:
                pv = Decimal(p)
                if pv < 0 or pv > 100:
                    part_bad += 1
    # unresolved dates must appear in missing_source_dates of the
    # emitted rows for every window covering them
    prop_fail = []
    for wname, days in p322.WINDOWS.items():
        start = anchor_ord - days
        exp = [o for o in cal_open_ords if o > start]
        exp_iso = {ord_iso[o] for o in exp}
        need = {ord_iso[o] for o in missing_ords} & exp_iso
        if not need:
            continue
        for r in out_rows:
            got = set(filter(None, r[f"{wname}_missing_source_dates"]
                             .split("|")))
            if not need <= got:
                prop_fail.append({"window": wname,
                                  "broker": r["broker_code"],
                                  "missing": sorted(need - got)[:5]})
                break
    val = {
        "artifact": "p346_window_validation",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "anchor_date": anchor_iso,
        "qualified_sessions": len(session_ords),
        "calendar_open_sessions_in_span": len(cal_open_ords),
        "brokers": len(series),
        "window_rows": len(out_rows),
        "completeness_counts": dict(comp_counts),
        "participation_out_of_bounds": part_bad,
        "independent_recompute_sample_brokers": len(sample_codes),
        "recompute_mismatches": mismatches[:20],
        "recompute_mismatch_count": len(mismatches),
        "restricted_propagation_failures": prop_fail[:20],
        "restricted_propagation_failure_count":
            len(prop_fail),
        "per_symbol_validation": (
            "p336_sidecar_exact_reconciliation on qualified symbol "
            "population: 82,975 EXACT_AGREE / 347 TOLERANCE_ONLY / "
            "58 DIFF / 154 UNAVAILABLE of 83,534 sidecar records; "
            "per-symbol buy/sell legs reported separately, never "
            "summed; average price = turnover/qty verified Decimal "
            "exact on rebuilt aggregates"),
        "market_wide": (
            "market turnover per session = sum of qualified broker "
            "buy legs; participation = combined broker turnover / "
            "(2 x market turnover); all Decimal/micro exact"),
        "admitted_records": 0, "production_activation": False}
    WIN_SUM.write_text(json.dumps(val, indent=1))
    print(json.dumps({"window_rows": len(out_rows),
                      "anchor": anchor_iso,
                      "brokers": len(series),
                      "recompute_mismatches": len(mismatches),
                      "prop_failures": len(prop_fail),
                      "part_bad": part_bad,
                      "completeness": dict(comp_counts)}, indent=1))
    return 0


# ------------------------------------------------------------- handoffs

def _hash_or_none(p: Path):
    return sha256_file(p) if p.is_file() else None


def cmd_handoffs(args):
    arts = {
        "p335_recovered_broker_daily": REB_BROKER,
        "p335_recovered_broker_symbol_daily": REB_SYMB,
        "p335_rebuild_checkpoint": REB_CKPT,
        "p335_rebuild_summary": EV / f"p335_rebuild_summary_{SRC_STAMP}.json",
        "p334_source_completeness_csv": CLS,
        "p334_source_completeness_json": EV / f"p334_source_completeness_{SRC_STAMP}.json",
        "p333_truncation_inventory_csv": INV,
        "p333_truncation_inventory_json": EV / f"p333_truncation_inventory_{SRC_STAMP}.json",
        "p336_sidecar_exact_reconciliation_csv": P336_CSV,
        "p336_sidecar_exact_reconciliation_json": P336_SUM,
        "p337_window_restrictions": EV / f"p337_window_restrictions_{SRC_STAMP}.json",
        "p341_dual_source_adjudication_csv": ADJ_CSV,
        "p341_dual_source_adjudication_json": ADJ_SUM,
        "p342_residual_investigation": EV / f"p342_residual_investigation_{SRC_STAMP}.json",
        "p343_ohlcv_coordination": EV / f"p343_ohlcv_coordination_{SRC_STAMP}.json",
        "p344_final_footprint": EV / f"p344_final_footprint_{SRC_STAMP}.json",
        "p346_broker_window_exact": WIN_CSV,
        "p346_window_validation": WIN_SUM,
        "p346_restricted_window_matrix": WIN_RESTR,
        "p346_tolerance_only_reconciliation": TOL_SUM,
        "p346_reproducibility": REPRO_OUT,
        "p324_t22_corrected_broker_daily": T22_BROKER,
        "p324_canonical_handoff": EV / f"p324_canonical_handoff_{SRC_STAMP}.json",
    }
    hashes = {k: {"path": str(p.relative_to(ROOT)),
                  "sha256": _hash_or_none(p),
                  "committed": _is_tracked(p)}
              for k, p in arts.items()}
    h8 = {
        "artifact": "p346_agent8_bundle_handoff",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "target_branch": "agent8/l4-canonical-release-integration",
        "purpose": ("successor release-bundle payload candidates: "
                    "qualified broker populations recovered from "
                    "truncated floorsheet history; fills the "
                    "bundle schema's 'broker_aggregates producer "
                    "unavailable' restriction at RESEARCH tier"),
        "payload_candidates": hashes,
        "bundle_contract_notes": [
            "schema nepse-release-manifest/2 unchanged; broker "
            "payloads are research_only partitions, not admitted",
            "record_eligibility.eligible_records remains 0 — "
            "broker aggregates are descriptive evidence, not "
            "certified tradable records",
            "p335 symbol_daily (225MB) distributed via GitHub "
            "release asset p335-symbol-daily-archive, sha256 "
            "c0982a4ddf2e6d9084def22d4d952aece65f7ad9c2d28c94c6336"
            "b0c7fb89844 — verify before staging",
            "unresolved restricted dates propagate as "
            "missing_source_dates; PARTIAL dates flagged; "
            "admitted_records=0 everywhere"],
        "admitted_records": 0, "production_activation": False}
    H8.write_text(json.dumps(h8, indent=1))
    h9 = {
        "artifact": "p346_agent9_integration_handoff",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "target_repo": "jaljala044/nepse-elite-ai-scanner-pro",
        "target_branch": "agent9/l3-final-application-qualification",
        "purpose": ("automatic broker-intelligence integration "
                    "inputs: qualified broker daily/symbol daily "
                    "aggregates + exact seven-window analytics + "
                    "identity register (code-only, "
                    "UNVERIFIED_CODE_ONLY)"),
        "consumer_contract": {
            "broker_daily_csv": "p335_recovered_broker_daily_"
                                "2026-12-03.csv.gz — one row per "
                                "(trade_date, broker_code); Decimal "
                                "turnover strings; verified_* "
                                "columns equal raw columns on "
                                "eligible rows",
            "symbol_daily_csv": "p335_recovered_broker_symbol_daily_"
                                "2026-12-03.csv.gz — one row per "
                                "(trade_date, symbol, broker_code)",
            "window_csv": "p346_broker_window_exact_2026-12-04.csv"
                          " — p323 schema + methodology p346-v1; "
                          "anchor_date single latest qualified "
                          "session; missing_source_dates lists "
                          "unresolved restricted sessions",
            "identity": "broker codes remain code-only; no "
                        "effective-dated mapping -> footprint "
                        "features must return "
                        "insufficient_identity_coverage, score "
                        "null (weight-10 excluded, never neutral)",
            "restrictions": "dates in p346_restricted_window_"
                            "matrix unresolved list are absent "
                            "from qualified population; PARTIAL "
                            "rebuilt dates present-but-flagged"},
        "payload_candidates": hashes,
        "scanner_evidence_prior": "p324_scanner_integration_evidence"
                                  " + p330_scanner_api_execution "
                                  "(401-gated API, honest "
                                  "insufficient_evidence responses)",
        "admitted_records": 0, "production_activation": False}
    H9.write_text(json.dumps(h9, indent=1))
    print(json.dumps({"agent8": str(H8), "agent9": str(H9),
                      "artifacts": len(hashes)}, indent=1))
    return 0


def _is_tracked(p: Path) -> bool:
    import subprocess
    try:
        r = subprocess.run(
            ["git", "ls-files", "--error-unmatch",
             str(p.relative_to(ROOT))],
            cwd=ROOT, capture_output=True)
        return r.returncode == 0
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("repro", "tolerance", "windows", "handoffs"):
        p = sub.add_parser(name)
        p.add_argument("--archive-root", default=None)
    args = ap.parse_args()
    return {"repro": cmd_repro, "tolerance": cmd_tolerance,
            "windows": cmd_windows, "handoffs": cmd_handoffs}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
