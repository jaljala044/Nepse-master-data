#!/usr/bin/env python3
"""P266 Phase 2 — adjudicate the 2,187-row 2015-2016 gap inventory.

Reads committed evidence only (no archive rescan, no new collection):

  - evidence/p266_gap_inventory_2015_2016_2026-12-01.csv   inventory
  - evidence/p213_reconstructed_ohlcv_v2/<date>.csv        floorsheet-
        derived OHLCV (open=first trade rate, close=last trade rate)
  - verified/ohlcv/daily/ohlcv_verified_{year}.csv         official
        control bars
  - evidence/p267_recovered_session_staging_2026-12-01.json
        Phase-1 restricted-staging result (six SESSION_NO_BARS dates)
  - evidence/p128_p267_owner_rescan_disposition_2026-12-17.json
        owner rescan dispositions (seven FS_DATE_MISSING dates)
  - evidence/p131_contract_exception_ledger_2026-11-30/
        exception_rows.csv                                contract rows

Every inventory row gets a proposed adjudication. Nothing is admitted:
``admitted_records=0`` and ``production_activation=false`` are enforced
by CHECK constraints in the staging DB. Rows owned by other agents
(chatgpt/gemini categories) receive evidence-backed proposals only —
final status changes remain with the assigned owners.

Usage:
  python3 tools/p266_phase2_adjudication.py run
  python3 tools/p266_phase2_adjudication.py stage [--db PATH]
  python3 tools/p266_phase2_adjudication.py verify [--db PATH]
"""
import argparse
import csv
import io
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"
STAMP = "2026-12-17"
INV_CSV = EVID / "p266_gap_inventory_2015_2016_2026-12-01.csv"
RECON_DIR = EVID / "p213_reconstructed_ohlcv_v2"
VERIFIED_DIR = ROOT / "verified" / "ohlcv" / "daily"
P267_SUMMARY = EVID / "p267_recovered_session_staging_2026-12-01.json"
P267_DB = ROOT / "data" / "p267_recovered_sessions.sqlite"
P267_BARS = EVID / "p267_recovered_bars_2026-12-01.csv"
P267_CONTROLS = EVID / "p267_floorsheet_controls_2026-12-01.csv"
P267_CONFLICTS = EVID / "p267_recovered_conflicts_2026-12-01.csv"
P267_MISMATCHES = EVID / "p267_bar_control_mismatches_2026-12-01.csv"
P128_DISPO = EVID / "p128_p267_owner_rescan_disposition_2026-12-17.json"
EXC_CSV = EVID / "p131_contract_exception_ledger_2026-11-30" / \
    "exception_rows.csv"

OUT_CSV = EVID / f"p266_phase2_adjudication_{STAMP}.csv"
OUT_JSON = EVID / f"p266_phase2_adjudication_{STAMP}.json"
DEFAULT_DB = ROOT / "data" / "p266_phase2_adjudication.sqlite"

# chatgpt-owned categories: evidence-backed proposals only.
OWNER_REVIEW_CATEGORIES = {
    "LIFECYCLE_REVIEW", "SPECIAL_CASE_REFERENCE",
    "SESSION_CALENDAR_CONFLICT",
}


def _dec(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "")
    if s == "":
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _load_recon(dates):
    """(date, symbol) -> floorsheet-derived OHLCV row."""
    out = {}
    for d in dates:
        p = RECON_DIR / f"{d}.csv"
        if not p.is_file():
            continue
        for r in csv.DictReader(p.open(newline="",
                                        encoding="utf-8-sig")):
            out[(d, r["symbol"])] = {
                "open": _dec(r.get("first_rate")),
                "high": _dec(r.get("high")),
                "low": _dec(r.get("low")),
                "close": _dec(r.get("last_rate")),
                "volume": _dec(r.get("volume")),
                "turnover": _dec(r.get("turnover")),
                "txn_count": r.get("txn_count", ""),
            }
    return out


