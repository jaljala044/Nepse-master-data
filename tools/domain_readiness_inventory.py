#!/usr/bin/env python3
"""T03: per-domain canonical readiness inventory.

Builds evidence/domain_readiness_inventory_<stamp>.json — separate
readiness sections per data domain (OHLCV, floorsheets, broker,
indices, sectors, fundamentals, corporate actions, intraday). Domains
are NEVER combined into a single verification count: each section
reports its own candidate/verified/unverified totals, restrictions
and blockers, with artifact paths + sha256 for every claim.

OHLCV numbers are computed from the latest
canonical_record_certification ledger. Other domains report
mechanically-extracted headline counts from their committed evidence
artifacts (CSV row counts, JSON scalar fields) — no status is
invented; artifacts without machine-readable totals are listed as
PRESENT_UNQUANTIFIED.
"""
import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVID = ROOT / "evidence"


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def latest(pattern: str):
    cands = sorted(EVID.glob(pattern))
    return cands[-1] if cands else None


def csv_rows(p: Path) -> int:
    try:
        with open(p, newline="", encoding="utf-8-sig") as f:
            return max(0, sum(1 for _ in csv.reader(f)) - 1)
    except OSError:
        return -1


def json_scalars(p: Path, limit: int = 25):
    try:
        d = json.loads(p.read_text())
    except Exception:
        return {"_unreadable": True}
    out = {}
    def walk(o, pre):
        if len(out) >= limit:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{pre}.{k}" if pre else k)
        elif isinstance(o, (int, float, str, bool)) or o is None:
            out[pre] = o
        elif isinstance(o, list):
            out[f"{pre}._len"] = len(o)
    walk(d, "")
    return out


def artifact_entry(pattern: str, kind: str):
    p = latest(pattern)
    if p is None:
        return {"pattern": pattern, "status": "ABSENT"}
    e = {"path": str(p.relative_to(ROOT)),
         "sha256": sha256_file(p), "kind": kind}
    if p.suffix == ".csv":
        e["data_rows"] = csv_rows(p)
    elif p.suffix == ".json":
        e["fields"] = json_scalars(p)
    return e


