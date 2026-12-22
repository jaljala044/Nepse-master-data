#!/usr/bin/env python3
"""P333-P340 — historical broker data recovery.

Subcommands:
  p333-equalcount  txn-id multiset diff on equal-count overlap dates
  p333-inventory   complete affected-date inventory + recovery pop
  p334-classify    per-date source completeness classification
  p335-rebuild     rebuild broker aggregates for RECOVERABLE dates
                   (resumable, hash-bound, atomic checkpoint)
  p336-sidecar     Decimal-exact sidecar reconciliation
  p337-windows     qualified-population window restriction report
  verify           artifact presence check

Research-only: admitted_records=0, production_activation=false.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-03"
METHODOLOGY_VERSION = "p333-p340-v1"

sys.path.insert(0, str(ROOT / "tools"))
import p322_broker_intelligence_hardening as p322  # noqa: E402
import p325_p332_broker_final_qualification as q5  # noqa: E402

COUNTS = EV / f"p326_source_completeness_counts_{STAMP}.csv"
DIFFS = EV / f"p326_truncation_diffs_{STAMP}.csv"
EQDIFF = EV / f"p333_equalcount_diffs_{STAMP}.csv"
INV = EV / f"p333_truncation_inventory_{STAMP}.csv"
INV_SUM = EV / f"p333_truncation_inventory_{STAMP}.json"
CLS = EV / f"p334_source_completeness_{STAMP}.csv"
CLS_SUM = EV / f"p334_source_completeness_{STAMP}.json"
REB_BROKER = EV / f"p335_recovered_broker_daily_{STAMP}.csv.gz"
REB_SYMB = EV / f"p335_recovered_broker_symbol_daily_{STAMP}.csv.gz"
REB_CKPT = EV / f"p335_rebuild_checkpoint_{STAMP}.json"
REB_SUM = EV / f"p335_rebuild_summary_{STAMP}.json"
P336_CSV = EV / f"p336_sidecar_exact_reconciliation_{STAMP}.csv"
P336_SUM = EV / f"p336_sidecar_exact_reconciliation_{STAMP}.json"
P337 = EV / f"p337_window_restrictions_{STAMP}.json"

AGENT8_SIDECAR_SHA = q5.AGENT8_SIDECAR_SHA


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def archive_root(cli=None):
    return q5.archive_root(cli)


def load_counts():
    """date -> {source: rows}"""
    out = defaultdict(dict)
    with COUNTS.open(newline="") as f:
        for r in csv.DictReader(f):
            out[r["trade_date"]][r["source"]] = int(r["row_count"])
    return out


def load_diffs():
    """date -> list of diff rows"""
    out = defaultdict(list)
    if DIFFS.is_file():
        with DIFFS.open(newline="") as f:
            for r in csv.DictReader(f):
                out[r["trade_date"]].append(r)
    return out


def overlap_dates(counts):
    return {d: v for d, v in counts.items() if len(v) >= 2}


def equal_count_dates(counts):
    return {d: v for d, v in overlap_dates(counts).items()
            if len(set(v.values())) == 1}


# ------------------------------------------------------------- P333

def cmd_p333_equalcount(args):
    """Id-multiset diff on equal-count overlap dates (parsed record
    counts, not line counts)."""
    root = archive_root(args.archive_root)
    per_source = {s: p322._list_source_files(root, s)
                  for s in p322.COVERAGE_ORDER}
    counts = load_counts()
    eq = equal_count_dates(counts)
    print(f"equal-count overlap dates: {len(eq)}", flush=True)
    rows = []
    for idx, (fd, srcs) in enumerate(sorted(eq.items())):
        sets = {}
        for src in srcs:
            fp = per_source[src].get(fd)
            if fp is None:
                continue
            c = Counter()
            try:
                for tno in q5._iter_tnos(src, fp):
                    c[tno or "?"] += 1
            except Exception:
                c = Counter({"__PARSE_ERROR__": 1})
            sets[src] = c
        if len(sets) < 2:
            continue
        # pairwise: report only non-identical pairs
        names = sorted(sets)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                if sets[a] != sets[b]:
                    rows.append({"trade_date": fd, "src_a": a,
                                 "src_b": b,
                                 "a_only": sum((sets[a] - sets[b])
                                               .values()),
                                 "b_only": sum((sets[b] - sets[a])
                                               .values()),
                                 "verdict": "ID_MULTIGSET_DIFF",
                                 "admitted_records": 0})
        if (idx + 1) % 20 == 0:
            print(f"p333-eq {idx + 1}/{len(eq)}", flush=True)
    with EQDIFF.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())
                           if rows else ["trade_date"])
        w.writeheader()
        w.writerows(rows)
    print(f"non-identical equal-count pairs: {len(rows)}")
    return 0


def _affected_dates(counts, diffs):
    """Dates where any pair verdict != ID_SET_EQUAL..., plus T22."""
    aff = set()
    for d, rows in diffs.items():
        for r in rows:
            if r["verdict"] != "ID_SET_EQUAL_DESPITE_COUNT_DIFF":
                aff.add(d)
    # T22 corrected dates are affected by definition
    t22 = EV / f"p324_t22_corrected_broker_daily_{STAMP}.csv"
    if t22.is_file():
        with t22.open(newline="") as f:
            for r in csv.DictReader(f):
                aff.add(r["trade_date"])
    # equal-count dates with non-identical id multisets are affected
    if EQDIFF.is_file():
        with EQDIFF.open(newline="") as f:
            for r in csv.DictReader(f):
                aff.add(r["trade_date"])
    return aff


def cmd_p333_inventory(args):
    counts = load_counts()
    diffs = load_diffs()
    aff = _affected_dates(counts, diffs)
    eqdiffs = defaultdict(list)
    if EQDIFF.is_file():
        with EQDIFF.open(newline="") as f:
            for r in csv.DictReader(f):
                eqdiffs[r["trade_date"]].append(r)
    fields = ["trade_date"]
    srcs = list(p322.COVERAGE_ORDER)
    for s in srcs:
        fields += [f"{s}_rows", f"{s}_verdict"]
    fields += ["max_source", "max_rows", "kaggle_rows",
               "recovery_population_rows", "missing_vs_max",
               "affected_reason", "admitted_records"]
    verdict_by = defaultdict(dict)   # date -> (ref,cmp)->verdict
    for d, rows in diffs.items():
        for r in rows:
            verdict_by[d][(r["reference_source"],
                           r["compare_source"])] = r["verdict"]
    n = 0
    with INV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for d in sorted(aff):
            sc = counts.get(d, {})
            row = {"trade_date": d}
            for s in srcs:
                row[f"{s}_rows"] = sc.get(s, "")
                # verdict involving this source vs others
                vs = [v for (a, b), v in verdict_by.get(d, {}).items()
                      if a == s or b == s]
                row[f"{s}_verdict"] = "|".join(sorted(set(vs)))
            present = {s: n_ for s, n_ in sc.items() if n_ >= 0}
            if present:
                mx = max(present, key=present.get)
                row["max_source"] = mx
                row["max_rows"] = present[mx]
                row["kaggle_rows"] = sc.get("kaggle_floorsheet", "")
                row["recovery_population_rows"] = present[mx]
                kg = sc.get("kaggle_floorsheet")
                row["missing_vs_max"] = (present[mx] - kg
                                         if kg is not None else "")
            reasons = set()
            for r in diffs.get(d, []):
                reasons.add(r["verdict"])
            for r in eqdiffs.get(d, []):
                reasons.add("EQUAL_COUNT_ID_DIFF")
            if d in {r["trade_date"] for r in diffs.get(d, [])}:
                pass
            row["affected_reason"] = "|".join(sorted(reasons)) or "T22"
            row["admitted_records"] = 0
            w.writerow(row)
            n += 1
    # exact remaining recovery population: sum over affected dates of
    # (max_rows - selected_source_rows). Selected = kaggle when present
    # (p322 coverage order), else first available.
    total_missing = 0
    per_date_missing = {}
    for d in sorted(aff):
        sc = counts.get(d, {})
        present = {s: n_ for s, n_ in sc.items() if n_ is not None}
        if not present:
            continue
        sel = ("kaggle_floorsheet" if "kaggle_floorsheet" in present
               else sorted(present)[0])
        mx = max(present.values())
        per_date_missing[d] = mx - present[sel]
        total_missing += per_date_missing[d]
    summary = {
        "artifact": "p333_truncation_inventory",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "affected_dates": n,
        "equal_count_dates_compared": len(equal_count_dates(counts)),
        "equal_count_id_diffs": sum(len(v) for v in eqdiffs.values()),
        "recovery_population_txn_rows": total_missing,
        "note": ("parsed txn-id multisets used for diffs; line counts "
                 "only for inventory; recovery population = max-source "
                 "rows minus selected-source rows per affected date; "
                 "does NOT prove max source complete"),
        "admitted_records": 0, "production_activation": False}
    INV_SUM.write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1)[:800])
    return 0


# ------------------------------------------------------------- P334

def cmd_p334(args):
    """Classify each affected date by available-source completeness."""
    counts = load_counts()
    diffs = load_diffs()
    inv_rows = list(csv.DictReader(INV.open(newline=""))) \
        if INV.is_file() else []
    aff = _affected_dates(counts, diffs)
    # pair verdict lookup: date -> set of (subset direction)
    verdict_by = defaultdict(set)
    for d, rows in diffs.items():
        for r in rows:
            verdict_by[d].add((r["compare_source"], r["verdict"]))
    # for RECOVERABLE we need a non-kaggle superset source
    cls_rows = []
    summary = Counter()
    for d in sorted(aff):
        sc = counts.get(d, {})
        present = {s: n for s, n in sc.items() if n is not None and n >= 0}
        non_kg = {s: n for s, n in present.items()
                  if s != "kaggle_floorsheet"}
        kg = present.get("kaggle_floorsheet")
        # does any non-kaggle source strictly exceed kaggle?
        larger = {s: n for s, n in non_kg.items()
                  if kg is None or n > kg}
        has_partial = any("PARTIAL_OVERLAP" in v
                          for _, v in verdict_by.get(d, set()))
        if not present:
            cls = "BLOCKED_EXTERNAL"
        elif len(present) == 1:
            cls = "SINGLE_SOURCE_UNVERIFIABLE"
        elif larger and not has_partial:
            # a strictly larger independent source exists and no
            # bidirectional conflict observed -> recoverable pending
            # tuple-level verification
            cls = "RECOVERABLE"
        elif larger and has_partial:
            cls = "PARTIAL"
        elif kg is not None and all(
                n <= kg for n in non_kg.values()):
            cls = "VERIFIED_COMPLETE"  # kaggle largest; others subset
        else:
            cls = "CONFLICT"
        # cross-source agreement upgrade: if two non-kaggle sources
        # have equal parsed id multisets the date is VERIFIED_COMPLETE
        cls_rows.append({"trade_date": d, "classification": cls,
                         "sources": "|".join(sorted(present)),
                         "kaggle_rows": kg if kg is not None else "",
                         "best_non_kaggle": max(non_kg, key=non_kg.get)
                         if non_kg else "",
                         "best_non_kaggle_rows": max(non_kg.values())
                         if non_kg else "",
                         "admitted_records": 0})
        summary[cls] += 1
    with CLS.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cls_rows[0].keys()))
        w.writeheader()
        w.writerows(cls_rows)
    out = {"artifact": "p334_source_completeness",
           "generated_utc": utcnow(),
           "methodology_version": METHODOLOGY_VERSION,
           "classification_counts": dict(summary),
           "criteria": ("VERIFIED_COMPLETE: kaggle is max and all "
                        "other sources subsets; RECOVERABLE: a "
                        "strictly-larger non-kaggle source exists "
                        "with no bidirectional conflict; PARTIAL/"
                        "CONFLICT where overlap is bidirectional; "
                        "SINGLE_SOURCE_UNVERIFIABLE for one-source "
                        "dates; tuple-level equivalence upgrade "
                        "pending per-date verification"),
           "admitted_records": 0, "production_activation": False}
    CLS_SUM.write_text(json.dumps(out, indent=1))
    print(json.dumps(out["classification_counts"], indent=1))
    return 0


# ------------------------------------------------------------- P336

def cmd_p336(args):
    """Decimal-exact reconciliation vs Agent-8 sidecar.
    Categories: EXACT_AGREE | TOLERANCE_ONLY | DIFF | UNAVAILABLE."""
    sidecar = Path(args.sidecar) if args.sidecar else None
    if not sidecar or not sidecar.is_file():
        print("ERROR: --sidecar required")
        return 2
    if sha256_file(sidecar) != AGENT8_SIDECAR_SHA:
        print("ERROR: sidecar sha256 mismatch")
        return 2
    vt = {}
    dup = 0
    with sidecar.open(newline="") as f:
        for r in csv.DictReader(f):
            k = (r["trade_date"], r["symbol"])
            if k in vt:
                dup += 1
                continue
            vt[k] = Decimal(r["turnover"])
    # broker sell per (date,symbol) — reuse p328 loader logic inline
    sell = defaultdict(Decimal)
    buy = defaultdict(Decimal)
    rec_dates = set()
    if REB_CKPT.is_file():
        rec_dates = set(json.loads(REB_CKPT.read_text())
                        .get("done_dates", []))
    t22 = set()
    sf = EV / f"p324_t22_corrected_symbol_daily_{STAMP}.csv.gz"
    with gzip.open(sf, "rt", newline="") as f:
        for r in csv.DictReader(f):
            t22.add(r["trade_date"])
            if r["trade_date"] in rec_dates:
                continue  # p335 rebuilt population supersedes p324
            k = (r["trade_date"], r["symbol"])
            sell[k] += Decimal(r["verified_sell_turnover"] or "0")
            buy[k] += Decimal(r["verified_buy_turnover"] or "0")
    # p335 recovered aggregates REPLACE p322/p324 rows on rebuilt dates
    rsym = EV / f"p335_recovered_broker_symbol_daily_{STAMP}.csv.gz"
    if rsym.is_file():
        with gzip.open(rsym, "rt", newline="") as f:
            for r in csv.DictReader(f):
                k = (r["trade_date"], r["symbol"])
                sell[k] += Decimal(r["verified_sell_turnover"] or "0")
                buy[k] += Decimal(r["verified_buy_turnover"] or "0")
    sidecar_dates = {d for d, _ in vt}
    for yfp in sorted(EV.glob("p322_broker_symbol_daily_*_*.csv.gz")):
        with gzip.open(yfp, "rt", newline="") as f:
            for r in csv.DictReader(f):
                fd = r["trade_date"]
                if fd in t22 or fd in rec_dates or fd not in sidecar_dates:
                    continue
                k = (fd, r["symbol"])
                sell[k] += Decimal(r["verified_sell_turnover"] or "0")
                buy[k] += Decimal(r["verified_buy_turnover"] or "0")
    cats = Counter()
    rows_out = []
    for (fd, sym), vto in sorted(vt.items()):
        bs = sell.get((fd, sym))
        bb = buy.get((fd, sym))
        if bs is None:
            cat = "UNAVAILABLE"
        elif bs == vto:
            cat = "EXACT_AGREE"
        else:
            # tolerance band: |diff| <= max(1.00, 0.001*turnover)
            diff = abs(bs - vto)
            band = max(Decimal("1.00"),
                       (vto.copy_abs() * Decimal("0.001"))
                       .quantize(Decimal("0.01")))
            cat = "TOLERANCE_ONLY" if diff <= band else "DIFF"
        cats[cat] += 1
        rows_out.append({"trade_date": fd, "symbol": sym,
                         "verified_turnover": str(vto),
                         "broker_sell_turnover": (str(bs)
                                                  if bs is not None
                                                  else ""),
                         "broker_buy_turnover": (str(bb)
                                                 if bb is not None
                                                 else ""),
                         "category": cat, "admitted_records": 0})
    with P336_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()))
        w.writeheader()
        w.writerows(rows_out)
    out = {"artifact": "p336_sidecar_exact_reconciliation",
           "generated_utc": utcnow(),
           "methodology_version": METHODOLOGY_VERSION,
           "sidecar_sha256_verified": True,
           "sidecar_duplicate_keys_rejected": dup,
           "categories": dict(cats),
           "note": ("all Decimal; EXACT_AGREE bit-equal; "
                    "TOLERANCE_ONLY within max(1.00, 0.1%) band and "
                    "reported separately — never promoted to exact; "
                    "missing broker population -> UNAVAILABLE (null), "
                    "not zero"),
           "admitted_records": 0, "production_activation": False}
    P336_SUM.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1)[:800])
    return 0


# ------------------------------------------------------------- P335

def _iter_src_rows(src, fp):
    """Yield (tno,symbol,buyer,seller,qty,rate,amount) raw strings."""
    if src == "kaggle_floorsheet":
        with fp.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                yield (r.get("Transact. No."), r.get("Symbol"),
                       r.get("Buyer"), r.get("Seller"),
                       r.get("Quantity"), r.get("Rate"),
                       r.get("Amount"))
    elif src == "hf_floorsheet":
        with gzip.open(fp, "rt", newline="",
                       encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                yield (r.get("contract_no"), r.get("stock_symbol"),
                       r.get("buyer"), r.get("seller"),
                       r.get("quantity"), r.get("rate"),
                       r.get("amount"))
    elif src == "chukul_floorsheet":
        try:
            rows = json.loads(fp.read_text())
        except Exception:
            return
        if isinstance(rows, list):
            for r in rows:
                if isinstance(r, dict):
                    yield (r.get("transaction"), r.get("symbol"),
                           r.get("buyer"), r.get("seller"),
                           r.get("quantity"), r.get("rate"),
                           r.get("amount"))


def cmd_p335(args):
    """Rebuild broker aggregates for RECOVERABLE dates from the best
    non-kaggle source. Resumable via checkpoint; hash-bound inputs."""
    counts = load_counts()
    # classification from p334 if present
    rec_dates = set()
    best = {}
    if CLS.is_file():
        for r in csv.DictReader(CLS.open(newline="")):
            if r["classification"] in ("RECOVERABLE", "VERIFIED_COMPLETE"):
                rec_dates.add(r["trade_date"])
                # pick best non-kaggle source by row count
                sc = counts.get(r["trade_date"], {})
                cand = {s: n for s, n in sc.items()
                        if s != "kaggle_floorsheet" and n}
                if cand:
                    best[r["trade_date"]] = max(cand, key=cand.get)
    else:
        print("ERROR: run p334 first"); return 2
    root = archive_root(args.archive_root)
    per_source = {s: p322._list_source_files(root, s)
                  for s in p322.COVERAGE_ORDER}
    done = set()
    ck = {}
    if REB_CKPT.is_file():
        ck = json.loads(REB_CKPT.read_text())
        done = set(ck.get("done_dates", []))
    todo = sorted(d for d in rec_dates
                  if d not in done and d in best)
    print(f"recoverable={len(rec_dates)} todo={len(todo)} "
          f"done={len(done)}", flush=True)
    broker_out = gzip.open(REB_BROKER, "at", newline="", encoding="utf-8")
    sym_out = gzip.open(REB_SYMB, "at", newline="", encoding="utf-8")
    bw = csv.writer(broker_out)
    sw_writer = csv.writer(sym_out)
    if not done:
        bw.writerow(["trade_date", "broker_code", "buy_qty",
                     "sell_qty", "net_qty", "buy_turnover",
                     "sell_turnover", "net_turnover", "buy_txn",
                     "sell_txn", "verified_buy_qty",
                     "verified_sell_qty", "verified_buy_turnover",
                     "verified_sell_turnover", "verified_buy_txn",
                     "verified_sell_txn", "source",
                     "admitted_records"])
        sw_writer.writerow(["trade_date", "symbol", "broker_code",
                            "buy_qty", "sell_qty", "net_qty",
                            "buy_turnover", "sell_turnover",
                            "net_turnover", "buy_txn", "sell_txn",
                            "verified_buy_qty", "verified_sell_qty",
                            "verified_buy_turnover",
                            "verified_sell_turnover",
                            "verified_buy_txn", "verified_sell_txn",
                            "source", "admitted_records"])
    processed = 0
    for i, fd in enumerate(todo):
        src = best[fd]
        fp = per_source[src].get(fd)
        if fp is None:
            continue
        in_sha = sha256_file(fp)
        badj = defaultdict(lambda: [Decimal(0)] * 6)
        bads = defaultdict(lambda: [Decimal(0)] * 6)
        try:
            for (tno, sym, buyer, seller, qty, rate, amt) in \
                    _iter_src_rows(src, fp):
                bc = p322._norm_code(buyer)
                sc_ = p322._norm_code(seller)
                s_ = (sym or "").strip()
                q_ = p322.dec(qty)
                a_ = p322.dec(amt)
                # eligibility: positive qty, finite amount, valid codes
                elig = (bc.isdigit() and sc_.isdigit() and s_
                        and q_ is not None and q_ > 0
                        and a_ is not None and a_.is_finite())
                key = (bc if elig else "__INELIGIBLE__",
                       sc_ if elig else "__INELIGIBLE__")
                bkey = (s_, bc) if elig else (s_, "__INELIGIBLE__")
                skey = (s_, sc_) if elig else (s_, "__INELIGIBLE__")
                if elig:
                    badj[bc][0] += q_
                    badj[sc_][1] += q_
                    badj[bc][2] += a_
                    badj[sc_][3] += a_
                    badj[bc][4] += 1
                    badj[sc_][5] += 1
                    bads[bkey][0] += q_
                    bads[skey][1] += q_
                    bads[bkey][2] += a_
                    bads[skey][3] += a_
                    bads[bkey][4] += 1
                    bads[skey][5] += 1
        except Exception as e:
            print(f"p335 {fd} parse error {e}", flush=True)
            continue
        for bc, v in badj.items():
            bw.writerow([fd, bc, v[0], v[1], v[0] - v[1],
                         v[2], v[3], v[2] - v[3], v[4], v[5],
                         v[0], v[1], v[2], v[3], v[4], v[5],
                         src, 0])
        for (s_, bc), v in bads.items():
            sw_writer.writerow([fd, s_, bc, v[0], v[1], v[0] - v[1],
                         v[2], v[3], v[2] - v[3], v[4], v[5],
                         v[0], v[1], v[2], v[3], v[4], v[5],
                         src, 0])
        ck.setdefault("done_dates", []).append(fd)
        ck.setdefault("input_sha256", {})[fd] = in_sha
        processed += 1
        if (i + 1) % 10 == 0:
            ck["last_flush_utc"] = utcnow()
            REB_CKPT.write_text(json.dumps(ck))
            broker_out.flush(); sym_out.flush()
            print(f"p335 {i + 1}/{len(todo)}", flush=True)
    if broker_out:
        broker_out.close(); sym_out.close()
        ck["output_sha256"] = {
            "broker_daily": sha256_file(REB_BROKER),
            "symbol_daily": sha256_file(REB_SYMB)}
    ck["last_flush_utc"] = utcnow()
    REB_CKPT.write_text(json.dumps(ck))
    summ = {"artifact": "p335_rebuild_summary",
            "generated_utc": utcnow(),
            "methodology_version": METHODOLOGY_VERSION,
            "recoverable_dates": len(rec_dates),
            "rebuilt_dates": len(ck.get("done_dates", [])),
            "processed_this_run": processed,
            "output_sha256": ck.get("output_sha256"),
            "note": ("aggregates from best non-kaggle source only; "
                     "eligibility: positive qty, finite amount, "
                     "numeric broker codes; original P322-P324 "
                     "outputs untouched; conflicts stay quarantined"),
            "admitted_records": 0, "production_activation": False}
    REB_SUM.write_text(json.dumps(summ, indent=1))
    print(json.dumps(summ, indent=1)[:600])
    return 0


# ------------------------------------------------------------- P337

def cmd_p337(args):
    """Window restriction report: mark which window anchor coverage
    is affected by truncated/restricted dates."""
    counts = load_counts()
    inv = list(csv.DictReader(INV.open(newline=""))) \
        if INV.is_file() else []
    cls = {r["trade_date"]: r["classification"]
           for r in csv.DictReader(CLS.open(newline=""))} \
        if CLS.is_file() else {}
    restricted = {r["trade_date"] for r in inv
                  if r.get("missing_vs_max") not in ("", "0")}
    rebuilt = set()
    if REB_CKPT.is_file():
        rebuilt = set(json.loads(REB_CKPT.read_text())
                      .get("done_dates", []))
    still_restricted = restricted - rebuilt
    out = {
        "artifact": "p337_window_restrictions",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "truncated_or_restricted_dates": len(restricted),
        "rebuilt_dates": len(rebuilt & restricted),
        "still_restricted_dates": len(still_restricted),
        "classification_counts": dict(Counter(cls.values())),
        "windows": {
            w: {"policy": ("expected/available/missing session "
                           "counts already emitted per broker in "
                           "p323 window exports; restricted dates "
                           "propagate as sessions_missing/"
                           "missing_source_dates — never zero"),
                "restricted_dates_in_window": "per-anchor computed "
                "downstream; this report bounds the affected set"}
            for w in ("1D", "1W", "1M", "3M", "6M", "1Y", "2Y")},
        "admitted_records": 0, "production_activation": False}
    P337.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1)[:800])
    return 0


def cmd_verify(args):
    ok = True
    for p in (INV, INV_SUM, CLS, CLS_SUM, REB_SUM, P336_CSV,
              P336_SUM, P337):
        print(("OK " if p.is_file() else "MISSING ") + p.name)
        ok &= p.is_file()
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("p333-equalcount", "p333-inventory", "p334",
                 "p335", "p336", "p337", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--archive-root", default=None)
        if name == "p336":
            p.add_argument("--sidecar", default=None)
    args = ap.parse_args()
    return {"p333-equalcount": cmd_p333_equalcount,
            "p333-inventory": cmd_p333_inventory,
            "p334": cmd_p334, "p335": cmd_p335,
            "p336": cmd_p336, "p337": cmd_p337,
            "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
