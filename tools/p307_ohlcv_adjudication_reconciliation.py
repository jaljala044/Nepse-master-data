#!/usr/bin/env python3
"""P307 — independent reconciliation of P272 (PR #26) and P301 (PR #25).

Joins the exact 1,352 P266 OHLCV_RECONCILIATION_CONFLICT gap IDs to both
prior adjudication ledgers, proves one-to-one coverage, compares every
field-level verdict, audits P301's 14 INDEPENDENT_SECONDARY_CONSENSUS
candidates against lineage/chronology/CA/field-support evidence, and emits
mutually exclusive research dispositions. Neither prior ledger is modified;
both originals are preserved byte-identical and hashed.

Research-only: admitted_records=0, production_activation=false.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"

P266_CSV = EV / "p266_gap_inventory_2015_2016_2026-12-01.csv"
P272_CSV = EV / "p272_ohlcv_conflict_adjudication_2026-12-01.csv"
P272_JSON = EV / "p272_ohlcv_conflict_adjudication_2026-12-01.json"
P301_CSV = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.csv"
P301_JSON = EV / "p301_ohlcv_conflict_adjudication_2026-12-01.json"
P286_AUDIT = EV / "p286_chronology_audit.json"
P248_CA = EV / "p248_ca_adjustment_readiness.json"
P213_DIR = EV / "p213_reconstructed_ohlcv_v2"
VERIFIED_DIR = ROOT / "verified" / "ohlcv" / "daily"
SRIJAN_DIR = "data/staging/srijan_nepse_data/daily"
DEFAULT_ARCHIVE_ROOT = Path(
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data")

OUT_CSV = EV / f"p307_ohlcv_adjudication_reconciliation_{STAMP}.csv"
OUT_JSON = EV / f"p307_ohlcv_adjudication_reconciliation_{STAMP}.json"
AUDIT_CSV = EV / f"p307_consensus_candidate_audit_{STAMP}.csv"
AUDIT_JSON = EV / f"p307_consensus_candidate_audit_{STAMP}.json"
DOC = ROOT / "docs" / f"P307_OHLCV_ADJUDICATION_RECONCILIATION_{STAMP}.md"

# Pinned upstream commits (branch heads at reconciliation time).
PINNED = {
    "p266_gap_inventory_commit": "dd0dadf56e6625c30e38b428ce724234d5de6e14",
    "p272_adjudication_commit": "af4a7fdd5a19e5f71259f156eee74a0df8c1d735",
    "p301_adjudication_commit": "48061409078b19ec642aa162250af9f4c168f463",
}

ORDER_DEPENDENT = {"open", "close", "first_rate", "last_rate"}
SEMANTIC_CLOSE = {"close_semantics_difference"}
VOLUME_FIELDS = {"volume", "turnover", "txn_count", "amount", "quantity"}

# Value-source lineages. recon = floorsheet-tape derived; control = chukul
# (NEPSE history API); srijan = ShareSansar lineage (P159: zeuton==srijan
# byte-identical, distinct values vs chukul on ~11.7% of common keys).
LINEAGE = {"recon": "floorsheet_tape", "control": "chukul_nepse_api",
           "srijan": "sharesansar"}

RECON_DISPOSITIONS = [
    "CLOSE_SEMANTICS_UNRESOLVED",
    "CHRONOLOGY_UNRESOLVED",
    "SECONDARY_CONSENSUS_REVIEW",
    "CONSENSUS_AUDIT_FAILED",
    "EXTERNAL_EVIDENCE_UNAVAILABLE",
    "VOLUME_OR_TURNOVER_CONFLICT",
    "SOURCE_VALUE_DIFFERENCE",
]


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


def load_gaps():
    gaps = []
    for r in csv.DictReader(P266_CSV.open(newline="")):
        if r["category"] != "OHLCV_RECONCILIATION_CONFLICT":
            continue
        import re
        m = re.match(r"class=(\S+) fields=(\S+)", r["actual_value"])
        gaps.append({**r,
                     "conflict_class": m.group(1) if m else "",
                     "fields_list": m.group(2).split("|") if m else []})
    return gaps


def load_ledger(path):
    return {r["gap_id"]: r for r in csv.DictReader(path.open(newline=""))}


def verdict_map(raw):
    """Parse a field_verdicts JSON cell -> {field: verdict_dict}."""
    try:
        items = json.loads(raw) if raw else []
    except json.JSONDecodeError:
        return {}
    return {v.get("field"): v for v in items if isinstance(v, dict)}


def parse_p301_detail(detail: str):
    """'recon=4214|control=4194|srijan=4194' -> {src: Decimal|None}."""
    out = {}
    for part in (detail or "").split("|"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = dec(v)
    return out


# ---- source reload for the 14-candidate audit ----

def recon_field(row, field):
    return {"open": row.get("first_rate"), "close": row.get("last_rate"),
            "high": row.get("high"), "low": row.get("low"),
            "volume": row.get("volume"),
            "turnover": row.get("turnover")}.get(field)


def load_recon_rows(dates):
    out = {}
    for d in dates:
        p = P213_DIR / f"{d}.csv"
        if p.is_file():
            out[d] = {r["symbol"]: r for r in csv.DictReader(p.open(newline=""))}
    return out


def load_control_rows(keys):
    out = {}
    for y in ("2015", "2016"):
        p = VERIFIED_DIR / f"ohlcv_verified_{y}.csv"
        if not p.is_file():
            continue
        for r in csv.DictReader(p.open(newline="")):
            if (r["symbol"], r["trade_date"]) in keys:
                out[(r["symbol"], r["trade_date"])] = r
    return out


def load_srijan_rows(archive_root, dates):
    base = archive_root / SRIJAN_DIR
    out = {}
    for d in dates:
        p = base / d[:4] / f"{d}.csv"
        if p.is_file():
            out[d] = {r["symbol"]: r for r in csv.DictReader(p.open(newline=""))}
    return out


def audit_consensus_candidate(gap_row, p301_row, p272_row,
                              recon_row, ctrl_row, sr_row):
    """Adversarial audit of one P301 INDEPENDENT_SECONDARY_CONSENSUS gap.

    Returns (passed: bool, checks: dict, notes: list).
    """
    checks = {}
    notes = []
    fields = [norm_field(f) for f in gap_row["fields_list"]]

    # 1. order independence — open/close can never be consensus-adjudicated
    checks["order_independent_fields"] = not any(
        f in ORDER_DEPENDENT for f in fields)

    # 2. field-level support recomputed from source rows
    fv301 = verdict_map(p301_row["field_verdicts"])
    fv272 = verdict_map(p272_row["field_verdicts"])
    field_rows = []
    all_supported = True
    lineage_pairs_ok = True
    for f in fields:
        rv = dec(recon_field(recon_row, f)) if recon_row else None
        cv = dec(ctrl_row.get(f)) if ctrl_row else None
        sv = dec(sr_row.get(f)) if sr_row else None
        vals = {"recon": rv, "control": cv, "srijan": sv}
        present = {k: v for k, v in vals.items() if v is not None}
        # two-source agreement required, pair must span distinct lineages
        agree_pairs = []
        srcs = list(vals)
        for i in range(len(srcs)):
            for j in range(i + 1, len(srcs)):
                a, b = srcs[i], srcs[j]
                if vals[a] is not None and vals[a] == vals[b]:
                    agree_pairs.append((a, b))
        distinct_lineage = any(
            LINEAGE[a] != LINEAGE[b] for a, b in agree_pairs)
        supported = bool(len(present) >= 2 and agree_pairs
                         and distinct_lineage)
        # recorded verdict must agree with recomputation
        rec = fv301.get(f, {})
        verdict_ok = rec.get("verdict", "").startswith(
            "SECONDARY_CONSENSUS")
        # cross-check P272 recorded the same raw values
        rv272 = fv272.get(f, {})
        p272_vals_ok = (
            dec(rv272.get("recon_value")) == rv
            and dec(rv272.get("control_value")) == cv
            and dec(rv272.get("srijan_value")) == sv)
        row_ok = bool(supported and verdict_ok and p272_vals_ok)
        all_supported &= row_ok
        lineage_pairs_ok &= distinct_lineage
        field_rows.append({
            "field": f, "recon": str(rv), "control": str(cv),
            "srijan": str(sv), "agree_pairs": "|".join(
                f"{a}+{b}" for a, b in agree_pairs),
            "lineages": "|".join(sorted({LINEAGE[s] for s in present})),
            "distinct_lineage_pair": distinct_lineage,
            "p301_verdict": rec.get("verdict", ""),
            "p272_verdict": rv272.get("verdict", ""),
            "p272_values_match": p272_vals_ok,
            "supported": row_ok})
    checks["all_fields_supported"] = all_supported
    checks["distinct_lineage_pair"] = lineage_pairs_ok

    # 3. chronology basis must be recorded and consistent
    checks["chronology_basis_recorded"] = bool(
        p301_row.get("chronology_basis"))
    checks["ca_basis_recorded"] = bool(p301_row.get("ca_basis"))
    checks["ca_not_ready_hold"] = "NOT_READY" in json.dumps(
        json.loads(P248_CA.read_text())
        if P248_CA.is_file() else {}) or p301_row.get(
        "ca_basis") == "UNRESOLVED_NO_EXDATE_EVIDENCE"
    checks["identity_master_present"] = (
        p301_row.get("identity_master_present") == "True")

    # 4. no open/close may appear in field_verdicts either
    checks["no_order_dependent_verdicts"] = all(
        norm_field(v.get("field", "")) not in ORDER_DEPENDENT
        for v in fv301.values())

    passed = all(checks.values())
    if not checks["order_independent_fields"]:
        notes.append("order-dependent field present")
    if not checks["all_fields_supported"]:
        notes.append("field-level consensus not reproduced")
    if not checks["distinct_lineage_pair"]:
        notes.append("agreeing sources share lineage")
    return passed, checks, notes, field_rows


def reconciled_disposition(gap, p272_row, p301_row, audit):
    """Mutually exclusive research disposition."""
    cls = gap["conflict_class"]
    fields = {norm_field(f) for f in gap["fields_list"]}
    if cls in SEMANTIC_CLOSE:
        return "CLOSE_SEMANTICS_UNRESOLVED"
    if fields & ORDER_DEPENDENT:
        return "CHRONOLOGY_UNRESOLVED"
    if p301_row["p269_disposition"] == "INDEPENDENT_SECONDARY_CONSENSUS":
        if audit and audit.get("passed"):
            return "SECONDARY_CONSENSUS_REVIEW"
        return "CONSENSUS_AUDIT_FAILED"
    if p301_row["p269_disposition"] == "EXTERNAL_EVIDENCE_UNAVAILABLE":
        return "EXTERNAL_EVIDENCE_UNAVAILABLE"
    if fields and fields <= VOLUME_FIELDS:
        return "VOLUME_OR_TURNOVER_CONFLICT"
    return "SOURCE_VALUE_DIFFERENCE"


def run(archive_root: Path):
    gaps = load_gaps()
    p272 = load_ledger(P272_CSV)
    p301 = load_ledger(P301_CSV)

    gap_ids = [g["gap_id"] for g in gaps]
    coverage = {
        "gap_rows": len(gaps),
        "unique_gap_ids": len(set(gap_ids)),
        "p272_rows": len(p272), "p301_rows": len(p301),
        "p272_missing": sorted(set(gap_ids) - set(p272)),
        "p272_extra": sorted(set(p272) - set(gap_ids)),
        "p301_missing": sorted(set(gap_ids) - set(p301)),
        "p301_extra": sorted(set(p301) - set(gap_ids)),
        "duplicate_gap_ids": len(gap_ids) - len(set(gap_ids)),
    }
    bijective = (coverage["unique_gap_ids"] == 1352
                 and not any(coverage[k] for k in (
                     "p272_missing", "p272_extra", "p301_missing",
                     "p301_extra", "duplicate_gap_ids")))

    # ---- consensus audit (only P301's 14 candidates) ----
    candidates = [g for g in gaps
                  if p301[g["gap_id"]]["p269_disposition"]
                  == "INDEPENDENT_SECONDARY_CONSENSUS"]
    dates = sorted({g["trade_date"] for g in candidates})
    recon = load_recon_rows(dates)
    ctrl = load_control_rows({(g["symbol"], g["trade_date"])
                              for g in candidates})
    srj = load_srijan_rows(archive_root, dates)
    audit_rows = []
    audit_by_gap = {}
    for g in candidates:
        gid = g["gap_id"]
        d, sym = g["trade_date"], g["symbol"]
        passed, checks, notes, frows = audit_consensus_candidate(
            g, p301[gid], p272[gid],
            recon.get(d, {}).get(sym),
            ctrl.get((sym, d)), srj.get(d, {}).get(sym))
        audit_by_gap[gid] = {"passed": passed, "checks": checks}
        audit_rows.append({
            "gap_id": gid, "trade_date": d, "symbol": sym,
            "conflict_class": g["conflict_class"],
            "fields": "|".join(g["fields_list"]),
            "audit_passed": passed,
            "failed_checks": "|".join(k for k, v in checks.items()
                                      if not v),
            "notes": "|".join(notes),
            "chronology_basis": p301[gid]["chronology_basis"],
            "ca_basis": p301[gid]["ca_basis"],
            "identity_master_present":
                p301[gid]["identity_master_present"],
            "field_detail": json.dumps(frows),
            "p272_disposition": p272[gid]["disposition"],
            "p301_disposition": p301[gid]["p269_disposition"],
            "admitted_records": 0})

    # ---- main reconciled ledger ----
    rows = []
    xt = Counter()
    recon_counts = Counter()
    for g in gaps:
        gid = g["gap_id"]
        r2, r3 = p272[gid], p301[gid]
        audit = audit_by_gap.get(gid)
        disp = reconciled_disposition(g, r2, r3, audit)
        recon_counts[disp] += 1
        xt[(r2["disposition"], r3["p269_disposition"], disp)] += 1
        fv2 = verdict_map(r2["field_verdicts"])
        fv3 = verdict_map(r3["field_verdicts"])
        field_cmp = []
        for f in sorted(set(fv2) | set(fv3)):
            a, b = fv2.get(f, {}), fv3.get(f, {})
            field_cmp.append({
                "field": f,
                "p272_verdict": a.get("verdict", ""),
                "p272_values": {k: a.get(k) for k in (
                    "recon_value", "control_value", "srijan_value")},
                "p301_verdict": b.get("verdict", ""),
                "p301_detail": b.get("detail", ""),
                "verdicts_compatible": (
                    bool(a) and bool(b) and (
                        ("DIFFERS" in a.get("verdict", "")
                         and "CHRONOLOGY" in b.get("verdict", ""))
                        or a.get("verdict") == b.get("verdict")))})
        rows.append({
            "gap_id": gid, "trade_date": g["trade_date"],
            "symbol": g["symbol"],
            "conflict_class": g["conflict_class"],
            "fields": "|".join(g["fields_list"]),
            "p272_disposition": r2["disposition"],
            "p301_disposition": r3["p269_disposition"],
            "reconciled_disposition": disp,
            "audit_result": ("PASS" if audit and audit["passed"]
                             else ("FAIL" if audit else "")),
            "chronology_basis": r3["chronology_basis"],
            "ca_basis": r3["ca_basis"],
            "identity_master_present": r3["identity_master_present"],
            "field_verdict_comparison": json.dumps(field_cmp),
            "p272_reason": r2["reason"],
            "p272_evidence": "|".join(x for x in (
                r2["p240_evidence"], r2["p226_evidence"],
                r2["recon_evidence"], r2["control_evidence"]) if x),
            "p301_evidence": "evidence/p286_chronology_audit.json",
            "admitted_records": 0})

    # ---- prioritized unresolved clusters (chronology-held) ----
    chrono = [r for r in rows
              if r["reconciled_disposition"] == "CHRONOLOGY_UNRESOLVED"]
    by_symbol = defaultdict(list)
    by_month = Counter()
    for r in chrono:
        by_symbol[r["symbol"]].append(r["trade_date"])
        by_month[r["trade_date"][:7]] += 1
    clusters = sorted(
        ({"symbol": s, "gap_count": len(ds),
          "first_date": min(ds), "last_date": max(ds)}
         for s, ds in by_symbol.items()),
        key=lambda c: (-c["gap_count"], c["symbol"]))

    inputs = {
        "p266_csv_sha256": sha256_file(P266_CSV),
        "p272_csv_sha256": sha256_file(P272_CSV),
        "p272_json_sha256": sha256_file(P272_JSON),
        "p301_csv_sha256": sha256_file(P301_CSV),
        "p301_json_sha256": sha256_file(P301_JSON),
        "p286_audit_sha256": sha256_file(P286_AUDIT),
        "p248_ca_sha256": sha256_file(P248_CA),
    }
    summary = {
        "artifact": "p307_ohlcv_adjudication_reconciliation",
        "generated_at": utcnow(),
        "command": " ".join(sys.argv),
        "python_version": sys.version.split()[0],
        "platform": __import__("platform").platform(),
        "archive_root": str(archive_root),
        "pinned_commits": PINNED,
        "inputs_sha256": inputs,
        "coverage": coverage,
        "bijective_coverage": bijective,
        "totals": {
            "gap_rows": len(rows),
            "by_reconciled_disposition": dict(recon_counts),
            "by_p272_disposition": dict(Counter(
                r["p272_disposition"] for r in rows)),
            "by_p301_disposition": dict(Counter(
                r["p301_disposition"] for r in rows)),
            "consensus_audit": dict(Counter(
                "PASS" if a["passed"] else "FAIL"
                for a in audit_by_gap.values())),
            "admitted_records": 0,
        },
        "cross_tab_p272_p301_reconciled": [
            {"p272": k[0], "p301": k[1], "reconciled": k[2],
             "count": v} for k, v in sorted(xt.items())],
        "chronology_clusters_by_symbol": clusters[:50],
        "chronology_clusters_by_month": dict(sorted(by_month.items())),
        "constraints": [
            "recon open/close chronology unsound (P286); HOLD retained",
            "secondary consensus is review evidence, not admission",
            "CA readiness NOT_READY; no factors fabricated",
            "no interpolation, no winner selection, no promotion",
        ],
        "admitted_records": 0,
        "production_activation": False,
    }

    fields = ["gap_id", "trade_date", "symbol", "conflict_class",
              "fields", "p272_disposition", "p301_disposition",
              "reconciled_disposition", "audit_result",
              "chronology_basis", "ca_basis", "identity_master_present",
              "field_verdict_comparison", "p272_reason",
              "p272_evidence", "p301_evidence", "admitted_records"]
    with OUT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    OUT_JSON.write_text(json.dumps(
        {"summary": summary, "rows": rows}, indent=1))

    afields = ["gap_id", "trade_date", "symbol", "conflict_class",
               "fields", "audit_passed", "failed_checks", "notes",
               "chronology_basis", "ca_basis", "identity_master_present",
               "field_detail", "p272_disposition",
               "p301_disposition", "admitted_records"]
    with AUDIT_CSV.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=afields)
        w.writeheader()
        w.writerows(audit_rows)
    AUDIT_JSON.write_text(json.dumps(
        {"summary": {"artifact": "p307_consensus_candidate_audit",
                     "generated_at": summary["generated_at"],
                     "candidates": len(audit_rows),
                     "passed": sum(1 for a in audit_rows
                                   if a["audit_passed"]),
                     "inputs_sha256": inputs,
                     "admitted_records": 0,
                     "production_activation": False},
         "rows": audit_rows}, indent=1))
    return summary


def validate():
    """Deterministic validation of emitted artifacts."""
    problems = []
    gaps = {g["gap_id"] for g in load_gaps()}
    rows = list(csv.DictReader(OUT_CSV.open(newline="")))
    ids = [r["gap_id"] for r in rows]
    if len(rows) != 1352:
        problems.append(f"row count {len(rows)} != 1352")
    if len(set(ids)) != len(ids):
        problems.append("duplicate gap_ids in reconciled ledger")
    if set(ids) != gaps:
        problems.append("gap_id set mismatch vs P266 inventory")
    for r in rows:
        if r["reconciled_disposition"] not in RECON_DISPOSITIONS:
            problems.append(f"bad disposition {r['gap_id']}")
        if r["admitted_records"] != "0":
            problems.append(f"admitted_records!=0 {r['gap_id']}")
        if not r["p272_disposition"] or not r["p301_disposition"]:
            problems.append(f"missing prior disposition {r['gap_id']}")
    audits = list(csv.DictReader(AUDIT_CSV.open(newline="")))
    cons = [r for r in csv.DictReader(P301_CSV.open(newline=""))
            if r["p269_disposition"] == "INDEPENDENT_SECONDARY_CONSENSUS"]
    if {a["gap_id"] for a in audits} != {c["gap_id"] for c in cons}:
        problems.append("audit candidate set != P301 consensus set")
    if len(audits) != 14:
        problems.append(f"audit rows {len(audits)} != 14")
    js = json.loads(OUT_JSON.read_text())
    if js["summary"]["admitted_records"] != 0:
        problems.append("summary admitted_records != 0")
    if js["summary"]["production_activation"]:
        problems.append("production_activation true")
    if not js["summary"]["bijective_coverage"]:
        problems.append("coverage not bijective")
    if problems:
        for p in problems:
            print("FAIL:", p)
        return 1
    print(f"OK: {len(rows)} rows, {len(audits)} audits, "
          f"bijective coverage, admitted_records=0")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    pr = sub.add_parser("run")
    pr.add_argument("--archive-root", type=Path,
                    default=DEFAULT_ARCHIVE_ROOT)
    sub.add_parser("validate")
    args = ap.parse_args()
    if args.cmd == "run":
        s = run(args.archive_root)
        print(json.dumps(s["totals"], indent=1))
        print(f"wrote {OUT_CSV.name}, {OUT_JSON.name}, "
              f"{AUDIT_CSV.name}, {AUDIT_JSON.name}")
    else:
        sys.exit(validate())


if __name__ == "__main__":
    main()
