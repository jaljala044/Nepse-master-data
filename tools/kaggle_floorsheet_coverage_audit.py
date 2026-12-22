#!/usr/bin/env python3
"""Kaggle floorsheet coverage audit vs rajeevpaudel raw floorsheet lineage.

The P131 sweep treats every staged kaggle floorsheet file as a complete
session. This audit tests that assumption: for every date present in both
`data/staging/kaggle_floorsheet/NEPSE_data` and
`data/staging/rajeevpaudel_floorsheet_raw/data/floorsheet`, it compares
row counts and — more importantly — the set of traded symbols, restricted
to the 281 equity master symbols (non-equity instruments are legitimately
absent from one lineage's scope on some dates).

Per-date classes:
- COMPLETE_MATCH      — no missing equity symbols and row ratio >= 0.95
- ROWS_UNDERCOUNT     — same equity symbol set but kg rows < 95% of rp rows
- SYMBOLS_MISSING     — >=1 equity symbol traded in rp absent from kg file
- WRONG_CONTENT       — kg file contains equity symbols absent from rp
                        (mislabeled/duplicated block; e.g. the two files
                        that are 500-row slices of the 2026-04-20 session)
- KG_ONLY / RP_ONLY   — date covered by only one lineage

Special file annotations: synthetic 2026-prefixed contract IDs
(2019-10-31, 2020-11-04 — proven subsets of the real 2026-04-20 file),
degenerate all-identical contract IDs (2023-02-16), alternate small-integer
ID scheme (2018-12-17).

Impact join: every sweep row's [coverage_start, candidate] window is tested
against non-COMPLETE dates; symbols whose windows contain defective dates
have overstated coverage claims. Derived evidence only: admitted_records=0.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SWEEP_TOOL = ROOT / "tools/p131_lifecycle_first_trade_sweep.py"
OUT = ROOT / "evidence/kaggle_floorsheet_coverage_audit_2026-11-30"
STAMP = "2026-11-30"

_spec = importlib.util.spec_from_file_location("p131_sweep", SWEEP_TOOL)
p131 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(p131)

KG_DIR = p131.NEPSE_DATA
RP_DIR = ROOT / "data/staging/rajeevpaudel_floorsheet_raw/data/floorsheet"
SECURITY_MASTER = ROOT / "security_master/security_master.csv"
SWEEP_CSV = ROOT / "evidence/p131_lifecycle_first_trade_sweep_2026-11-30/symbol_level_first_trade_sweep.csv"

DATE_COMP = OUT / "date_comparison.csv"
MISSING_SYMS = OUT / "missing_equity_symbols.csv"
WINDOW_IMPACT = OUT / "sweep_window_impact.csv"
SUMMARY = OUT / "summary.json"

ROW_RATIO_COMPLETE = 0.95
WRONG_CONTENT_EXTRA = 10

# Proven defects (see docs/P136): contract IDs stamped with scrape date.
SYNTHETIC_ID_FILES = {"2019-10-31", "2020-11-04"}
DEGENERATE_ID_FILES = {"2023-02-16"}
ALT_ID_FILES = {"2018-12-17"}


def file_trade_date(path: Path) -> str:
    return p131.file_date(path)


def scan_dir(root: Path):
    """Return {date: {"rows": int, "syms": set, "path": str, "sha256": str}}."""
    out = {}
    files = sorted(p for p in root.rglob("*.csv") if p.is_file())
    for n, path in enumerate(files, 1):
        fdate = file_trade_date(path)
        if not fdate:
            continue
        syms = set()
        rows = 0
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        try:
            text = path.read_bytes().decode("utf-8-sig")
        except (OSError, UnicodeDecodeError):
            continue
        for i, line in enumerate(text.splitlines()):
            if i == 0:
                continue
            rows += 1
            parts = line.split(",", 4)
            if len(parts) > 2:
                s = parts[2].strip()
                if s:
                    syms.add(s)
        rel = path.relative_to(ROOT).as_posix()
        out[fdate] = {"rows": rows, "syms": syms, "path": rel, "sha256": h.hexdigest()}
        if n % 500 == 0:
            print(f"scanned {n}/{len(files)} ({root.name})", flush=True)
    return out


def classify_date(kg_syms, rp_syms, kg_rows, rp_rows, equities):
    """Classify one shared date. Returns (class, missing_eq_count, extra_eq_count, ratio)."""
    kg_eq = set(kg_syms) & equities
    rp_eq = set(rp_syms) & equities
    missing_eq = rp_eq - kg_eq
    extra_eq = kg_eq - rp_eq
    ratio = kg_rows / rp_rows if rp_rows else 0.0
    if len(extra_eq) > WRONG_CONTENT_EXTRA:
        cls = "WRONG_CONTENT"
    elif missing_eq:
        cls = "SYMBOLS_MISSING"
    elif ratio < ROW_RATIO_COMPLETE:
        cls = "ROWS_UNDERCOUNT"
    else:
        cls = "COMPLETE_MATCH"
    return cls, len(missing_eq), len(extra_eq), round(ratio, 4)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    equities = {
        r["symbol"] for r in csv.DictReader(open(SECURITY_MASTER, newline="", encoding="utf-8-sig"))
        if r.get("instrument_type") == "equity"
    }
    print("scanning kaggle floorsheet...", flush=True)
    kg = scan_dir(KG_DIR)
    print("scanning rajeevpaudel floorsheet...", flush=True)
    rp = scan_dir(RP_DIR)

    dates = sorted(set(kg) | set(rp))
    comp_rows = []
    missing_rows = []
    class_counts = Counter()
    defective_dates = set()

    for d in dates:
        k, r = kg.get(d), rp.get(d)
        if k and not r:
            cls = "KG_ONLY"
        elif r and not k:
            cls = "RP_ONLY"
        else:
            cls, nmiss, nextra, ratio = classify_date(
                k["syms"], r["syms"], k["rows"], r["rows"], equities)
        class_counts[cls] += 1
        if cls not in ("COMPLETE_MATCH",):
            defective_dates.add(d)
        nmiss = nextra = ""
        ratio_out = ""
        if k and r:
            _, nmiss, nextra, ratio_out = classify_date(
                k["syms"], r["syms"], k["rows"], r["rows"], equities)
        comp_rows.append({
            "trade_date": d, "class": cls,
            "kaggle_rows": k["rows"] if k else "", "rp_rows": r["rows"] if r else "",
            "row_ratio": ratio_out if (k and r) else "",
            "kaggle_equity_symbols": len(k["syms"] & equities) if k else "",
            "rp_equity_symbols": len(r["syms"] & equities) if r else "",
            "missing_equity_symbols": nmiss,
            "extra_equity_symbols": nextra,
            "kaggle_file": k["path"] if k else "", "rp_file": r["path"] if r else "",
            "defect_flag": "|".join(x for x, s in (
                ("SYNTHETIC_2026_ID", SYNTHETIC_ID_FILES),
                ("DEGENERATE_CONTRACT_ID", DEGENERATE_ID_FILES),
                ("ALT_ID_SCHEME", ALT_ID_FILES),
            ) if d in s),
        })
        # recompute symbol diffs for shared dates (stored for missing rows)
        if k and r:
            kg_eq = k["syms"] & equities
            rp_eq = r["syms"] & equities
            for s in sorted(rp_eq - kg_eq):
                missing_rows.append({"trade_date": d, "symbol": s, "class": cls,
                                     "kaggle_file": k["path"], "rp_file": r["path"]})

    with open(DATE_COMP, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(comp_rows[0].keys()))
        w.writeheader()
        w.writerows(comp_rows)
    with open(MISSING_SYMS, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["trade_date", "symbol", "class", "kaggle_file", "rp_file"])
        w.writeheader()
        w.writerows(missing_rows)

    # Sweep window impact: which candidate windows contain defective dates.
    idx = {r["trade_date"]: r for r in comp_rows}
    impact = []
    impact_counts = Counter()
    if SWEEP_CSV.exists():
        for row in csv.DictReader(open(SWEEP_CSV, newline="", encoding="utf-8-sig")):
            start = row.get("coverage_start") or ""
            cand = row.get("earliest_observed_positive_volume_date") or ""
            if not start or not cand:
                continue
            bad = [d for d in defective_dates if start <= d <= cand]
            # restrict to dates that actually have a kaggle file (window dates
            # without files are already coverage gaps, not this defect)
            bad_kg = [d for d in bad if d in kg]
            impact_counts["symbols_with_candidate"] += 1
            if bad_kg:
                impact_counts["windows_with_defective_kaggle_date"] += 1
                for d in bad_kg:
                    impact_counts[f"class_{idx[d]['class']}"] += 1
                severity = {"WRONG_CONTENT": 0, "SYMBOLS_MISSING": 1, "ROWS_UNDERCOUNT": 2, "RP_ONLY": 3, "KG_ONLY": 3}
                worst = min(bad_kg, key=lambda d: severity.get(idx[d]["class"], 4))
                impact.append({
                    "symbol": row["symbol"], "coverage_start": start, "candidate": cand,
                    "tier": row["tier"], "defective_dates": "|".join(bad_kg),
                    "worst_class": idx[worst]["class"],
                })
    with open(WINDOW_IMPACT, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["symbol", "coverage_start", "candidate", "tier", "defective_dates", "worst_class"])
        w.writeheader()
        w.writerows(impact)

    summary = {
        "kind": "kaggle_floorsheet_coverage_audit",
        "stamp": STAMP,
        "kaggle_files": len(kg), "rp_files": len(rp),
        "shared_dates": len(set(kg) & set(rp)),
        "kg_only_dates": len(set(kg) - set(rp)),
        "rp_only_dates": len(set(rp) - set(kg)),
        "class_counts": dict(class_counts),
        "defective_dates_with_kaggle_file": len(defective_dates & set(kg)),
        "missing_equity_symbol_rows": len(missing_rows),
        "sweep_window_impact": dict(impact_counts),
        "special_files": {
            "synthetic_2026_id": sorted(SYNTHETIC_ID_FILES),
            "degenerate_contract_id": sorted(DEGENERATE_ID_FILES),
            "alt_id_scheme": sorted(ALT_ID_FILES),
        },
        "admitted_records": 0,
        "note": "Equity symbol sets compared against security_master (281 equities). Non-equity instruments may legitimately differ between lineages. Row ratio uses raw row counts. WRONG_CONTENT dates are proven mislabeled blocks, not truncation.",
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({"class_counts": dict(class_counts), "impact": dict(impact_counts)}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
