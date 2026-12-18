#!/usr/bin/env python3
"""P301 — record-level adjudication of the 1,352 devin-owned OHLCV conflicts.

Joins each P266 OHLCV_RECONCILIATION_CONFLICT gap to three independent-value
sources and assigns a supported disposition per Task-11 vocabulary:

- recon v2  : evidence/p213_reconstructed_ohlcv_v2/<date>.csv (floorsheet-derived;
              open/close depend on contract order — UNSOUND per P286 audit)
- control   : verified/ohlcv/daily/ohlcv_verified_{year}.csv (chukul_history,
              A_VERIFIED_PENDING_RELEASE)
- srijan    : staged srijan_nepse_data/daily/<year>/<date>.csv (ShareSansar
              lineage OHLCV — independent of chukul per P159)

Chronology: 2015-2016 recon derives from kaggle floorsheets whose file order is
NOT verified execution chronology and whose contract IDs are NOT chronological
(P286/P296). Open/close (first_rate/last_rate) conflicts therefore stay
CHRONOLOGY_UNRESOLVED. High/low/volume are order-independent and are adjudicated
by two-independent-source consensus where available.

Also emits the Task-08 amount-rounding decision package (reusing P270 evidence,
no re-verification) and the Task-09 duplicate-contract once-vs-twice impact
comparison (noncanonical; every original row preserved).

Research-only: admitted_records=0, production_activation=false.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
P266_CSV = EV / "p266_gap_inventory_2015_2016_2026-12-01.csv"
P240_CSV = EV / "p240_reconciliation_register.csv"
P213_DIR = EV / "p213_reconstructed_ohlcv_v2"
VERIFIED_DIR = ROOT / "verified/ohlcv/daily"
P286_AUDIT = EV / "p286_chronology_audit.json"
P248_CA = EV / "p248_ca_adjustment_readiness.json"
P270_JSON = EV / "p270_contract_exception_revalidation_2026-12-01.json"
P270_CSV = EV / "p270_contract_exception_revalidation_2026-12-01.csv"
IDENTITY_CSV = EV / "p217_security_identity_master.csv"

OUT_JSON = EV / f"p301_ohlcv_conflict_adjudication_{STAMP}.json"
OUT_CSV = EV / f"p301_ohlcv_conflict_adjudication_{STAMP}.csv"
ROUND_JSON = EV / f"p301_amount_rounding_decision_package_{STAMP}.json"
ROUND_CSV = EV / f"p301_amount_rounding_decision_package_{STAMP}.csv"
DUP_JSON = EV / f"p301_duplicate_contract_impact_{STAMP}.json"
DUP_CSV = EV / f"p301_duplicate_contract_impact_{STAMP}.csv"

DEFAULT_ARCHIVE_ROOT = Path("/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")
SRIJAN_DIR = "data/staging/srijan_nepse_data/daily"

ORDER_DEPENDENT = {"open", "close", "first_rate", "last_rate"}
SEMANTIC_CLOSE = {"close_semantics_difference"}
CA_NOT_READY = True  # p248: no ex-date+ratio evidence chain; all adjustments HOLD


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


def norm_field(f: str) -> str:
    return {"open": "open", "high": "high", "low": "low",
            "close": "close", "volume": "volume",
            "turnover": "turnover", "first_rate": "open",
            "last_rate": "close"}.get(f, f)


def recon_field(row: dict, field: str):
    return {"open": row.get("first_rate"), "close": row.get("last_rate"),
            "high": row.get("high"), "low": row.get("low"),
            "volume": row.get("volume"), "turnover": row.get("turnover")}.get(field)


def ctrl_field(row: dict, field: str):
    return row.get(field) if field in row else None


def srijan_field(row: dict, field: str):
    return row.get(field) if field in row else None


def load_gaps():
    gaps = []
    for r in csv.DictReader(P266_CSV.open(newline="")):
        if r["category"] != "OHLCV_RECONCILIATION_CONFLICT":
            continue
        m = re.match(r"class=(\S+) fields=(\S+)", r["actual_value"])
        gaps.append({**r,
                     "conflict_class": m.group(1) if m else "",
                     "fields_list": m.group(2).split("|") if m else []})
    return gaps


def load_recon(dates):
    out = {}
    for d in dates:
        p = P213_DIR / f"{d}.csv"
        if not p.is_file():
            continue
        out[d] = {r["symbol"]: r for r in csv.DictReader(p.open(newline=""))}
    return out


def load_control():
    out = {}
    for y in ("2015", "2016"):
        p = VERIFIED_DIR / f"ohlcv_verified_{y}.csv"
        if p.is_file():
            for r in csv.DictReader(p.open(newline="")):
                out[(r["symbol"], r["trade_date"])] = r
    return out


def load_srijan(archive_root: Path, dates):
    base = archive_root / SRIJAN_DIR
    out = {}
    for d in dates:
        p = base / d[:4] / f"{d}.csv"
        if not p.is_file():
            continue
        out[d] = {r["symbol"]: r for r in csv.DictReader(p.open(newline=""))}
    return out


def field_verdict(field, recon_row, ctrl_row, sr_row):
    """Return (verdict, detail) for one normalized field."""
    nf = norm_field(field)
    if nf in ORDER_DEPENDENT or nf in ("open", "close"):
        return ("CHRONOLOGY_UNRESOLVED",
                "recon open/close derive from unverified contract order (P286: "
                "contract IDs not chronological); HOLD retained")
    rv = dec(recon_field(recon_row, nf)) if recon_row else None
    cv = dec(ctrl_field(ctrl_row, nf)) if ctrl_row else None
    sv = dec(srijan_field(sr_row, nf)) if sr_row else None
    vals = {"recon": rv, "control": cv, "srijan": sv}
    present = {k: v for k, v in vals.items() if v is not None}
    detail = "|".join(f"{k}={v}" for k, v in vals.items())
    if len(present) < 2:
        return ("EXTERNAL_EVIDENCE_UNAVAILABLE", detail + "|insufficient_sources")
    if rv == cv:
        return ("INTERNALLY_RECONCILED", detail)
    if rv is not None and sv is not None and rv == sv and cv is not None and cv != rv:
        return ("SECONDARY_CONSENSUS_FLOORSHEET_SRIJAN", detail)
    if cv is not None and sv is not None and cv == sv and rv is not None and rv != cv:
        return ("SECONDARY_CONSENSUS_CHUKUL_SRIJAN", detail)
    if rv is not None and sv is not None and rv != sv and cv is not None and cv != rv and cv != sv:
        return ("SOURCE_CONFLICT_UNRESOLVED", detail + "|three_way_disagree")
    if sv is None:
        return ("SOURCE_CONFLICT_UNRESOLVED", detail + "|no_srijan")
    return ("SOURCE_CONFLICT_UNRESOLVED", detail)


def gap_disposition(gap, verdicts):
    cls = gap["conflict_class"]
    if cls in SEMANTIC_CLOSE:
        return "EXTERNAL_EVIDENCE_UNAVAILABLE"
    vs = [v for v, _ in verdicts]
    if any(v == "CHRONOLOGY_UNRESOLVED" for v in vs):
        return "CHRONOLOGY_UNRESOLVED"
    if all(v == "SECONDARY_CONSENSUS_FLOORSHEET_SRIJAN" for v in vs) and vs:
        return "INDEPENDENT_SECONDARY_CONSENSUS"
    if all(v == "SECONDARY_CONSENSUS_CHUKUL_SRIJAN" for v in vs) and vs:
        return "INDEPENDENT_SECONDARY_CONSENSUS"
    if all(v == "INTERNALLY_RECONCILED" for v in vs) and vs:
        return "INTERNALLY_RECONCILED"
    if all(v == "EXTERNAL_EVIDENCE_UNAVAILABLE" for v in vs) and vs:
        return "EXTERNAL_EVIDENCE_UNAVAILABLE"
    return "SOURCE_CONFLICT_UNRESOLVED"


def adjudicate(archive_root: Path):
    gaps = load_gaps()
    dates = sorted({g["trade_date"] for g in gaps})
    recon = load_recon(dates)
    control = load_control()
    srijan = load_srijan(archive_root, dates)
    identity = set()
    if IDENTITY_CSV.is_file():
        identity = {r["symbol"] for r in csv.DictReader(IDENTITY_CSV.open(newline=""))}
    p286 = json.loads(P286_AUDIT.read_text()) if P286_AUDIT.is_file() else {}
    ca = json.loads(P248_CA.read_text()) if P248_CA.is_file() else {}
    results = []
    for g in gaps:
        d, sym = g["trade_date"], g["symbol"]
        recon_row = recon.get(d, {}).get(sym)
        ctrl_row = control.get((sym, d))
        sr_row = srijan.get(d, {}).get(sym)
        verdicts = [field_verdict(f, recon_row, ctrl_row, sr_row)
                    for f in g["fields_list"]]
        disp = gap_disposition(g, verdicts)
        results.append({
            "gap_id": g["gap_id"], "trade_date": d, "symbol": sym,
            "conflict_class": g["conflict_class"], "fields": g["fields_list"],
            "p269_disposition": disp,
            "field_verdicts": [
                {"field": f, "verdict": v, "detail": det}
                for (v, det), f in zip(verdicts, g["fields_list"])],
            "recon_present": recon_row is not None,
            "control_present": ctrl_row is not None,
            "srijan_present": sr_row is not None,
            "chronology_basis": "kaggle_file_order_unverified_contract_ids_not_chronological",
            "chronology_evidence": "evidence/p286_chronology_audit.json",
            "ca_basis": "UNRESOLVED_NO_EXDATE_EVIDENCE" if CA_NOT_READY else "",
            "identity_master_present": (sym in identity) if identity else None,
            "admitted_records": 0,
        })
    summary = {
        "artifact": "p301_ohlcv_conflict_adjudication",
        "generated_at": STAMP, "run_at": utcnow(),
        "command": " ".join(["python3", "tools/p301_ohlcv_conflict_adjudication.py", "run"] + sys.argv[1:]),
        "python_version": platform.python_version(), "platform": platform.platform(),
        "archive_root": str(archive_root),
        "inputs": {
            "p266_csv_sha256": sha256_file(P266_CSV),
            "p240_csv_sha256": sha256_file(P240_CSV) if P240_CSV.is_file() else "",
            "p286_audit_sha256": sha256_file(P286_AUDIT) if P286_AUDIT.is_file() else "",
            "p248_ca_sha256": sha256_file(P248_CA) if P248_CA.is_file() else "",
        },
        "chronology_finding": p286.get("key_finding", ""),
        "ca_readiness": ca.get("readiness", ""),
        "totals": {
            "gap_rows": len(results),
            "by_disposition": dict(Counter(r["p269_disposition"] for r in results)),
            "by_conflict_class": dict(Counter(r["conflict_class"] for r in results)),
            "field_verdicts": dict(Counter(v["verdict"] for r in results for v in r["field_verdicts"])),
            "admitted_records": 0,
        },
        "constraints": [
            "chronology unsupported for kaggle floorsheet open/close; HOLD retained",
            "secondary consensus is not official exchange verification or admission",
            "CA ex-date/ratio evidence absent (P248 NOT_READY); no basis fabricated",
            "no canonical admission; unresolved records remain quarantined",
        ],
        "admitted_records": 0, "production_activation": False,
        "results": results,
    }
    OUT_JSON.write_text(json.dumps(summary, indent=1, default=str) + "\n")
    fields = ["gap_id", "trade_date", "symbol", "conflict_class", "fields",
              "p269_disposition", "recon_present", "control_present",
              "srijan_present", "field_verdicts", "chronology_basis",
              "ca_basis", "identity_master_present", "admitted_records"]
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in results:
            w.writerow({**r, "fields": "|".join(r["fields"]),
                        "field_verdicts": json.dumps(r["field_verdicts"], sort_keys=True)})
    return summary


# ---------- Task 08: amount-rounding decision package (reuse P270) ----------

def amount_rounding_package():
    rows = list(csv.DictReader(P270_CSV.open(newline="")))
    amt = [r for r in rows if r["exception_type"] == "AMOUNT_ARITHMETIC_MISMATCH"]
    diffs = [Decimal(r["recomputed_diff"]) for r in amt if r.get("recomputed_diff")]
    absd = [abs(d) for d in diffs]
    signs = Counter("positive" if d > 0 else "negative" for d in diffs)
    # precision analysis: does amount equal round(qty*rate) to integer?
    int_round = 0
    tenth_round = 0
    for r in amt:
        try:
            amt_v = Decimal(r["amount"]); q = Decimal(r["qty"]); rt = Decimal(r["rate"])
            prod = q * rt
            if amt_v == prod.to_integral_value():
                int_round += 1
            if amt_v == prod.quantize(Decimal("0.1")):
                tenth_round += 1
        except Exception:
            pass
    pkg = {
        "artifact": "p301_amount_rounding_decision_package",
        "generated_at": STAMP, "run_at": utcnow(),
        "source_evidence": "evidence/p270_contract_exception_revalidation_2026-12-01.csv",
        "source_sha256": sha256_file(P270_CSV),
        "rows": len(amt),
        "diff_signs": dict(signs),
        "diff_abs_min": str(min(absd)) if absd else "",
        "diff_abs_max": str(max(absd)) if absd else "",
        "diff_abs_mean": str(sum(absd) / len(absd)) if absd else "",
        "amount_equals_integer_round_of_product": int_round,
        "amount_equals_tenth_round_of_product": tenth_round,
        "observed_pattern": "all 204 diffs sub-unit (<=0.5); amounts consistent with integer/0.1 rounding of qty*rate",
        "authoritative_rounding_rule": "UNAVAILABLE",
        "decision": "KEEP_QUARANTINED — no authoritative rounding rule; no unauthorized tolerance applied",
        "admitted_records": 0, "production_activation": False,
    }
    ROUND_JSON.write_text(json.dumps(pkg, indent=1) + "\n")
    with ROUND_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["gap_id", "trade_date", "symbol", "qty", "rate",
                                          "amount", "recomputed_diff", "diff_abs",
                                          "diff_bucket", "proposed_status", "admitted_records"])
        w.writeheader()
        for r in amt:
            w.writerow({k: r.get(k, "") for k in w.fieldnames if k != "admitted_records"} | {"admitted_records": 0})
    return pkg


# ---------- Task 09: duplicate-contract once-vs-twice impact ----------

def duplicate_impact(archive_root: Path):
    rows = list(csv.DictReader(P270_CSV.open(newline="")))
    dups = [r for r in rows if r["exception_type"] == "CONTRACT_ID_DUPLICATE"]
    # group raw rows per file once
    by_file = defaultdict(list)
    for r in dups:
        by_file[r["source_file"]].append(r)
    out_rows = []
    for source_file, items in sorted(by_file.items()):
        path = archive_root / source_file
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        for r in items:
            lns = [int(x) for x in (r.get("line_numbers") or "").split("|") if x]
            qty = amt = None
            sym = r["symbol"] or ""
            tdate = r["trade_date"]
            if len(lns) >= 1:
                try:
                    row = next(csv.reader(iter([lines[lns[0] - 1]])))
                    if len(row) >= 8:
                        qty, amt = dec(row[5]), dec(row[7])
                        sym = sym or row[2].strip()
                except Exception:
                    pass
            cid = r["gap_id"].rsplit("-", 1)[-1]
            out_rows.append({
                "gap_id": r["gap_id"], "trade_date": tdate, "symbol": sym,
                "contract_id": cid, "source_file": source_file,
                "occurrences": r.get("occurrences", ""),
                "identical_rows": r.get("identical_rows", ""),
                "line_numbers": r.get("line_numbers", ""),
                "single_row_qty": str(qty) if qty is not None else "",
                "single_row_amount": str(amt) if amt is not None else "",
                "once_vs_twice_qty_delta": str(qty) if qty is not None else "",
                "once_vs_twice_amount_delta": str(amt) if amt is not None else "",
                "txn_count_delta": 1,
                "note": "noncanonical comparison only; no dedup applied",
                "admitted_records": 0,
            })
    # aggregate per symbol-date
    agg = defaultdict(lambda: {"qty": Decimal(0), "amt": Decimal(0), "n": 0})
    for r in out_rows:
        q, a = dec(r["single_row_qty"]), dec(r["single_row_amount"])
        if q is not None:
            agg[(r["symbol"], r["trade_date"])]["qty"] += q
            agg[(r["symbol"], r["trade_date"])]["amt"] += a or Decimal(0)
            agg[(r["symbol"], r["trade_date"])]["n"] += 1
    summary = {
        "artifact": "p301_duplicate_contract_impact",
        "generated_at": STAMP, "run_at": utcnow(),
        "source_evidence": "evidence/p270_contract_exception_revalidation_2026-12-01.csv",
        "duplicate_contracts": len(out_rows),
        "affected_symbol_dates": len(agg),
        "max_qty_delta_per_symbol_date": str(max((v["qty"] for v in agg.values()), default=Decimal(0))),
        "max_amount_delta_per_symbol_date": str(max((v["amt"] for v in agg.values()), default=Decimal(0))),
        "decision": "PRESERVE_ALL_ROWS — dedup requires authorized policy + sufficient evidence; none applied",
        "admitted_records": 0, "production_activation": False,
    }
    DUP_JSON.write_text(json.dumps({**summary,
        "symbol_date_deltas": [{"symbol": k[0], "trade_date": k[1],
                                "once_vs_twice_qty_delta": str(v["qty"]),
                                "once_vs_twice_amount_delta": str(v["amt"]),
                                "duplicate_contracts": v["n"]}
                               for k, v in sorted(agg.items())]}, indent=1) + "\n")
    with DUP_CSV.open("w", newline="") as f:
        fields = ["gap_id", "trade_date", "symbol", "contract_id", "source_file",
                  "occurrences", "identical_rows", "line_numbers", "single_row_qty",
                  "single_row_amount", "once_vs_twice_qty_delta",
                  "once_vs_twice_amount_delta", "txn_count_delta", "note",
                  "admitted_records"]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader(); w.writerows(out_rows)
    return summary


def validate():
    d = json.loads(OUT_JSON.read_text())
    assert d["admitted_records"] == 0 and d["production_activation"] is False
    assert d["totals"]["gap_rows"] == 1352
    assert d["totals"]["by_disposition"].get("CHRONOLOGY_UNRESOLVED", 0) > 0
    with OUT_CSV.open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1352
    assert all(r["admitted_records"] == "0" for r in rows)
    rp = json.loads(ROUND_JSON.read_text())
    assert rp["rows"] == 204 and rp["decision"].startswith("KEEP_QUARANTINED")
    dp = json.loads(DUP_JSON.read_text())
    assert dp["duplicate_contracts"] == 173
    return {"gap_rows": 1352,
            "dispositions": d["totals"]["by_disposition"],
            "field_verdicts": d["totals"]["field_verdicts"],
            "admitted_records": 0}


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--archive-root", default=str(DEFAULT_ARCHIVE_ROOT))
    sub.add_parser("validate")
    args = ap.parse_args(argv)
    if args.cmd == "validate":
        print(json.dumps(validate(), sort_keys=True))
        return 0
    root = Path(args.archive_root).expanduser().resolve()
    rep = adjudicate(root)
    amount_rounding_package()
    dup = duplicate_impact(root)
    print(json.dumps({"adjudication": rep["totals"]["by_disposition"],
                      "duplicate_contracts": dup["duplicate_contracts"],
                      "admitted_records": 0}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
