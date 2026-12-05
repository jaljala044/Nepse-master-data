#!/usr/bin/env python3
"""T05 — security lifecycle register.

Emits supported lifecycle records for every master row: listing,
initial trading, suspension, resumption, delisting, merger migration,
security-type classification and listing-eligibility periods. Every
event is bound to source evidence and an available-at timestamp.
Unknown dates stay null — never fabricated.

Research-only: admitted_records=0.
"""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MASTER = ROOT / "evidence" / \
    "g12_effective_dated_security_master_2026-12-04.csv"
ADDENDUM = ROOT / "evidence" / \
    "t04_identity_reconciliation_2026-12-06.json"
OUT = ROOT / "evidence" / "t05_lifecycle_register_2026-12-06.json"

# evidence availability anchors (capture/retrieval dates)
AVAIL = {
    "p349_capture": "2026-12-03",       # official API captures dir
    "listed_companies": "2026-11-23",   # nepsepy staging dir date
    "g06_resolution": "2026-12-04",
    "snapshot_status": "2026-12-03",    # all-statuses capture date
    "observed_trades": "2026-12-05",    # latest staged retrieval
    "agent10_merger_docs": "2026-12-03",
}

MERGER_PREDECESSORS = {
    "SDLBSL": {"successor": "SMPDA", "news_id": "64777", "stage": "MOU"},
    "KLBSL": {"successor": "MATRI", "news_id": "64670", "stage": "MOU",
              "note": "companion docs 66007 filed under JALPA — chain "
                      "KLBSL->JALPA->MATRI possible, UNVERIFIED"},
    "NLBBL": {"successor": "NMLBBL", "news_id": "56477", "stage": "MOU"},
}
MERGER_SUCCESSORS = {"SMPDA", "MATRI", "NMLBBL", "JALPA"}


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def events_for(r):
    ev = []
    sym = r["symbol"]
    cls = r.get("lifecycle_class", "")
    snap = r.get("snapshot_active_status", "")

    ev.append({
        "event": "SECURITY_TYPE_DEFINED",
        "value": r.get("instrument_class"),
        "effective_date": None,
        "source": r.get("evidence") or "g12_master",
        "available_at": AVAIL["p349_capture"],
        "note": "instrument class bound to official classification / "
                "listed_companies / g06 resolution; no historical "
                "type-change evidence recovered"})

    if r.get("listing_date"):
        ev.append({
            "event": "LISTING",
            "value": r["listing_date"],
            "source": "p349_security_classification_all.listingDate",
            "available_at": AVAIL["p349_capture"],
            "note": "official exchange listing date"})

    if r.get("first_observed_trade"):
        ev.append({
            "event": "INITIAL_TRADE_OBSERVED",
            "value": r["first_observed_trade"],
            "source": "staged official today-price + ShareSansar "
                      "histories (g12 observed window)",
            "available_at": AVAIL["observed_trades"],
            "note": "first observed trade in staged evidence — "
                    "observation bound, not necessarily IPO date"})

    if cls == "DELISTED_SNAPSHOT":
        ev.append({
            "event": "DELISTING",
            "value": None,
            "status": "DELISTED_AS_OF_SNAPSHOT",
            "snapshot_status": snap,
            "source": "p349_security_list_all_statuses",
            "available_at": AVAIL["snapshot_status"],
            "note": "delisted per 2026-12-03 snapshot; delisting date "
                    "NOT evidenced — effective_to left open"})
    elif cls == "SUSPENDED_SNAPSHOT":
        note = ("suspension open-bracketed after last trade "
                "2026-09-03; exact date unverified (P356)"
                if sym == "WNLB" else
                "suspended per snapshot; interval dates unverified")
        ev.append({
            "event": "SUSPENSION",
            "value": None,
            "status": "SUSPENDED_AS_OF_SNAPSHOT",
            "snapshot_status": snap,
            "source": "p349_security_list_all_statuses" +
                      (" + p356_lifecycle_suspension_package"
                       if sym == "WNLB" else ""),
            "available_at": AVAIL["snapshot_status"],
            "note": note})
    elif cls == "INACTIVE_SNAPSHOT":
        ev.append({
            "event": "INSTRUMENT_INACTIVE",
            "value": None,
            "status": "INACTIVE_AS_OF_SNAPSHOT",
            "snapshot_status": snap,
            "source": "p349_security_list_all_statuses",
            "available_at": AVAIL["snapshot_status"],
            "note": "inactive status per snapshot; semantics "
                    "unverified — not asserted as delisting"})

    if sym in MERGER_SUCCESSORS:
        ev.append({
            "event": "MERGER_SUCCESSOR_CANDIDATE",
            "value": None,
            "status": "DECLARED_UNATTESTED",
            "source": "agent10_ca_adjudication_2026-12-03.json",
            "available_at": AVAIL["agent10_merger_docs"],
            "note": "successor in declared merger chain; effective "
                    "migration date unattested"})

    return ev