def _load_verified(dates):
    """(symbol, date) -> official control row; plus per-symbol date lists."""
    years = sorted({d[:4] for d in dates} | {"2014"})
    by_key = {}
    by_sym = defaultdict(list)
    for y in years:
        p = VERIFIED_DIR / f"ohlcv_verified_{y}.csv"
        if not p.is_file():
            continue
        for r in csv.DictReader(p.open(newline="",
                                        encoding="utf-8-sig")):
            d = r.get("trade_date") or r.get("date") or ""
            if not d:
                continue
            row = {f: _dec(r.get(f)) for f in
                   ("open", "high", "low", "close", "volume")}
            by_key[(r["symbol"], d)] = row
            by_sym[r["symbol"]].append(d)
    for s in by_sym:
        by_sym[s].sort()
    return by_key, by_sym


def _verified_p267_date_bars(date, summary):
    """Return staged bar count only after full evidence/database read-back."""
    expected = (summary.get("per_date") or {}).get(date) or {}
    expected_bars = expected.get("bars", 0)
    expected_controls = expected.get("controls", 0)
    if (not isinstance(expected_bars, int) or expected_bars <= 0
            or not isinstance(expected_controls, int) or expected_controls < 0):
        return 0
    paths = (P267_BARS, P267_CONTROLS, P267_CONFLICTS, P267_MISMATCHES)
    if not P267_DB.is_file() or not P267_SUMMARY.is_file() or not all(p.is_file() for p in paths):
        return 0
    import hashlib

    def read_snapshot(path):
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        rows = list(csv.DictReader(io.StringIO(
            raw.decode("utf-8-sig"), newline="")))
        return digest, rows

    try:
        evidence = {
            "bars": (P267_BARS, "bars_csv_sha256"),
            "controls": (P267_CONTROLS, "controls_csv_sha256"),
            "conflicts": (P267_CONFLICTS, "conflicts_csv_sha256"),
            "mismatches": (P267_MISMATCHES, "mismatches_csv_sha256"),
        }
        snapshots = {
            label: read_snapshot(path)
            for label, (path, _) in evidence.items()
        }
        actual_evidence = {
            label: snapshot[0] for label, snapshot in snapshots.items()
        }
        if summary.get("evidence_sha256") != actual_evidence:
            return 0
        expected_rows = {
            label: [row for row in snapshot[1] if row.get("trade_date") == date]
            for label, snapshot in snapshots.items()
        }
        with closing(sqlite3.connect(
                f"{P267_DB.resolve().as_uri()}?mode=ro", uri=True)) as con:
            scope = con.execute(
                "SELECT admitted,production_activation,source_manifest "
                "FROM release_scope").fetchall()
            if (len(scope) != 1 or scope[0][0] != 0 or scope[0][1] != 0):
                return 0
            manifest = json.loads(scope[0][2])
            if (manifest.get("summary") != summary
                    or json.loads(P267_SUMMARY.read_text(encoding="utf-8")) != summary):
                return 0
            if any(manifest.get(key) != actual_evidence[label]
                   for label, (_, key) in evidence.items()):
                return 0

            bars_expected = sorted(
                (r["trade_date"], r["symbol"], r["open"], r["high"], r["low"],
                 r["close"], r["volume"], r["turnover"], r.get("prev_close", ""),
                 r["geometry_class"], int(r["open_carry_verified"]),
                 r["resolution"], r["payloads"])
                for r in expected_rows["bars"])
            bars_actual = con.execute(
                """SELECT trade_date,symbol,open,high,low,close,volume,turnover,
                          prev_close,geometry_class,open_carry_verified,
                          resolution,payloads
                   FROM recovered_bars WHERE trade_date=? ORDER BY symbol""",
                (date,)).fetchall()
            if (len(bars_expected) != expected_bars
                    or bars_actual != bars_expected):
                return 0

            controls_expected = sorted(
                (r["trade_date"], r["symbol"], int(r["txn_count"]),
                 r["shares"], r["turnover"])
                for r in expected_rows["controls"])
            controls_actual = con.execute(
                """SELECT trade_date,symbol,txn_count,shares,turnover
                   FROM floorsheet_controls WHERE trade_date=? ORDER BY symbol""",
                (date,)).fetchall()
            if (len(controls_expected) != expected_controls
                    or controls_actual != controls_expected):
                return 0

            conflicts_expected = sorted(
                (r["trade_date"], r["symbol"], r["field"], r["values"], r["payloads"])
                for r in expected_rows["conflicts"])
            conflicts_actual = con.execute(
                """SELECT trade_date,symbol,field,conflict_values,payloads
                   FROM symbol_conflicts WHERE trade_date=?
                   ORDER BY symbol,field,conflict_values,payloads""",
                (date,)).fetchall()
            if conflicts_actual != conflicts_expected:
                return 0

            mismatches_expected = sorted(
                (r["trade_date"], r["symbol"], r["field"], r["class"],
                 r["bar_value"], r["floorsheet_value"])
                for r in expected_rows["mismatches"])
            mismatches_actual = con.execute(
                """SELECT trade_date,symbol,field,class,bar_value,floorsheet_value
                   FROM control_mismatches WHERE trade_date=?
                   ORDER BY symbol,field,class,bar_value,floorsheet_value""",
                (date,)).fetchall()
            if mismatches_actual != mismatches_expected:
                return 0
            return len(bars_actual)
    except (OSError, csv.Error, sqlite3.Error, ValueError, TypeError, KeyError):
        return 0

