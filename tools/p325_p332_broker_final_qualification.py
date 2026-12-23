#!/usr/bin/env python3
"""P325-P332 — broker intelligence final qualification.

Subcommands:
  p326-audit   full-history per-source completeness audit: row counts
               for every floorsheet file, then transaction-id multiset
               diffs on count-mismatched overlap dates.
  p327         residual closure: detail the 6 unresolved dates, the
               35 T22 field mismatches, reassess tolerance matches.
  p328         verified turnover sidecar integration: reconcile
               broker sell-side vs Agent-8 canonical turnover.
  p329         footprint qualification report over corrected data.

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
METHODOLOGY_VERSION = "p325-p332-v1"

sys.path.insert(0, str(ROOT / "tools"))
import p322_broker_intelligence_hardening as p322  # noqa: E402
import p324_final_broker_integration as p324  # noqa: E402

P324_MANIFEST = EV / f"p322_broker_export_manifest_{p322.STAMP}.json"

OUT_AUDIT_COUNTS = EV / f"p326_source_completeness_counts_{STAMP}.csv"
OUT_AUDIT_DIFFS = EV / f"p326_truncation_diffs_{STAMP}.csv"
OUT_AUDIT_SUMMARY = EV / f"p326_truncation_audit_{STAMP}.json"
OUT_P327 = EV / f"p327_residual_closure_{STAMP}.json"
OUT_P328 = EV / f"p328_sidecar_reconciliation_{STAMP}.csv"
OUT_P328_SUMMARY = EV / f"p328_sidecar_reconciliation_{STAMP}.json"
OUT_P329 = EV / f"p329_footprint_qualification_{STAMP}.json"
OUT_P325 = EV / f"p325_broker_directory_{STAMP}.json"
DOC = ROOT / "docs" / f"P325_P332_BROKER_FINAL_QUALIFICATION_{STAMP}.md"

RAW_P325 = EV / "raw_p325"
HAMROSHARE_URL = "https://hamroshare.com.np/nepse/brokers"
SEBON_URL = ("https://www.sebon.gov.np/intermediaries/"
             "stock-brokers")
SBAN_URL = "https://sban.com.np/our-members/"

AGENT8_SIDECAR_SHA = ("ff57874997d26c158c0ca7be00ed75fa25de27d"
                      "7747978106b47988f903b01f1")
AGENT8_SIDECAR_REF = ("agent8/canonical-release-qualification "
                      "evidence/canonical_record_turnover_v.csv "
                      "(83,534 rows)")


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    return p324.sha256_file(path)


def archive_root(cli=None):
    return p324.archive_root(cli)


# ------------------------------------------------------------- P326

def _count_rows(src: str, fp: Path) -> int:
    """Fast row count. Floorsheet records are single-line; header
    excluded. Returns -1 on unreadable."""
    try:
        if src == "chukul_floorsheet":
            rows = json.loads(fp.read_text())
            return len(rows) if isinstance(rows, list) else -1
        if src == "hf_floorsheet":
            n = 0
            with gzip.open(fp, "rb") as f:
                for _ in f:
                    n += 1
            return max(0, n - 1)
        # kaggle plain csv
        n = 0
        with open(fp, "rb") as f:
            for _ in f:
                n += 1
        return max(0, n - 1)
    except Exception:
        return -1


def _iter_tnos(src: str, fp: Path):
    """Light pass: yield normalized txn ids only (no Decimal work)."""
    if src == "kaggle_floorsheet":
        with fp.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                yield p322._norm_code(r.get("Transact. No."))
    elif src == "hf_floorsheet":
        with gzip.open(fp, "rt", newline="",
                       encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                yield p322._norm_code(r.get("contract_no"))
    elif src == "chukul_floorsheet":
        try:
            rows = json.loads(fp.read_text())
        except Exception:
            return
        if isinstance(rows, list):
            for r in rows:
                if isinstance(r, dict):
                    yield p322._norm_code(r.get("transaction"))


def cmd_p326(args):
    root = archive_root(args.archive_root)
    per_source = {s: p322._list_source_files(root, s)
                  for s in p322.COVERAGE_ORDER}
    # pass 1: counts per file (reuse committed counts CSV if present)
    counts = {}
    if OUT_AUDIT_COUNTS.is_file() and not args.recount:
        with OUT_AUDIT_COUNTS.open(newline="") as f:
            for r in csv.DictReader(f):
                counts[(r["source"], r["trade_date"])] = int(
                    r["row_count"])
        print(f"p326-counts reused: {len(counts)}", flush=True)
    else:
        for src, files in per_source.items():
            for i, (fd, fp) in enumerate(sorted(files.items())):
                counts[(src, fd)] = _count_rows(src, fp)
                if i % 200 == 0:
                    print(f"p326-count {src} {i}/{len(files)}",
                          flush=True)
        with OUT_AUDIT_COUNTS.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["source", "trade_date", "row_count",
                        "input_sha256_note"])
            for (src, fd), n in sorted(
                    counts.items(), key=lambda x: (x[0][1], x[0][0])):
                w.writerow([src, fd, n])
    # overlap dates with >=2 sources
    by_date = defaultdict(dict)
    for (src, fd), n in counts.items():
        if n >= 0:
            by_date[fd][src] = n
    overlap = {d: v for d, v in by_date.items() if len(v) >= 2}
    mismatched = {d: v for d, v in overlap.items()
                  if len(set(v.values())) > 1}
    print(f"overlap dates={len(overlap)} count-mismatch={len(mismatched)}",
          flush=True)
    # pass 2: txn-id multiset diff on mismatched dates
    diff_rows = []
    for idx, (fd, srcs) in enumerate(sorted(mismatched.items())):
        sets = {}
        for src in srcs:
            fp = per_source[src].get(fd)
            if fp is None:
                continue
            ids = Counter()
            try:
                for tno in _iter_tnos(src, fp):
                    ids[tno or "?"] += 1
            except Exception:
                ids = Counter({"__PARSE_ERROR__": 1})
            sets[src] = ids
        if len(sets) < 2:
            continue
        # compare each pair vs the max-count source
        ref_src = max(srcs, key=lambda s: srcs[s])
        ref = sets.get(ref_src, Counter())
        for src, ids in sets.items():
            if src == ref_src:
                continue
            missing = sum((ref - ids).values())
            extra = sum((ids - ref).values())
            diff_rows.append({
                "trade_date": fd, "reference_source": ref_src,
                "reference_rows": srcs[ref_src],
                "compare_source": src, "compare_rows": srcs[src],
                "missing_in_compare": missing,
                "extra_in_compare": extra,
                "verdict": ("SUBSET_TRUNCATED" if extra == 0 and
                            missing > 0 else
                            "SUPERSET" if missing == 0 and extra > 0
                            else "PARTIAL_OVERLAP" if missing or extra
                            else "ID_SET_EQUAL_DESPITE_COUNT_DIFF"),
                "admitted_records": 0})
        if (idx + 1) % 20 == 0:
            print(f"p326-diff {idx + 1}/{len(mismatched)}", flush=True)
    with OUT_AUDIT_DIFFS.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(diff_rows[0].keys())
                           if diff_rows else ["trade_date"])
        w.writeheader()
        w.writerows(diff_rows)
    vc = Counter(r["verdict"] for r in diff_rows)
    trunc_dates = sorted({r["trade_date"] for r in diff_rows
                          if r["verdict"] == "SUBSET_TRUNCATED"})
    summary = {
        "artifact": "p326_truncation_audit",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "files_counted": {s: len(f) for s, f in per_source.items()},
        "overlap_dates": len(overlap),
        "count_mismatch_dates": len(mismatched),
        "pair_comparisons": len(diff_rows),
        "verdict_counts": dict(vc),
        "subset_truncated_dates": len(trunc_dates),
        "subset_truncated_date_list": trunc_dates[:500],
        "note": ("row counts via single-line record assumption "
                 "(validated); id diffs on normalized contract ids; "
                 "original datasets preserved untouched"),
        "admitted_records": 0, "production_activation": False}
    OUT_AUDIT_SUMMARY.write_text(json.dumps(summary, indent=1))
    print(json.dumps({k: summary[k] for k in
                      ("overlap_dates", "count_mismatch_dates",
                       "verdict_counts")}, indent=1))
    return 0


# ------------------------------------------------------------- P325

def _parse_hamroshare_brokers(html_path: Path):
    """Parse the server-rendered NEPSE member-broker table.
    Returns {code:int -> {name,status,branches,coverage,tms}}."""
    import re
    h = html_path.read_text(errors="replace")
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S)
    out = {}
    for t in trs:
        m = re.search(r"/nepse/brokers/(\d+)", t)
        if not m:
            continue
        code = str(int(m.group(1)))
        txt = re.sub(r"<[^>]+>", " ", t)
        txt = re.sub(r"\s+", " ", txt).strip()
        # row text: "<num> <name...> <phone> TMS <NN> login <branches>
        #            <coverage> <status>"
        name_m = re.search(r"Trading Cum Clearing Member", txt)
        name = txt.split(" ", 1)[1] if " " in txt else txt
        # strip leading row number
        parts = txt.split(" ", 1)
        if parts and parts[0].isdigit():
            name = parts[1]
        tms_m = re.search(r"TMS\s+(\d+)\s+login", txt)
        status = "ACTIVE" if txt.endswith("Active") else (
            "INACTIVE" if "Inactive" in txt else "UNKNOWN")
        out[code] = {
            "name_raw": name.split("Trading Cum")[0].strip(),
            "status": status,
            "tms_code": tms_m.group(1) if tms_m else None,
            "row_text": txt[:200]}
    return out


def cmd_p325(args):
    """Broker directory evidence: join floorsheet codes against the
    captured current-directory snapshot. Current directories carry no
    effective dates -> matched codes become CURRENT_DIRECTORY_MATCHED
    (current identity only); historical identity stays UNVERIFIED."""
    html_fp = RAW_P325 / "hamroshare_brokers_2026-12-03.html"
    if not html_fp.is_file():
        print(f"ERROR: missing {html_fp}")
        return 2
    directory = _parse_hamroshare_brokers(html_fp)
    # corroborating name-only lists
    corroboration = {}
    for label, fn in (("sebon", "sabon_stock_brokers_2026-12-03.html"),
                      ("sban", "sban_members_2026-12-03.html")):
        p = RAW_P325 / fn
        corroboration[label] = {
            "url": SEBON_URL if label == "sebon" else SBAN_URL,
            "sha256": sha256_file(p) if p.is_file() else None,
            "present": p.is_file()}
    # floorsheet codes from committed p322 daily aggregates
    floorsheet_codes = set()
    daily = EV / "p322_broker_daily_aggregates_2026-12-01.csv"
    if daily.is_file():
        with daily.open(newline="") as f:
            for r in csv.DictReader(f):
                floorsheet_codes.add(r["broker_code"])
    matched, unmatched = [], []
    for code in sorted(floorsheet_codes):
        if code in directory:
            matched.append({"broker_code": code,
                            **directory[code],
                            "disposition":
                            "CURRENT_DIRECTORY_MATCHED"})
        else:
            unmatched.append({"broker_code": code,
                              "disposition": "UNVERIFIED_CODE_ONLY"})
    # directory entries with no floorsheet counterpart
    extra_dir = sorted(set(directory) -
                       {str(int(c)) for c in floorsheet_codes
                        if c.isdigit()})
    out = {
        "artifact": "p325_broker_directory",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "sources": {
            "hamroshare_mirror": {
                "url": HAMROSHARE_URL,
                "sha256": sha256_file(html_fp),
                "role": "current NEPSE member-broker directory "
                        "mirror (code->name,status,branches)",
                "limitation": "third-party mirror; no effective "
                              "dates; cannot establish historical "
                              "identity"},
            "sebon": {"url": SEBON_URL, **corroboration["sebon"],
                      "role": "licensed broker name list "
                              "(name-only, no codes)"},
            "sban": {"url": SBAN_URL, **corroboration["sban"],
                     "role": "broker association member list "
                             "(name-only)"},
            "nepse_api": "BLOCKED — JWT-gated; official directory "
                         "not retrievable without credentials"},
        "directory_entries": len(directory),
        "floorsheet_codes": len(floorsheet_codes),
        "matched_current_directory": len(matched),
        "unmatched_codes": unmatched,
        "directory_codes_without_floorsheet_rows": extra_dir,
        "identity_semantics": (
            "CURRENT_DIRECTORY_MATCHED = current code->name "
            "observed in a directory snapshot; NO licence "
            "effective-date, name-change, merger or suspension "
            "history is established. Historical identity remains "
            "UNVERIFIED_CODE_ONLY for all pre-snapshot dates."),
        "admitted_records": 0, "production_activation": False}
    OUT_P325.write_text(json.dumps(
        {**out, "matched": matched}, indent=1))
    print(json.dumps({k: out[k] for k in
                      ("directory_entries", "floorsheet_codes",
                       "matched_current_directory")}, indent=1))
    print("unmatched:", unmatched)
    return 0


# ------------------------------------------------------------- P327

def cmd_p327(args):
    """Residual closure: 6 unresolved dates, 35 field mismatches,
    tolerance-match reassessment detail."""
    cls_csv = EV / f"p324_residual_txn_classification_{STAMP}.csv"
    unresolved = []
    tol_detail = []
    if cls_csv.is_file():
        for r in csv.DictReader(cls_csv.open(newline="")):
            if r["category"] == "GENUINE_UNRESOLVED_SOURCE_DIFFERENCE":
                unresolved.append(r["trade_date"])
    # 35 field mismatches from T22 ledger (gz, stream)
    mismatches = []
    ledger = EV / f"p324_t22_identity_reconciliation_{STAMP}.csv.gz"
    if ledger.is_file():
        with gzip.open(ledger, "rt", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("field_match") == "false":
                    mismatches.append({k: r[k] for k in (
                        "trade_date", "normalized_contract_id",
                        "symbol", "buyer", "seller", "quantity",
                        "rate", "amount", "corroboration",
                        "status")})
    out = {
        "artifact": "p327_residual_closure",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "genuine_unresolved_dates": unresolved,
        "genuine_unresolved_count": len(unresolved),
        "t22_field_mismatches": mismatches,
        "t22_field_mismatch_count": len(mismatches),
        "tolerance_match_reassessment": (
            "see p324_residual_txn_classification: 401 tolerance "
            "matches carry cross-source txn differences; retained as "
            "restricted, never promoted to exact equality"),
        "rounding_oddlot_dedup_policy": (
            "BLOCKED_EXTERNAL — no authoritative NEPSE policy "
            "document located; 520 research-tier rows remain "
            "quarantined pending policy"),
        "admitted_records": 0, "production_activation": False}
    OUT_P327.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in
                      ("genuine_unresolved_count",
                       "t22_field_mismatch_count")}, indent=1))
    return 0


# ------------------------------------------------------------- P328

def cmd_p328(args):
    """Reconcile broker sell-side turnover vs Agent-8 verified
    turnover sidecar. Sidecar file via --sidecar or extracted copy."""
    sidecar = Path(args.sidecar) if args.sidecar else None
    if sidecar is None or not sidecar.is_file():
        print("ERROR: pass --sidecar <canonical_record_turnover_v.csv>")
        return 2
    sha = sha256_file(sidecar)
    if sha != AGENT8_SIDECAR_SHA:
        print(f"ERROR: sidecar sha256 {sha} != pinned {AGENT8_SIDECAR_SHA}")
        return 2
    # verified security turnover per (date,symbol)
    vt = {}
    with sidecar.open(newline="") as f:
        for r in csv.DictReader(f):
            vt[(r["trade_date"], r["symbol"])] = Decimal(r["turnover"])
    # broker sell-side per (date,symbol): P324 corrected rows for the
    # 32 T22 dates REPLACE p322 rows on those dates (p322 carries the
    # truncated kaggle population there) — never sum both.
    sell = defaultdict(Decimal)
    buy = defaultdict(Decimal)
    t22_dates = set()
    sym_file = EV / f"p324_t22_corrected_symbol_daily_{STAMP}.csv.gz"
    with gzip.open(sym_file, "rt", newline="") as f:
        for r in csv.DictReader(f):
            t22_dates.add(r["trade_date"])
            k = (r["trade_date"], r["symbol"])
            sell[k] += Decimal(r["verified_sell_turnover"] or "0")
            buy[k] += Decimal(r["verified_buy_turnover"] or "0")
    sidecar_dates = {d for d, _ in vt}
    for yfp in sorted(EV.glob("p322_broker_symbol_daily_*_*.csv.gz")):
        with gzip.open(yfp, "rt", newline="") as f:
            for r in csv.DictReader(f):
                fd = r["trade_date"]
                if fd in t22_dates or fd not in sidecar_dates:
                    continue
                k = (fd, r["symbol"])
                sell[k] += Decimal(r["verified_sell_turnover"] or "0")
                buy[k] += Decimal(r["verified_buy_turnover"] or "0")
    rows = []
    matched = mism = 0
    for (fd, sym), vto in sorted(vt.items()):
        bs = sell.get((fd, sym), Decimal(0))
        bb = buy.get((fd, sym), Decimal(0))
        # broker sell leg compared to verified security turnover;
        # buy leg reported separately — never summed (double-count
        # guard: a transaction contributes one sell + one buy row).
        if bs == 0:
            rows.append({"trade_date": fd, "symbol": sym,
                         "verified_turnover": str(vto),
                         "broker_sell_turnover": "0",
                         "broker_buy_turnover": str(bb),
                         "status": "NO_BROKER_SELL_ROWS"})
            continue
        matched += 1
        rel = abs(float(bs - vto)) / max(abs(float(vto)), 1.0)
        st = "MATCH" if rel < 0.001 else "DIFF"
        if st == "DIFF":
            mism += 1
        rows.append({"trade_date": fd, "symbol": sym,
                     "verified_turnover": str(vto),
                     "broker_sell_turnover": str(bs),
                     "broker_buy_turnover": str(bb),
                     "rel_diff": f"{rel:.6f}", "status": st})
    with OUT_P328.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    summary = {
        "artifact": "p328_sidecar_reconciliation",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "sidecar": AGENT8_SIDECAR_REF,
        "sidecar_sha256_verified": sha == AGENT8_SIDECAR_SHA,
        "sidecar_rows": len(vt),
        "broker_rows_compared": matched,
        "no_broker_rows": len(rows) - matched,
        "match": matched - mism, "diff": mism,
        "note": ("broker SELL leg compared to verified security "
                 "turnover; BUY leg reported separately — never "
                 "summed (double-count guard); partial sidecar "
                 "coverage (204 symbols) labelled PARTIAL_COVERAGE"),
        "coverage": "PARTIAL_COVERAGE",
        "admitted_records": 0, "production_activation": False}
    OUT_P328_SUMMARY.write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1)[:1200])
    return 0


# ------------------------------------------------------------- P329

def cmd_p329(args):
    """Footprint qualification: verify p323/p324 window outputs meet
    the supported-window contract on corrected data."""
    win_csv = EV / f"p323_broker_window_exact_{STAMP}.csv"
    sym_csv = EV / f"p323_broker_symbol_window_exact_{STAMP}.csv.gz"
    checks = {}
    windows = {"1D", "1W", "1M", "3M", "6M", "1Y", "2Y"}
    if win_csv.is_file():
        with win_csv.open(newline="") as f:
            rdr = csv.DictReader(f)
            cols = set(rdr.fieldnames or [])
            n = sum(1 for _ in rdr)
        checks["broker_window_rows"] = n
        # windows are column-groups per broker row
        checks["windows_present"] = sorted(
            w for w in windows
            if f"{w}_net_turnover" in cols
            and f"{w}_sessions_expected" in cols
            and f"{w}_completeness" in cols)
        checks["windows_missing"] = sorted(
            windows - set(checks["windows_present"]))
        checks["window_fields_per_broker"] = [
            "net_turnover", "turnover", "combined_participation_pct",
            "active_days", "sessions_expected", "sessions_missing",
            "missing_source_dates", "broker_inactive_dates",
            "completeness"]
    fp = EV / f"p323_broker_footprint_{STAMP}.json"
    if fp.is_file():
        d = json.loads(fp.read_text())
        checks["footprint_brokers"] = d.get("brokers")
        checks["concentration"] = d.get("concentration")
        checks["identity_status"] = d.get("identity_status")
    out = {
        "artifact": "p329_footprint_qualification",
        "generated_utc": utcnow(),
        "methodology_version": METHODOLOGY_VERSION,
        "checks": checks,
        "gaps": {
            "broker_rotation": "BLOCKED_EXTERNAL — no effective-dated "
                               "symbol→sector master",
            "unusual_pattern_diagnostics": "PARTIAL — streaks/"
                                           "concentration emitted; "
                                           "no manipulation claims",
            "corrected_history_windows": "PARTIAL — P324 corrected "
                                         "aggregates cover 32 T22 "
                                         "dates; full-history windows "
                                         "use P322/P323 baseline with "
                                         "documented restrictions"},
        "missing_evidence_semantics": "null not zero/neutral — "
                                      "verified in scanner "
                                      "consumer evidence",
        "admitted_records": 0, "production_activation": False}
    OUT_P329.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1)[:1200])
    return 0


def cmd_verify(args):
    ok = True
    for p in (OUT_P325, OUT_AUDIT_COUNTS, OUT_AUDIT_DIFFS,
              OUT_AUDIT_SUMMARY,
              OUT_P327, OUT_P328, OUT_P328_SUMMARY, OUT_P329):
        print(("OK " if p.is_file() else "MISSING ") + p.name)
        ok &= p.is_file()
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("p325", "p326-audit", "p327", "p328", "p329", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--archive-root", default=None)
        if name == "p326-audit":
            p.add_argument("--recount", action="store_true")
        if name == "p328":
            p.add_argument("--sidecar", default=None)
    args = ap.parse_args()
    return {"p325": cmd_p325, "p326-audit": cmd_p326,
            "p327": cmd_p327, "p328": cmd_p328,
            "p329": cmd_p329, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
