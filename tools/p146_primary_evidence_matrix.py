#!/usr/bin/env python3
"""P146 primary-evidence readiness matrix for unverified lifecycle starts.

Consumes only committed, hash-pinned inputs:
  - P145 cohort reconciliation (62 scanner / 77 master-data split)
  - P131 symbol-level first-trade sweep CSV
  - PR469-baseline NEPSE security-classification snapshot (281 rows)
  - P144 identity-boundary reconciliation (8 cases)

Emits per-symbol readiness status. Statuses are evidence-readiness labels,
NOT lifecycle promotions: admitted_records stays 0 and no effective date is
inferred or modified. Symbols whose exchange-reported start predates archive
coverage are COVERAGE_GAP regardless of corroboration strength.
"""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"

COHORT_JSON = EVID / "p145_lifecycle_cohort_reconciliation_2026-12-01.json"
SWEEP_CSV = EVID / "p131_lifecycle_first_trade_sweep_2026-11-30" / "symbol_level_first_trade_sweep.csv"
CLASSIFICATION_JSON = EVID / "pr469_baseline" / "nepse_security_classification_parsed-classification.json"
IDENTITY_JSON = EVID / "p144_identity_boundary_reconciliation_2026-12-01.json"
OUT_MATRIX = EVID / "p146_primary_evidence_matrix_2026-12-01.json"
OUT_REQUESTS = EVID / "p146_primary_evidence_request_matrix_2026-12-01.csv"
OUT_MANIFEST = EVID / "p146_source_manifest_2026-12-01.json"

STATUSES = (
    "VERIFIED_PRIMARY",
    "PARTIAL_PRIMARY",
    "SECONDARY_ONLY",
    "COVERAGE_GAP",
    "NO_EVIDENCE",
)