def _prev_close(by_key, by_sym, symbol, date):
    dates = [d for d in by_sym.get(symbol, []) if d < date]
    if not dates:
        return None
    row = by_key.get((symbol, dates[-1]))
    return row.get("close") if row else None


def adjudicate_ohlcv(r, recon, verified, vsym):
    """Field-level adjudication of one OHLCV_RECONCILIATION_CONFLICT."""
    date, sym = r["trade_date"], r["symbol"]
    rc = recon.get((date, sym))
    vo = verified.get((sym, date))
    if rc is None:
        return "EVIDENCE_MISSING", "no floorsheet-derived recon row"
    if vo is None:
        return "EVIDENCE_MISSING", "no official control row"
    # recompute diffs recon-vs-official per field
    pairs = [("open", "open"), ("high", "high"), ("low", "low"),
             ("close", "close"), ("volume", "volume")]
    diffs = [vf for rf, vf in pairs
             if rc.get(rf) is not None and vo.get(vf) is not None
             and rc[rf] != vo[vf]]
    missing = [vf for rf, vf in pairs
               if rc.get(rf) is None or vo.get(vf) is None]
    if not diffs:
        return "RECONCILED_EXACT", "recomputed fields all match"
    explained = []
    unexplained = []
    for f in diffs:
        if f == "open":
            pc = _prev_close(verified, vsym, sym, date)
            if pc is not None and vo["open"] == pc:
                explained.append(
                    f"open=official prev_close {pc} (carry artifact; "
                    f"recon first trade {rc['open']})")
            else:
                unexplained.append(f"open recon={rc['open']} "
                                   f"official={vo['open']}")
        elif f == "close":
            lo, hi = vo.get("low"), vo.get("high")
            if (lo is not None and hi is not None
                    and lo <= rc["close"] <= hi):
                explained.append(
                    f"close=last trade {rc['close']} vs official "
                    f"settlement {vo['close']} (semantic difference; "
                    f"within official range)")
            else:
                unexplained.append(f"close recon={rc['close']} "
                                   f"official={vo['close']}")
        elif f == "volume":
            unexplained.append(f"volume recon={rc['volume']} "
                               f"official={vo['volume']}")
        else:
            unexplained.append(f"{f} recon={rc.get(f)} "
                               f"official={vo.get(f)}")
    detail = "; ".join(explained + unexplained)
    if unexplained:
        return "NEEDS_REVIEW", detail
    return "RESOLVED_SEMANTIC_DIFFERENCE", detail


def adjudicate_presence(r, recon, verified):
    date, sym = r["trade_date"], r["symbol"]
    rc = recon.get((date, sym))
    if rc is not None:
        return ("FLOORSHEET_PRESENT_WITH_TRANSACTIONS",
                f"recon row txn_count={rc['txn_count']} "
                f"volume={rc['volume']} turnover={rc['turnover']}")
    vo = verified.get((sym, date))
    if vo is not None and vo.get("volume") not in (None, Decimal(0)):
        return ("TRADED_OFFICIAL_BAR_NO_FLOORsheet_COVERAGE",
                f"official bar volume={vo['volume']} but no "
                "floorsheet-derived row")
    return "NO_EVIDENCE_REMAINS", "no floorsheet recon row and no " \
        "positive-volume official bar"


