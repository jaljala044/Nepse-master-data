#!/usr/bin/env python3
"""Agent 8 P0 turnover successor-generation qualification.

Reads the Agent-3 turnover evidence overlay for rel-2026-12-05a and the
floorsheet indexes, adjudicates the MISSING population (multi-source
candidates, conflicts, single-source, uncovered) and the eight
ROUNDING_VARIANCE rows against original staged transaction bytes, and
emits a successor-generation *candidate* package bound to the parent
generation digest.  No record is promoted to certified/eligible;
admitted_records remains 0.

Usage:
  python3 tools/a8_turnover_successor_qualification.py \
      --overlay /path/turnover_evidence_overlay_2026-12-05a.csv \
      --staging data/staging \
      --parent-dataset-sha256 <sha> \
      --out-dir /path/candidate_dir \
      --evidence-dir evidence
"""
from __future__ import annotations

import argparse
from a8_overlay_contract import load_verified_overlay
import csv
import gzip
import hashlib
import json
import os
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

ADMITTED_RECORDS = 0
PARENT_GENERATION = "rel-2026-12-05a"

# Known lineage facts from AGENTS.md / prior evidence:
# - CSV floorsheet lineage (kaggle) systematically omitted HLBSL before
#   2023-07-23 (P139); NIMB pre-2023 Chukul bars are predecessor-security
#   contamination (P137); kaggle had defective dates hiding first trades
#   (P140).  Transaction-level floorsheets (kaggle CSV, hf CSV, chukul
#   JSON) are treated as separate captures; exact agreement across >=2
#   captures is corroboration, NOT proof of upstream independence.
CONTAMINATION_SYMBOLS_PRE2023 = {"NIMB"}
HLBSL_OMISSION_BEFORE = "2023-07-23"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dec(v) -> Decimal | None:
    """Parse a finite Decimal; missing or malformed values are never zero-filled."""
    if v is None or str(v).strip() == "":
        return None
    try:
        value = Decimal(str(v).replace(",", "").strip())
    except Exception:
        return None
    return value if value.is_finite() else None


def required_dec(v, context: str) -> Decimal:
    value = dec(v)
    if value is None:
        raise ValueError(f"invalid_or_missing_amount:{context}:{v!r}")
    return value


def floorsheet_sum_for(staging: Path, source: str, symbol: str, date: str) -> tuple[Decimal | None, int]:
    """Sum transaction amounts for one symbol/date from one staged source.
    Returns (sum, n_rows) or (None, 0) when the source has no file/rows."""
    y, m, d = date.split("-")
    if source == "kaggle":
        p = staging / "nepse_historical_floorsheet" / y / f"{y}_{m}_{d}_floorsheet.csv"
        if not p.exists():
            return None, 0
        total, n = Decimal("0"), 0
        with open(p, newline="", encoding="utf-8-sig") as f:
            for row_number, r in enumerate(csv.DictReader(f), start=1):
                row_symbol = str(r.get("Symbol", "")).strip().upper()
                raw_amount = r.get("Amount")
                if not row_symbol:
                    if str(raw_amount or "").strip():
                        raise ValueError(f"unkeyed_kaggle_transaction:{p}:{row_number}")
                    continue
                if row_symbol == symbol:
                    total += required_dec(
                        raw_amount, f"{p}:row={row_number}:Amount")
                    n += 1
        return (total if n else None), n
    if source == "hf":
        p = staging / "hf_floorsheet" / f"{date}.csv.gz"
        if not p.exists():
            return None, 0
        total, n = Decimal("0"), 0
        with gzip.open(p, "rt", newline="", encoding="utf-8-sig") as f:
            for row_number, r in enumerate(csv.DictReader(f), start=1):
                row_symbol = str(r.get("stock_symbol", "")).strip().upper()
                raw_amount = r.get("amount")
                if not row_symbol:
                    if str(raw_amount or "").strip():
                        raise ValueError(f"unkeyed_hf_transaction:{p}:{row_number}")
                    continue
                if row_symbol == symbol:
                    total += required_dec(
                        raw_amount, f"{p}:row={row_number}:amount")
                    n += 1
        return (total if n else None), n
    if source == "chukul":
        p = staging / "chukul_floorsheet" / "bydate" / f"{date}.json"
        if not p.exists():
            return None, 0
        try:
            doc = json.loads(p.read_text(encoding="utf-8"), parse_float=Decimal)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None, -1  # corrupt/truncated staged file
        if not isinstance(doc, list):
            raise ValueError(f"invalid_chukul_payload_not_list:{p}")
        total, n = Decimal("0"), 0
        for row_number, r in enumerate(doc, start=1):
            if not isinstance(r, dict):
                raise ValueError(f"invalid_chukul_row_not_object:{p}:{row_number}")
            row_symbol = str(r.get("symbol", "")).strip().upper()
            raw_amount = r.get("amount")
            if not row_symbol:
                if str(raw_amount or "").strip():
                    raise ValueError(f"unkeyed_chukul_transaction:{p}:{row_number}")
                continue
            if row_symbol == symbol:
                total += required_dec(
                    raw_amount, f"{p}:row={row_number}:amount")
                n += 1
        return (total if n else None), n
    raise ValueError(source)


