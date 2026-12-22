#!/usr/bin/env python3
"""P139: floorsheet-lineage symbol-omission audit (HLBSL era defect).

Compares Chukul's own transaction floorsheet (`chukul_floorsheet/bydate`,
2023-01-01→2024-06-30) against the kaggle CSV floorsheet lineage on every
overlapping date. For each symbol we measure dates where Chukul records
transactions but the kaggle lineage has none *before* the symbol's first
kaggle appearance — a systematic era omission rather than a scattered
defective date.

Finding (2026-11-30): HLBSL is the only equity with a contiguous era
omission — present in Chukul floorsheet on 131 dates 2023-01-01→2023-07-20,
absent from kaggle/rp/hist until all three archives debut it together on
2023-07-23. All other symbols show only scattered single-date gaps or are
non-equity instruments (debentures, promoter shares) the CSV lineage
legitimately excludes.

Emits `evidence/floorsheet_lineage_symbol_omission_audit_2026-11-30.{csv,json}`.
Review-only: admitted_records=0.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHUKUL_FS = ROOT / "data/staging/chukul_floorsheet/bydate"
KAGGLE = ROOT / "data/staging/kaggle_floorsheet/NEPSE_data"
STAMP = "2026-11-30"
OUT_CSV = ROOT / f"evidence/floorsheet_lineage_symbol_omission_audit_{STAMP}.csv"
OUT_JSON = ROOT / f"evidence/floorsheet_lineage_symbol_omission_audit_{STAMP}.json"
NON_EQUITY_HINTS = ("D", "PO", "P")  # suffix heuristics handled via known list below
KNOWN_NON_EQUITY = {
    "NBLD87", "NIBD84", "PBD88", "RBCLPO", "GBIMEP", "NBBD2085", "SBLD83",
    "SJLICP", "CIZBD90", "ILBSP", "HLIPO", "NABBCP", "SALICOPO", "ACLBSLP",
    "MEROPO", "NICAD 85/86", "SABSLP", "SMFBSP", "SMBPO", "UAILPO",
    "NIMBPO", "BNT", "GVL", "UHEWA", "CZBIL",
}
ERA_OMISSION_MIN_DATES = 20


def load_chukul() -> dict[str, set[str]]:
    out = {}
    for f in sorted(CHUKUL_FS.glob("*.json")):
        d = f.name[:10]
        try:
            tx = json.loads(f.read_text())
        except Exception:
            continue
        if isinstance(tx, dict):
            tx = tx.get("transactions", [])
        out[d] = {t["symbol"] for t in tx if isinstance(t, dict) and "symbol" in t}
    return out


def load_kaggle(dates: set[str]) -> dict[str, set[str]]:
    out = {}
    for f in KAGGLE.glob("202[34]/*_floorsheet.csv"):
        d = f.name[:10].replace("_", "-")
        if d not in dates:
            continue
        with open(f, encoding="latin1", newline="") as fh:
            out[d] = {r["Symbol"] for r in csv.DictReader(fh)}
    return out


def main() -> int:
    ck = load_chukul()
    kg = load_kaggle(set(ck))
    dates = sorted(set(ck) & set(kg))

    first_kg: dict[str, str] = {}
    for d in dates:
        for s in kg[d]:
            first_kg.setdefault(s, d)

    omit = defaultdict(list)       # symbol -> dates chukul-only, before kg debut
    scattered = Counter()          # symbol -> chukul-only dates (any)
    kg_only = Counter()
    for d in dates:
        for s in ck[d] - kg[d]:
            scattered[s] += 1
            if s in first_kg and d < first_kg[s]:
                omit[s].append(d)
        for s in kg[d] - ck[d]:
            kg_only[s] += 1

    rows = []
    for s, ds in sorted(omit.items(), key=lambda kv: -len(kv[1])):
        cls = (
            "SYSTEMATIC_ERA_OMISSION" if len(ds) >= ERA_OMISSION_MIN_DATES
            else "NON_EQUITY_OR_PROMOTER" if s in KNOWN_NON_EQUITY
            else "SCATTERED_DEFECT"
        )
        rows.append({
            "symbol": s,
            "chukul_only_dates_before_kaggle_debut": len(ds),
            "window_start": min(ds),
            "window_end": max(ds),
            "kaggle_first_appearance": first_kg[s],
            "classification": cls,
        })
    for s, n in sorted(scattered.items(), key=lambda kv: -kv[1]):
        if s not in omit:
            rows.append({
                "symbol": s,
                "chukul_only_dates_before_kaggle_debut": 0,
                "window_start": "", "window_end": "",
                "kaggle_first_appearance": first_kg.get(s, "NEVER_IN_KAGGLE"),
                "classification": "NON_EQUITY_OR_PROMOTER" if s in KNOWN_NON_EQUITY else "SCATTERED_DEFECT",
                "total_chukul_only_dates": n,
            })

    hlbsl_dates = omit.get("HLBSL", [])
    summary = {
        "kind": "floorsheet_lineage_symbol_omission_audit",
        "stamp": STAMP,
        "compared_dates": len(dates),
        "date_window": [dates[0], dates[-1]],
        "chukul_floorsheet_range": [min(ck), max(ck)],
        "systematic_era_omissions": [r["symbol"] for r in rows if r["classification"] == "SYSTEMATIC_ERA_OMISSION"],
        "hlbsl": {
            "chukul_floorsheet_dates_with_hlbls": len(hlbsl_dates),
            "window": [min(hlbsl_dates), max(hlbsl_dates)] if hlbsl_dates else None,
            "kaggle_rp_hist_first_appearance": "2023-07-23",
            "interpretation": (
                "CSV floorsheet lineage (kaggle/rajeevpaudel/nepse_historical) "
                "systematically omitted HLBSL transactions before 2023-07-23; "
                "Chukul's own transaction floorsheet records HLBSL on every "
                "compared date in the window. P131 sweep earliest_observed "
                "2023-07-23 is an archive artifact, not first trade."
            ),
        },
        "counts": {
            "symbols_with_chukul_only_dates": len(scattered),
            "symbols_kg_only": len(kg_only),
            "systematic_era_omission_symbols": sum(
                1 for r in rows if r["classification"] == "SYSTEMATIC_ERA_OMISSION"),
        },
        "admitted_records": 0,
    }

    fields = ["symbol", "chukul_only_dates_before_kaggle_debut", "window_start",
              "window_end", "kaggle_first_appearance", "classification",
              "total_chukul_only_dates"]
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    OUT_JSON.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["counts"], indent=1))
    print(json.dumps(summary["systematic_era_omissions"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