def adjudicate_contract(r, exc_by_cid):
    av = r["actual_value"] or ""
    cid = r["gap_id"].rsplit("-", 1)[-1]
    exc = exc_by_cid.get((r["trade_date"], cid))
    if av.startswith("CONTRACT_ID_DUPLICATE"):
        if exc is not None:
            return ("DUPLICATE_CONTRACT_QUARANTINED",
                    f"exception={exc.get('exception')} "
                    f"detail={exc.get('detail') or exc.get('row_number')}")
        return "DUPLICATE_CONTRACT_QUARANTINED", "contract_id in gap_id"
    # amount=... diff=...
    try:
        diff = Decimal(av.rsplit("diff=", 1)[1])
    except (IndexError, InvalidOperation):
        diff = None
    if diff is not None and abs(diff) <= Decimal("1"):
        return ("AMOUNT_ROUNDING_EXCEPTION_QUARANTINED",
                f"{av}; sub-1-NPR rate*qty rounding, row stays "
                "excluded")
    return "MATERIAL_ARITHMETIC_REVIEW", av or "unparsed"


def cmd_run(args) -> int:
    inv = list(csv.DictReader(INV_CSV.open(newline="",
                                            encoding="utf-8-sig")))
    dates = sorted({r["trade_date"] for r in inv if r["trade_date"]})
    recon = _load_recon(dates)
    verified, vsym = _load_verified(dates)

    p267 = json.loads(P267_SUMMARY.read_text()) \
        if P267_SUMMARY.is_file() else {}
    p128 = json.loads(P128_DISPO.read_text()) \
        if P128_DISPO.is_file() else {}
    ses_bars = {d: _verified_p267_date_bars(d, p267)
                for d in (p267.get("per_date") or {})}
    fs_not_found = {d for d, v in
                    (p128.get("per_date_disposition") or {}).items()
                    if v.get("decision") == "NOT_FOUND"}

    exc_by_cid = {}
    if EXC_CSV.is_file():
        for e in csv.DictReader(EXC_CSV.open(newline="",
                                             encoding="utf-8-sig")):
            exc_by_cid[(e["trade_date"], e["contract_id"])] = e

    out = []
    for r in inv:
        cat = r["category"]
        verdict, detail = "OWNER_REVIEW", "assigned to another agent"
        if cat == "FS_DATE_MISSING":
            if r["trade_date"] in fs_not_found:
                verdict = "NOT_FOUND_CONFIRMED"
                detail = ("owner rescan + P271 bounded search: no "
                          "floorsheet records in any mounted archive")
            else:
                verdict, detail = "NEEDS_REVIEW", "no rescan record"
        elif cat == "SESSION_NO_BARS":
            staged_bars = ses_bars.get(r["trade_date"], 0)
            if staged_bars > 0:
                verdict = "STAGED_RESTRICTED_P267"
                detail = (f"{staged_bars} bars read-back verified in "
                          "data/p267_recovered_sessions.sqlite; "
                          "admitted_records=0")
            else:
                verdict, detail = (
                    "NEEDS_REVIEW",
                    "P267 staging database/evidence-set read-back not verified")
        elif cat == "CALENDAR_PHANTOM_DATE":
            verdict = "PHANTOM_CONFIRMED_EXCLUDE"
            detail = ("chukul phantom bars on non-session date; "
                      "ingest filter documented")
        elif cat == "OHLCV_RECONCILIATION_CONFLICT":
            verdict, detail = adjudicate_ohlcv(r, recon, verified, vsym)
        elif cat == "FLOORSHEET_PRESENCE_GAP":
            verdict, detail = adjudicate_presence(r, recon, verified)
        elif cat == "CONTRACT_ROW_EXCEPTION":
            verdict, detail = adjudicate_contract(r, exc_by_cid)
        elif cat in OWNER_REVIEW_CATEGORIES:
            verdict, detail = "OWNER_REVIEW", \
                f"{cat} owned by chatgpt; evidence refs preserved"
        out.append({
            "gap_id": r["gap_id"], "category": cat,
            "trade_date": r["trade_date"], "symbol": r["symbol"],
            "owner": r["owner"], "validation_status":
            r["validation_status"],
            "proposed_status": verdict, "adjudication_detail": detail,
            "evidence_refs": r["evidence_refs"],
            "admitted_records": "0"})

    with OUT_CSV.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)

    summary = {
        "admitted_records": 0,
        "production_activation": False,
        "artifact": "p266_phase2_adjudication",
        "inventory_csv": str(INV_CSV),
        "inventory_rows": len(inv),
        "verdict_counts": dict(Counter(o["proposed_status"]
                                       for o in out)),
        "by_category": {c: dict(Counter(
            o["proposed_status"] for o in out if o["category"] == c))
            for c in sorted({o["category"] for o in out})},
        "recon_rows_loaded": len(recon),
        "verified_keys_loaded": len(verified),
    }
    OUT_JSON.write_text(json.dumps(summary, indent=1,
                                   sort_keys=True) + "\n")
    print(json.dumps(summary, indent=1, sort_keys=True))
    return 0