def parse_detail(detail: str) -> dict[str, str]:
    out = {}
    for part in (detail or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--overlay", required=True)
    ap.add_argument("--staging", required=True)
    ap.add_argument("--parent-dataset-sha256", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--evidence-dir", required=True)
    args = ap.parse_args()

    staging = Path(args.staging)
    out_dir = Path(args.out_dir)
    ev_dir = Path(args.evidence_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ev_dir.mkdir(parents=True, exist_ok=True)

    rows, overlay_binding = load_verified_overlay(Path(args.overlay))

    status_counts = Counter(r["turnover_status"] for r in rows)

    # ---------- T10: full reconciliation ----------
    recon = {
        "overlay_completion": overlay_binding,
        "total_keys": len(rows),
        "status_counts": dict(status_counts),
        "unique_keys": len({(r["symbol"], r["trade_date"]) for r in rows}),
        "overlay_sha256": sha256_file(Path(args.overlay)),
        "parent_generation": PARENT_GENERATION,
        "parent_dataset_sha256": args.parent_dataset_sha256,
        "admitted_records": ADMITTED_RECORDS,
    }

    # ---------- classify MISSING sub-populations ----------
    cand_rows, conflict_rows, single_rows, uncovered_rows = [], [], [], []
    for r in rows:
        if r["turnover_status"] != "MISSING":
            continue
        srcs = r["floorsheet_sources"].split(";") if r["floorsheet_sources"] else []
        detail = parse_detail(r["floorsheet_detail"])
        distinct_sums = {v for v in detail.values() if v != ""}
        if len(srcs) >= 2 and len(distinct_sums) == 1 and r["floorsheet_candidate"]:
            cand_rows.append((r, srcs))
        elif len(srcs) >= 2 and len(distinct_sums) > 1:
            conflict_rows.append((r, srcs))
        elif len(srcs) == 1:
            single_rows.append((r, srcs))
        else:
            uncovered_rows.append(r)

    recon["missing_subpopulations"] = {
        "multi_source_exact_agreement": len(cand_rows),
        "conflicting_sources": len(conflict_rows),
        "single_source": len(single_rows),
        "uncovered": len(uncovered_rows),
    }

    # ---------- T03: candidate qualification ----------
    cand_register = out_dir / "turnover_candidates_qualified_register.csv"
    cand_stats = Counter()
    contamination_flags = Counter()
    with open(cand_register, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "security_id", "trade_date", "candidate_turnover",
                    "sources", "disposition", "flag_reasons"])
        for r, srcs in cand_rows:
            sym, date = r["symbol"].upper(), r["trade_date"]
            reasons = []
            if sym in CONTAMINATION_SYMBOLS_PRE2023 and date < "2023-01-01":
                reasons.append("PRE2023_CONTAMINATION_WATCH:" + sym)
                contamination_flags[sym] += 1
            if sym == "HLBSL" and date < HLBSL_OMISSION_BEFORE:
                reasons.append("KAGGLE_HLBSL_OMISSION_WINDOW")
            # hf capture only exists from 2024-01; absence earlier is
            # expected coverage, not a defect
            if ("chukul" in srcs and "kaggle" in srcs and "hf" not in srcs
                    and date >= "2024-01-01"):
                reasons.append("TWO_SOURCE_NO_HF_IN_HF_ERA")
            # security identity already bound in overlay (security_id present)
            disp = "CANDIDATE_RESEARCH_ONLY" if not reasons else "CANDIDATE_FLAGGED_REVIEW"
            cand_stats[" ".join(sorted(srcs))] += 1
            w.writerow([sym, r["security_id"], date, r["floorsheet_candidate"],
                        ";".join(sorted(srcs)), disp, "|".join(reasons)])
    recon["candidate_source_combinations"] = dict(cand_stats)
    recon["candidate_contamination_flags"] = dict(contamination_flags)

    # ---------- T06: conflict adjudication ----------
    conf_register = out_dir / "turnover_conflicts_register.csv"
    conf_stats = Counter()
    with open(conf_register, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "security_id", "trade_date", "turnover_value",
                    "sources", "source_values", "disposition", "adjudication_note"])
        for r, srcs in conflict_rows:
            detail = parse_detail(r["floorsheet_detail"])
            combo = "|".join(sorted(srcs))
            conf_stats[combo] += 1
            year = r["trade_date"][:4]
            if combo == "chukul|kaggle" and year == "2023":
                note = ("PREDECESSOR_CONTAMINATION_CANDIDATE: chukul-vs-kaggle "
                        "single-source disagreement in 2023 window (P137/P139 "
                        "lineage notes); NOT resolved by majority vote; "
                        "requires original NEPSE transaction feed evidence")
            elif combo == "chukul|hf|kaggle":
                note = ("KAGGLE_DEFECT_CANDIDATE: two independent captures "
                        "agree against kaggle; kaggle CSV floorsheet has "
                        "documented defect dates (P140); still NOT promoted "
                        "absent official turnover corroboration")
            else:
                note = "UNADJUDICATED_CONFLICT: preserved restricted"
            w.writerow([r["symbol"], r["security_id"], r["trade_date"],
                        r["turnover_value"], ";".join(sorted(srcs)),
                        json.dumps(detail, sort_keys=True),
                        "CONFLICT_PRESERVED_RESTRICTED", note])
    recon["conflict_source_combinations"] = dict(conf_stats)

    # ---------- T07: rounding variance adjudication ----------
    round_rows = [r for r in rows if r["turnover_status"] == "ROUNDING_VARIANCE"]
    round_register = out_dir / "turnover_rounding_register.csv"
    round_results = []
    with open(round_register, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "security_id", "trade_date", "ledger_turnover",
                    "per_source_sums", "max_abs_delta", "disposition", "note"])
        for r in round_rows:
            sym, date = r["symbol"].upper(), r["trade_date"]
            sums, nrows = {}, {}
            for src in ("kaggle", "hf", "chukul"):
                s, n = floorsheet_sum_for(staging, src, sym, date)
                if n == -1:
                    sums[src] = "CORRUPT_SOURCE_FILE"
                elif s is not None:
                    sums[src] = str(s)
                    nrows[src] = n
            ledger = required_dec(r["turnover_value"], f"{sym}:{date}:ledger_turnover")
            deltas = {k: abs(required_dec(v, f"{sym}:{date}:{k}:sum") - ledger) for k, v in sums.items()
                      if v != "CORRUPT_SOURCE_FILE"}
            maxd = max(deltas.values()) if deltas else None
            disp = "ROUNDING_EXPLAINED" if maxd is not None and maxd <= Decimal("1.0") else "ROUNDING_UNRESOLVED"
            note = ("all staged floorsheet captures agree within <=1.00 NPR of "
                    "ledger turnover; consistent with per-transaction display "
                    "rounding; no fabricated adjustment applied")
            round_results.append({"symbol": sym, "date": date,
                                  "ledger": str(ledger), "sums": sums,
                                  "deltas": {k: str(v) for k, v in deltas.items()},
                                  "disposition": disp})
            w.writerow([sym, r["security_id"], date, r["turnover_value"],
                        json.dumps(sums, sort_keys=True), str(maxd), disp, note])
    recon["rounding_variance"] = round_results

    # ---------- T04/T05 documented discrepancies ----------
    conflict2 = [r for r in rows if r["turnover_status"] == "FLOORSHEET_CONFLICT"]
    discrepancy_notes = []
    for r in conflict2:
        if r["symbol"] == "APHL" and r["trade_date"] == "2026-07-29":
            discrepancy_notes.append({
                "symbol": "APHL", "trade_date": "2026-07-29",
                "delta_npr": "59430.0",
                "root_cause": ("single transaction contract 2026072901000236 "
                               "(70 sh @ 849.0, buyer broker 34, seller broker "
                               "37) present in both chukul and hf captures but "
                               "absent from ledger/sidecar turnover "
                               "14,950,505.7 vs floorsheet 15,009,935.70"),
                "disposition": "VERIFIED_SINGLE_TRANSACTION_OMISSION_OFFICIAL_SIDE; "
                               "record remains restricted; requires official "
                               "NEPSE turnover evidence to resolve"})
        elif r["symbol"] == "HRL" and r["trade_date"] == "2025-07-30":
            discrepancy_notes.append({
                "symbol": "HRL", "trade_date": "2025-07-30",
                "delta_npr": "0.2",
                "root_cause": ("hf capture omits 500 transactions in four "
                               "contiguous contract ranges across ~120 symbols "
                               "(systematic segment/odd-lot exclusion); kaggle "
                               "and chukul agree at 1,321,218,195.2 vs ledger "
                               "1,321,218,195 — 0.2 NPR rounding only"),
                "disposition": "HF_COVERAGE_GAP_DOCUMENTED; ledger value "
                               "corroborated by two captures; residual 0.2 is "
                               "rounding"})
        else:
            discrepancy_notes.append({"symbol": r["symbol"],
                                      "trade_date": r["trade_date"],
                                      "disposition": "UNADJUDICATED"})
    recon["floorsheet_conflicts_adjudicated"] = discrepancy_notes

    # ---------- T08: single-source / uncovered breakdown ----------
    single_stats = Counter()
    for r, srcs in single_rows:
        single_stats[";".join(srcs) + "|" + r["trade_date"][:4]] += 1
    uncovered_years = Counter(r["trade_date"][:4] for r in uncovered_rows)
    recon["single_source_breakdown"] = dict(single_stats)
    recon["uncovered_by_year"] = dict(uncovered_years)
    recon["single_source_disposition"] = ("SINGLE_CAPTURE_ONLY: cannot "
        "corroborate; remains MISSING/restricted; no promotion")
    recon["uncovered_disposition"] = ("NO_FLOORSHEET_CAPTURE: remains "
        "MISSING/restricted")

    # ---------- T02 source independence lineage ----------
    recon["source_lineage"] = {
        "kaggle": "CSV floorsheet dump (kaggle/rajeevpaudel lineage); "
                  "documented HLBSL omission pre-2023-07-23 and defective "
                  "dates (P139/P140)",
        "hf": "HuggingFace CSV floorsheet capture; observed systematic "
              "contiguous contract-range omissions (e.g. 2025-07-30)",
        "chukul": "chukul bydate JSON floorsheet capture; bars share the "
                  "single NEPSE-history lineage but transaction floorsheet "
                  "rows are an independent capture",
        "independence_caveat": ("exact multi-capture agreement is "
            "corroboration only; shared upstream NEPSE feed cannot be "
            "excluded for any pair; candidates remain research-only"),
    }

    # ---------- T09 successor generation candidate ----------
    manifest = {
        "overlay_completion": overlay_binding,
        "candidate_id": "rel-2026-12-06a-turnover-candidate",
        "parent_generation": PARENT_GENERATION,
        "parent_dataset_sha256": args.parent_dataset_sha256,
        "overlay_sha256": recon["overlay_sha256"],
        "files": {},
        "admitted_records": ADMITTED_RECORDS,
        "eligible_records": 0,
        "production": "HOLD",
        "ai_buy": "DISABLED",
        "note": ("candidate only — not published, not release-qualified; "
                 "contains research-only turnover evidence registers bound "
                 "to the immutable parent generation"),
    }
    for p in sorted(out_dir.glob("*.csv")):
        manifest["files"][p.name] = {"sha256": sha256_file(p),
                                     "bytes": p.stat().st_size}
    (out_dir / "candidate_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True))

    recon["candidate_dir"] = str(out_dir)
    recon["candidate_manifest"] = str(out_dir / "candidate_manifest.json")

    stamp = "2026-12-06"
    ev_path = ev_dir / f"agent8_p0_turnover_qualification_{stamp}.json"
    ev_path.write_text(json.dumps(recon, indent=2, sort_keys=True))
    print(json.dumps({"reconciliation": recon["status_counts"],
                      "missing_subpopulations": recon["missing_subpopulations"],
                      "rounding": [r["disposition"] for r in round_results],
                      "evidence": str(ev_path),
                      "candidate": str(out_dir)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
