#!/usr/bin/env python3
"""Agent-6 index/sector record-level eligibility package (proposal for Agent-8).

Evaluates every index observation across the known research sources and
splits records into three inventories: ELIGIBLE_CANDIDATE, INCOMPLETE,
QUARANTINED. This package DOES NOT authenticate or admit anything —
Agent-8 remains the certification authority. Output is labelled
PROPOSED_FOR_AGENT8_REVIEW with admitted_records=0.

Checks per record:
  source_known            — source lineage is a recognised producer
  source_hash_bound       — original source file SHA-256 available
  trading_date_verified   — date is a verified calendar session
  ohlc_geometry_ok        — high >= max(open,close), low <= min(open,close),
                            positive finite prices
  no_duplicate_conflict   — no same (date, sector) group with divergent
                            close across sources
  availability_timestamp  — historical availability evidence present
  effective_dated_membership — sector membership effective-dated evidence
  index_methodology       — published index methodology reference
"""
import csv
import gzip
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
STAMP = "2026-12-01"
OUT_STAMP = "2026-12-03"

KNOWN_SOURCES = {
    "hf_indices",
    "menace_full_nepse_history_api",
    "menace_full_nepse_history_api+agent6_recovery",
    "sharesansar_index_history_api",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_hf_hashes(staging: Path) -> dict:
    """date -> sha256 of the per-date hf_indices gz payload."""
    out = {}
    d = staging / "hf_indices"
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.csv.gz")):
        out[p.stem.replace(".csv", "")] = sha256_file(p)
    return out


def load_menace_hashes(staging: Path) -> dict:
    out = {}
    for sub in ("index", "subindices"):
        for adj in ("unadjusted", "adjusted"):
            d = staging / "menace_full" / "data" / sub / adj
            if not d.is_dir():
                continue
            for p in d.glob("*.csv"):
                out[p.name] = sha256_file(p)
    return out


def verified_sessions() -> set:
    cal = pd.read_csv(ROOT / "calendar/trading_calendar.csv")
    ok = {"verified_open", "verified_exceptional_open",
          "project_accepted_open"}
    return set(cal.loc[cal["status"].isin(ok), "date"])


def sector_inceptions() -> dict:
    inc = {}
    p = EV / f"agent6_index_gap_classification_{STAMP}.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            inc.setdefault(r["sector"], r.get("sector_inception") or "")
    return inc


PRECISION_TOLERANCE_REL = 0.001  # violations <=0.1% of close = precision


def geometry_eval(o, h, l, c):
    """Return (status, magnitude) where status is
    'pass' | 'precision' | 'material' | 'nonpositive' | 'not_evaluable'.

    magnitude = worst OHLC-boundary violation in index points.
    Zero/negative high-low with positive open-close are treated as
    missing fields (not_evaluable), not violations.
    """
    vals = [o, h, l, c]
    if any(v is None or (isinstance(v, float) and v != v) or v == ""
           for v in vals):
        return "not_evaluable", None
    try:
        o, h, l, c = (float(x) for x in vals)
    except (TypeError, ValueError):
        return "material", None
    if not all(x == x and abs(x) != float("inf") for x in (o, h, l, c)):
        return "material", None
    if min(o, c) <= 0:
        return "nonpositive", None
    if h <= 0 or l <= 0:
        return "not_evaluable", None  # high/low absent upstream
    if not (h >= l):
        return "material", abs(h - l)
    viol = max(l - o, l - c, o - h, c - h, 0.0)
    if viol <= 0:
        return "pass", 0.0
    rel = viol / c if c else 1.0
    return ("precision" if rel <= PRECISION_TOLERANCE_REL
            else "material"), viol


def main(staging_root: str) -> int:
    staging = Path(staging_root)
    sessions = verified_sessions()
    hf_hashes = load_hf_hashes(staging)
    menace_hashes = load_menace_hashes(staging)
    inceptions = sector_inceptions()

    records = []  # dicts
    # 1) research view (hf_indices + menace recovery)
    view = pd.read_csv(ROOT / "research/sector_index/"
                       "sector_index_research_view_2015_2026.csv")
    for _, r in view.iterrows():
        records.append({
            "date": r["date"], "sector": r["sector"],
            "close": r["close"], "source": r["source"],
            "open": r.get("open"), "high": r.get("high"),
            "low": r.get("low"),
            "source_file_sha256": "",
            "availability_timestamp": "",
            "lineage": "research_view",
        })
    # 2) sharesansar staged index records (carry their own hashes)
    p = EV / f"agent6_sharesansar_index_records_{STAMP}.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            records.append({
                "date": r["date"], "sector": r["sector"],
                "close": r["close"], "source": r["source"],
                "open": r.get("open"), "high": r.get("high"),
                "low": r.get("low"),
                "source_file_sha256": r.get("source_file_sha256", ""),
                "availability_timestamp": r.get("retrieved_utc", ""),
                "lineage": "sharesansar_staged",
            })
    # 3) menace-acquired backfill records
    p = EV / f"agent6_sector_index_acquired_{STAMP}.csv"
    if p.exists():
        for r in csv.DictReader(p.open()):
            records.append({
                "date": r["date"], "sector": r["sector"],
                "close": r["close"], "source": r["source"],
                "open": r.get("open") or "", "high": r.get("high") or "",
                "low": r.get("low") or "",
                "source_file_sha256": r.get("source_file_sha256", ""),
                "availability_timestamp": r.get("acquisition", ""),
                "lineage": "menace_acquired",
            })

    # bind hf per-date hashes for hf_indices-sourced view rows
    for rec in records:
        if rec["source"] == "hf_indices" and not rec["source_file_sha256"]:
            rec["source_file_sha256"] = hf_hashes.get(rec["date"], "")

    # conflict detection: same (date, sector) with divergent close
    groups = defaultdict(list)
    for i, rec in enumerate(records):
        groups[(rec["date"], rec["sector"])].append(i)
    conflict_keys = set()
    for key, idxs in groups.items():
        closes = {round(float(records[i]["close"]), 6)
                  for i in idxs
                  if str(records[i]["close"]).replace(".", "", 1)
                  .replace("-", "", 1).isdigit()}
        if len(closes) > 1:
            conflict_keys.add(key)

    inventories = {"ELIGIBLE_CANDIDATE": [], "INCOMPLETE": [],
                   "QUARANTINED_CONFLICT": [], "QUARANTINED_GEOMETRY": [],
                   "QUARANTINED_NONPOSITIVE": []}
    geo_sub = defaultdict(int)
    check_totals = defaultdict(int)
    for rec in records:
        geo_status, geo_mag = geometry_eval(rec["open"], rec["high"],
                                            rec["low"], rec["close"])
        checks = {
            "source_known": rec["source"] in KNOWN_SOURCES,
            "source_hash_bound": bool(rec["source_file_sha256"]),
            "trading_date_verified": rec["date"] in sessions,
            "ohlc_geometry_ok": geo_status == "pass",
            "ohlc_geometry_evaluable": geo_status != "not_evaluable",
            "no_duplicate_conflict":
                (rec["date"], rec["sector"]) not in conflict_keys,
            "availability_timestamp": bool(rec["availability_timestamp"]),
            "effective_dated_membership": False,  # not available anywhere
            "index_methodology": False,           # no methodology doc bound
        }
        for k, v in checks.items():
            check_totals[k] += int(v)
        rec_out = dict(rec)
        rec_out["checks"] = checks
        rec_out["geometry_status"] = geo_status
        rec_out["geometry_violation_magnitude"] = geo_mag
        rec_out["failed_checks"] = [k for k, v in checks.items() if not v]
        if not checks["no_duplicate_conflict"]:
            rec_out["inventory"] = "QUARANTINED_CONFLICT"
        elif geo_status == "nonpositive":
            rec_out["inventory"] = "QUARANTINED_NONPOSITIVE"
        elif geo_status == "material":
            rec_out["inventory"] = "QUARANTINED_GEOMETRY"
            geo_sub["material"] += 1
        elif all(checks.values()):
            rec_out["inventory"] = "ELIGIBLE_CANDIDATE"
        else:
            rec_out["inventory"] = "INCOMPLETE"
            if geo_status == "precision":
                geo_sub["precision_retained_in_incomplete"] += 1
        inventories[rec_out["inventory"]].append(rec_out)

    n = len(records)
    summary = {
        "artifact": "agent6_index_eligibility_package",
        "version": "v2", "generated": OUT_STAMP,
        "supersedes": "v1 (2026-12-02): geometry violations subclassified "
                      "into precision vs material; zero high/low treated "
                      "as missing; inventories split by quarantine cause",
        "status": "PROPOSED_FOR_AGENT8_REVIEW",
        "admitted_records": 0, "self_approved": False,
        "scope": {
            "records_evaluated": n,
            "unique_date_sector_groups": len(groups),
            "conflicting_groups": len(conflict_keys),
            "sectors": sorted({r["sector"] for r in records}),
            "date_range": [min(r["date"] for r in records),
                           max(r["date"] for r in records)],
            "sources": sorted({r["source"] for r in records}),
            "hf_source_files_hashed": len(hf_hashes),
            "menace_source_files_hashed": len(menace_hashes),
            "sector_inceptions_known": len(inceptions),
        },
        "inventories": {k: len(v) for k, v in inventories.items()},
        "geometry_subclass": dict(geo_sub),
        "check_totals": dict(check_totals),
        "global_gaps": [
            "effective_dated_sector_membership: no authoritative source",
            "index_methodology: no published methodology document bound",
            "availability_timestamp: absent for hf_indices view rows",
        ],
        "restrictions": [
            "Index observations are NOT authenticated by stock-level "
            "Agent-8 certification; index-specific admission contract "
            "(agent6_index_evidence_contract_v1.json) remains unanswered.",
            "All market-intelligence outputs remain research-only.",
        ],
    }
    for inv, rows in inventories.items():
        out = EV / f"agent6_index_eligibility_{inv.lower()}_{OUT_STAMP}.csv"
        fields = ["date", "sector", "close", "source", "open", "high",
                  "low", "source_file_sha256", "availability_timestamp",
                  "lineage", "inventory", "geometry_status",
                  "geometry_violation_magnitude", "failed_checks"]
        with out.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            for r in rows:
                w.writerow({**{k: r.get(k, "") for k in fields},
                            "failed_checks": ";".join(r["failed_checks"])})
    (EV / f"agent6_index_eligibility_package_{OUT_STAMP}.json").write_text(
        json.dumps(summary, indent=1))
    print(json.dumps({"inventories": summary["inventories"],
                      "records": n,
                      "conflicts": len(conflict_keys)}, indent=1))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: agent6_index_eligibility_package.py <staging_root>",
              file=sys.stderr)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