def cmd_stage(args) -> int:
    db = Path(args.db)
    rows = list(csv.DictReader(OUT_CSV.open(newline="",
                                            encoding="utf-8-sig")))
    summary = json.loads(OUT_JSON.read_text())
    db.parent.mkdir(parents=True, exist_ok=True)
    if db.exists():
        db.unlink()
    with closing(sqlite3.connect(str(db))) as con:
        con.execute("""CREATE TABLE adjudications(
            gap_id TEXT PRIMARY KEY, category TEXT NOT NULL,
            trade_date TEXT, symbol TEXT, owner TEXT,
            validation_status TEXT, proposed_status TEXT NOT NULL,
            adjudication_detail TEXT, evidence_refs TEXT,
            admitted_records INTEGER NOT NULL CHECK(admitted_records=0))""")
        con.execute("""CREATE TABLE release_scope(
            scope TEXT, admitted INTEGER CHECK(admitted=0),
            production_activation INTEGER CHECK(production_activation=0),
            source_manifest TEXT)""")
        con.executemany(
            "INSERT INTO adjudications VALUES(?,?,?,?,?,?,?,?,?,?)",
            [(r["gap_id"], r["category"], r["trade_date"],
              r["symbol"], r["owner"], r["validation_status"],
              r["proposed_status"], r["adjudication_detail"],
              r["evidence_refs"], int(r["admitted_records"]))
             for r in rows])
        con.execute(
            "INSERT INTO release_scope VALUES(?,?,?,?)",
            ("RESTRICTED_STAGING_ONLY", 0, 0,
             json.dumps({"adjudication_csv_sha256": _sha256(OUT_CSV),
                         "summary": summary}, sort_keys=True)))
        con.commit()
    print(f"staged {len(rows)} adjudications -> {db}")
    return 0


def _sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_verify(args) -> int:
    db = Path(args.db)
    rows = list(csv.DictReader(OUT_CSV.open(newline="",
                                            encoding="utf-8-sig")))
    with closing(sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro",
                                 uri=True)) as con:
        got = con.execute(
            "SELECT gap_id,category,trade_date,symbol,owner,"
            "validation_status,proposed_status,adjudication_detail,"
            "evidence_refs,admitted_records FROM adjudications "
            "ORDER BY gap_id").fetchall()
        exp = sorted(
            (r["gap_id"], r["category"], r["trade_date"], r["symbol"],
             r["owner"], r["validation_status"], r["proposed_status"],
             r["adjudication_detail"], r["evidence_refs"],
             int(r["admitted_records"])) for r in rows)
        _require(got == exp, "adjudication read-back mismatch")
        scope = con.execute("SELECT * FROM release_scope").fetchall()
        _require(len(scope) == 1 and scope[0][1] == 0
                 and scope[0][2] == 0, "release scope gate violated")
    print(f"verify OK: {len(exp)} adjudications; "
          "admitted=0 production_activation=0")
    return 0


def _require(cond, reason):
    if not cond:
        raise ValueError(reason)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run").set_defaults(fn=cmd_run)
    ps = sub.add_parser("stage")
    ps.add_argument("--db", default=str(DEFAULT_DB))
    ps.set_defaults(fn=cmd_stage)
    pv = sub.add_parser("verify")
    pv.add_argument("--db", default=str(DEFAULT_DB))
    pv.set_defaults(fn=cmd_verify)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