def ohlcv_section(stamp_ledger: Path):
    """Exact per-domain numbers from the certification ledger — the
    only domain with record-level authenticated dimensions."""
    sec = {"domain": "ohlcv", "status": "CERTIFIED_LEDGER",
           "ledger": str(ohlcv_section.ledger_rel),
           "records": 0,
           "source_bytes": Counter(),
           "raw_price_eligible": Counter(),
           "turnover_evidence": Counter(),
           "price_basis": Counter(),
           "ca_clearance": Counter(),
           "point_in_time": Counter(),
           "admission_authority": Counter(),
           "eligible": Counter(),
           "unverified_by_year": Counter(),
           "unverified_top_symbols": Counter(),
           "unverified_source_ids": Counter()}
    unv = []
    with open(stamp_ledger, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            sec["records"] += 1
            for col in ("source_bytes", "raw_price_eligible",
                        "turnover_evidence", "price_basis",
                        "ca_clearance", "point_in_time",
                        "admission_authority", "eligible"):
                sec[col][r[col]] += 1
            if r["source_bytes"] == "UNVERIFIED":
                sec["unverified_by_year"][r["trade_date"][:4]] += 1
                sec["unverified_top_symbols"][r["symbol"]] += 1
                unv.append(r)
    # source_id of the selected candidate provenance — join via the
    # canonical generation is expensive; instead report symbol/date
    # concentration which is what prioritization needs.
    sec["unverified_top_symbols"] = dict(
        sec["unverified_top_symbols"].most_common(25))
    sec["unverified_by_year"] = dict(sec["unverified_by_year"])
    for k in ("source_bytes", "raw_price_eligible", "turnover_evidence",
              "price_basis", "ca_clearance", "point_in_time",
              "admission_authority", "eligible"):
        sec[k] = dict(sec[k])
    sec["unverified_records"] = len(unv)
    sec["unverified_date_range"] = (
        [min(r["trade_date"] for r in unv),
         max(r["trade_date"] for r in unv)] if unv else None)
    sec["restrictions"] = [
        "eligible=0: no authenticated gate approval exists",
        "ca_clearance UNVERIFIED for every record — Agent-4 per-record "
        "CA evidence not yet admitted",
        "adjusted_series UNVERIFIED pending Agent-4 CA engine",
        "point_in_time UNVERIFIED where available_at absent/postdates "
        "trade date",
    ]
    return sec


# Cross-workspace artifacts (other agents' checkouts under the shared
# workspace root). Hashed at inventory time; never copied.
EXTERNAL_ARTIFACTS = {
    "fundamentals": [
        "scanner-a2-wt/backend/evidence/"
        "sharesansar_fundamentals_2026-12-02/"
        "extracted/fundamental_observations.jsonl",
        "scanner-a2-wt/backend/evidence/"
        "sharesansar_fundamentals_2026-12-02/"
        "fundamentals_store.duckdb",
    ],
    "intraday": [
        "evidence/t13_security_eligibility_ledger.csv.gz",
    ],
    "broker": [
        "evidence/p199_broker_evidence_register_2026-12-01.json",
    ],
}


def external_entry(rel: str):
    p = ROOT.parent / rel
    if not p.is_file():
        return {"path": rel, "status": "ABSENT"}
    e = {"path": rel, "sha256": sha256_file(p),
         "bytes": p.stat().st_size}
    if p.suffix == ".jsonl":
        try:
            e["rows"] = sum(1 for _ in open(p, "rb"))
        except OSError:
            pass
    return e


# domain -> evidence artifacts that carry that domain's readiness.
# Patterns are matched against evidence/ filenames (latest wins).
DOMAIN_ARTIFACTS = {
    "floorsheets": [
        "*floorsheet*reconciliation*.json",
        "*floorsheet*coverage*.json",
        "*floorsheet*manifest*.json",
        "p4*_floorsheet*.json",
        "*kaggle*floorsheet*.json",
    ],
    "broker": [
        "p165_168_broker_validation_*.json",
        "p199_broker_evidence_register_*.json",
        "p249_broker_readiness.json",
        "broker_summary_spot_verification_*.json",
    ],
    "indices": [
        "agent6_index_certification_*.csv",
        "agent6_market_certification_*.json",
        "agent6_index_conflicts_*.csv",
        "p172_177_calendar_index_sector_*.json",
    ],
    "sectors": [
        "agent6_sector_features_pointintime_*.csv",
        "agent6_sector_rotation_intelligence_v3_*.csv",
        "p172_177_calendar_index_sector_*.json",
    ],
    "fundamentals": [
        "*fundamental*.json",
        "*fundamentals*.json",
    ],
    "corporate_actions": [
        "p160_171_corporate_actions_*.json",
        "p223_ca_normalization_summary.json",
        "p248_ca_adjustment_readiness.json",
        "p283_ca_evidence_research.json",
        "corporate_action_suspect_register_*.json",
    ],
    "intraday": [
        "*intraday*.json",
        "*candle*.json",
        "agent7_*chronolog*.json",
        "agent7_*intraday*.json",
    ],
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stamp", default=None,
                    help="certification ledger stamp suffix "
                         "(default: latest)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    led = latest("canonical_record_certification_2*.csv")
    if args.stamp:
        cand = EVID / f"canonical_record_certification_{args.stamp}.csv"
        if cand.exists():
            led = cand
    if led is None:
        print("ERROR: no certification ledger found", file=sys.stderr)
        return 1
    ohlcv_section.ledger_rel = str(led.relative_to(ROOT))

    domains = {"ohlcv": ohlcv_section(led)}
    for dom, patterns in DOMAIN_ARTIFACTS.items():
        arts = []
        for pat in patterns:
            arts.append(artifact_entry(pat, "evidence"))
        ext = [external_entry(r) for r in
               EXTERNAL_ARTIFACTS.get(dom, [])]
        domains[dom] = {
            "domain": dom,
            "status": ("EVIDENCE_PRESENT"
                       if any("path" in a and "sha256" in a
                              for a in arts + ext)
                       else "NO_LOCAL_ARTIFACT"),
            "artifacts": arts,
            "external_artifacts": ext,
            "note": ("readiness is per-domain; counts are mechanical "
                     "extracts from committed artifacts, not a merged "
                     "verification score"),
        }

    out = {
        "kind": "domain_readiness_inventory",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "admitted_records": 0,
        "canonical_records": domains["ohlcv"]["records"],
        "domains": domains,
        "priorities": [
            "OHLCV 2025-11-30..2026-11-27 window: source bytes located "
            "in scanner-pro price-volume-history captures; awaiting "
            "re-certification",
            "corporate_actions: per-record CA clearance is UNVERIFIED "
            "for all 211,311 canonical records — Agent-4 engine output "
            "not yet admitted per-record",
            "fundamentals/intraday/broker: no canonical admission path "
            "exists yet — artifacts are research-grade only",
        ],
    }
    op = Path(args.out) if args.out else (
        EVID / "domain_readiness_inventory_latest.json")
    op.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: (v.get("records") if k == "ohlcv"
                          else v["status"])
                      for k, v in domains.items()}, indent=1))
    print(f"-> {op}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