# Lineages that mirror NEPSE-published data or each other are not independent.
NON_INDEPENDENT_LINEAGES = {"sharesansar_lineage", "zeuton_lineage"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _date(value) -> str | None:
    if not value:
        return None
    return str(value)[:10]


def load_inputs():
    cohort = json.loads(COHORT_JSON.read_text())
    identity = json.loads(IDENTITY_JSON.read_text())
    classification = {str(r["symbol"]).upper(): r for r in json.loads(CLASSIFICATION_JSON.read_text())}
    sweep = {}
    with SWEEP_CSV.open(newline="") as fh:
        for row in csv.DictReader(fh):
            sweep[row["symbol"].upper()] = row
    return cohort, identity, classification, sweep


def independent_lineages(row: dict) -> list[str]:
    raw = row.get("independent_agree_lineages") or ""
    return [x for x in raw.split("|") if x and "sharesansar" not in x and "zeuton" not in x]


def classify(symbol: str, sweep_row: dict | None, cls_row: dict | None,
             identity_cases: dict, request_queue: list) -> dict:
    """Assign evidence-readiness status. Pure function of committed inputs."""
    tier = (sweep_row or {}).get("tier", "")
    exchange_start = _date((sweep_row or {}).get("exchange_reported_trading_start_date"))
    listing = (_date((sweep_row or {}).get("official_listing_date"))
               or _date((cls_row or {}).get("listingDate")))
    earliest_ind = _date((sweep_row or {}).get("earliest_independent_first_date"))
    agree_count = int((sweep_row or {}).get("independent_agree_count") or 0)
    lineages = independent_lineages(sweep_row or {})
    in_identity = symbol in identity_cases

    conflicts = []
    if cls_row:
        cls_start = _date(cls_row.get("tradingStartDate"))
        cls_listing = _date(cls_row.get("listingDate"))
        if exchange_start and cls_start and exchange_start != cls_start:
            conflicts.append({"field": "trading_start_date",
                              "sweep": exchange_start, "classification": cls_start})
        if listing and cls_listing and listing != cls_listing:
            conflicts.append({"field": "listing_date",
                              "sweep": listing, "classification": cls_listing})

    # VERIFIED_PRIMARY: official classification trading-start AND an
    # independent-lineage executed-trade observation on that exact date.
    verified_primary = bool(
        cls_row and exchange_start and earliest_ind == exchange_start
        and agree_count >= 1 and lineages
    )

    if tier == "PRE_ARCHIVE_BOUNDARY_NOT_FIRST_TRADE":
        status = "COVERAGE_GAP"
    elif not sweep_row and not cls_row:
        status = "NO_EVIDENCE"
    elif verified_primary:
        status = "VERIFIED_PRIMARY"
    elif cls_row:
        status = "PARTIAL_PRIMARY"
    elif sweep_row:
        status = "SECONDARY_ONLY"
    else:
        status = "NO_EVIDENCE"

    required = [
        "NEPSE trading-commencement circular for exchange-reported start",
        "NEPSE listing/allotment record with ISIN and security id at start era",
        "Contemporaneous security-classification snapshot (current snapshot is post-hoc)",
    ]
    if in_identity:
        required.append("Corporate-action/continuity record bridging listingDate to tradingStartDate")
        required.append("Historical ISIN/security-id change log (single snapshot cannot prove continuity)")
    if status == "COVERAGE_GAP":
        required.append("Pre-2012 NEPSE daily bulletin or floorsheet archive covering exchange start")
        required.append("Do NOT infer continuity from post-start Chukul bars")
    if status == "VERIFIED_PRIMARY":
        required = ["Independent review sign-off on corroborating executed-trade evidence"]

    # Sparse/re-listed handling: listingDate materially earlier than
    # tradingStartDate with archive gap => flag for separate review; never
    # interpolate missing periods.
    sparse = bool(
        listing and exchange_start and listing[:4] != exchange_start[:4]
        and listing < exchange_start
    )

    rec = {
        "symbol": symbol,
        "status": status,
        "tier": tier or None,
        "cohort": None,  # filled by caller
        "identity_boundary_case": in_identity,
        "exchange_reported_trading_start_date": exchange_start,
        "official_listing_date": listing,
        "earliest_independent_first_date": earliest_ind,
        "independent_agree_count": agree_count,
        "independent_lineages": lineages,
        "coverage_era": (sweep_row or {}).get("coverage_era"),
        "admitted_records": 0,
        "conflicts": conflicts,
        "isin_change_evidence": "NOT_AVAILABLE_SINGLE_SNAPSHOT" if cls_row else "NO_CLASSIFICATION_ROW",
        "sparse_or_relisted_review": sparse,
        "required_primary_evidence": required,
        "notes": (
            "listingDate/tradingStartDate equality and capitalGainBaseDate are corroboration only, "
            "not standalone proof of historical identity"
        ),
    }
    if cls_row:
        rec["security_id"] = cls_row.get("id")
        rec["isin"] = cls_row.get("isin")
        rec["me_instance_number"] = cls_row.get("meInstanceNumber")
        rec["parent_id"] = cls_row.get("parentId")
        rec["classification_active_status"] = cls_row.get("activeStatus")
        rec["capital_gain_base_date"] = _date(cls_row.get("capitalGainBaseDate"))
    request_queue.append({
        "symbol": symbol,
        "status": status,
        "cohort": rec["cohort"],
        "priority": 1 if status in ("VERIFIED_PRIMARY", "PARTIAL_PRIMARY") else 2,
        "required_primary_evidence": " | ".join(required),
    })
    return rec


def main() -> int:
    cohort, identity, classification, sweep = load_inputs()
    identity_cases = {str(c.get("symbol", "")).upper(): c
                      for c in identity.get("identity_boundary_cases", [])}

    overlap = sorted(cohort["cohorts"]["overlap_62"]["symbols"])
    md_only = sorted(cohort["cohorts"]["masterdata_only_15"]["symbols"])
    assert len(overlap) == 62 and len(md_only) == 15, "cohort split changed"

    request_queue: list[dict] = []
    records = []
    for cohort_name, symbols in (("scanner_unverified_62", overlap),
                                 ("masterdata_only_15", md_only)):
        for sym in symbols:
            rec = classify(sym, sweep.get(sym), classification.get(sym),
                           identity_cases, request_queue)
            rec["cohort"] = cohort_name
            if rec["identity_boundary_case"]:
                ic = identity_cases[sym]
                rec["identity_evidence"] = {
                    "chukul_sha256": ic.get("chukul_sha256"),
                    "chukul_first_bar": ic.get("chukul_first_bar"),
                    "classification_result": ic.get("classification"),
                    "isin_continuity_across_periods": "NOT_PROVEN_SINGLE_SNAPSHOT",
                }
            records.append(rec)

    records.sort(key=lambda r: (r["cohort"], r["symbol"]))
    counts = {s: sum(1 for r in records if r["status"] == s) for s in STATUSES}
    matrix = {
        "admitted_records": 0,
        "artifact": "p146_primary_evidence_matrix",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "methodology": (
            "Readiness labels only; no lifecycle promotion, no effective-date inference. "
            "VERIFIED_PRIMARY requires official classification trading-start corroborated by "
            "an independent-lineage executed-trade observation on that date. COVERAGE_GAP "
            "marks pre-archive-boundary starts that cannot be resolved from current inputs."
        ),
        "status_counts": counts,
        "total_symbols": len(records),
        "symbols": records,
    }
    OUT_MATRIX.write_text(json.dumps(matrix, indent=1, sort_keys=True) + "\n")

    request_queue.sort(key=lambda r: (r["priority"], r["symbol"]))
    with OUT_REQUESTS.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["symbol", "cohort", "status", "priority",
                                           "required_primary_evidence"])
        w.writeheader()
        w.writerows(request_queue)

    inputs = [COHORT_JSON, SWEEP_CSV, CLASSIFICATION_JSON, IDENTITY_JSON]
    manifest = {
        "admitted_records": 0,
        "artifact": "p146_source_manifest",
        "generated_at": matrix["generated_at"],
        "inputs": [{"path": str(p.relative_to(ROOT)), "sha256": sha256_file(p)}
                   for p in inputs],
        "outputs": [{"path": str(p.relative_to(ROOT)), "sha256": sha256_file(p)}
                    for p in (OUT_MATRIX, OUT_REQUESTS)],
        "unavailable_primary_sources": [
            "Live NEPSE API unreachable from build environment (curl 000); captures must run on "
            "Docker-capable CI runner or credentialed host",
            "No contemporaneous (pre-2012) NEPSE security-classification history endpoint known",
            "No NEPSE historical first-executed-trade ledger published",
            "No ISIN change-history endpoint in captured API surface",
        ],
    }
    OUT_MANIFEST.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(json.dumps({"status_counts": counts, "total": len(records)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