def eligibility(r):
    """Listing-eligibility period with explicit bound semantics."""
    start = r.get("listing_date") or r.get("first_observed_trade")
    cls = r.get("lifecycle_class", "")
    if cls == "DELISTED_SNAPSHOT":
        end, end_basis = None, "open — delist date unevidenced"
    elif cls == "SUSPENDED_SNAPSHOT":
        end, end_basis = None, "suspended as of snapshot; interval "
        "unverified"
    else:
        end, end_basis = None, "open — active/evidenced"
    return {
        "earliest_bound": start or None,
        "earliest_bound_basis":
            "official listing_date" if r.get("listing_date")
            else "first_observed_trade" if r.get("first_observed_trade")
            else "none — temporal bounds unknown",
        "latest_bound": end,
        "latest_bound_basis": end_basis,
        "temporal_bounds_unknown": not bool(start),
        "pit_rule": "membership requires effective_from<=as_of; "
                    "snapshot status never back-projected"}


def main():
    rows = list(csv.DictReader(open(MASTER, newline="")))
    add = json.loads(ADDENDUM.read_text()) if ADDENDUM.exists() else {}

    register = []
    counts = {"LISTING": 0, "INITIAL_TRADE_OBSERVED": 0,
              "DELISTING": 0, "SUSPENSION": 0, "RESUMPTION": 0,
              "MERGER_MIGRATION": 0, "SECURITY_TYPE_DEFINED": 0}
    for r in rows:
        evs = events_for(r)
        for e in evs:
            counts[e["event"]] = counts.get(e["event"], 0) + 1
        register.append({
            "security_id": r["security_id"],
            "symbol": r["symbol"],
            "instrument_class": r.get("instrument_class"),
            "lifecycle_class": r.get("lifecycle_class"),
            "snapshot_active_status": r.get("snapshot_active_status"),
            "events": evs,
            "listing_eligibility": eligibility(r),
        })

    # predecessor identities absent from master — register entries
    predecessors = []
    for p in add.get("merger_predecessor_bindings", []):
        predecessors.append({
            "symbol": p["predecessor"],
            "in_authoritative_master": False,
            "events": [{
                "event": "MERGER_MIGRATION",
                "value": None,
                "status": "PREDECESSOR_CANDIDATE_DECLARED_UNATTESTED",
                "successor": p["successor_candidate"],
                "successor_security_id": p["successor_security_id"],
                "evidence": p["evidence"],
                "available_at": AVAIL["agent10_merger_docs"],
                "note": "floorsheet-observed " +
                        p.get("floorsheet_window", "") +
                        "; effective/delisting date unattested; "
                        "historical bars restricted"}],
            "listing_eligibility": {
                "earliest_bound": None,
                "earliest_bound_basis": "none — not in authoritative "
                                        "universe",
                "latest_bound": None,
                "latest_bound_basis": "open — delist date unevidenced",
                "temporal_bounds_unknown": True,
                "pit_rule": "never enters certified universe"},
        })
        counts["MERGER_MIGRATION"] += 1

    artifact = {
        "artifact": "t05_lifecycle_register",
        "generated": "2026-12-06",
        "agent": 1,
        "admitted_records": 0,
        "master_csv": "evidence/g12_effective_dated_security_master_"
                      "2026-12-04.csv",
        "master_sha256": sha(MASTER),
        "securities": len(register),
        "predecessor_identities": predecessors,
        "event_counts": counts,
        "event_type_coverage": {
            "listing": "official listingDate where evidenced "
                       "(281 EQ)",
            "initial_trading": "first_observed_trade where evidenced",
            "suspension": "snapshot-bound only; WNLB open-bracket; "
                          "no intervals fabricated",
            "resumption": "zero evidenced — none asserted",
            "delisting": "snapshot-bound only; delist dates null",
            "merger_migration": "Agent-10 DECLARED_UNATTESTED chains; "
                                "no effective dates",
            "symbol_changes": "none evidenced in official captures",
            "security_type_changes": "none evidenced; class bound to "
                                     "2026-12-03 snapshot",
            "listing_eligibility_periods": "per-row bounds with "
                                           "temporal_bounds_unknown "
                                           "flag",
        },
        "available_at_semantics":
            "event.available_at = date the supporting evidence "
            "artifact became available (capture/staging date); "
            "point-in-time consumers must not use events whose "
            "available_at postdates the decision date",
        "preserved": ["admitted_records=0", "no fabricated dates",
                      "snapshot status never back-projected",
                      "unresolved identities preserved"],
        "financial": {"external_expenditure_usd": 0},
    }
    OUT.write_text(json.dumps(
        {"artifact": artifact, "register": register},
        indent=1) + "\n")
    print("wrote", OUT, "securities", len(register),
          "predecessors", len(predecessors))
    print(json.dumps(counts, indent=1))


if __name__ == "__main__":
    main()
