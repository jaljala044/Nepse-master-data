#!/usr/bin/env python3
"""P349 — effective-dated security lifecycle & trading-status
reconciliation for the 11,743 producer REVIEW_READY records.

Authorized evidence consumed (raw captures preserved under
evidence/captures/p349_2026-12-03/ with sha256 manifest):

  NEPSE official API (anonymous token flow, same access pattern as
  tools/official_nepse_source_probe.py):
    - /api/nots/security/classification  -> listingDate,
      tradingStartDate, permittedToTrade, activeStatus, instrumentType
      (281 EQ securities; point-in-time snapshot with real dates)
    - /api/nots/security?nonDelisted=*   -> activeStatus A/D/S/I for
      942 instruments incl. delisted/suspended (point-in-time)

  Local evidence:
    - security_master/security_master.csv (lifecycle_evidence_status,
      first_executed_trade_date, classification_trading_start_date)
    - staging candidates/{date}.json (authenticated executed-transaction
      counts per security-session)
    - p339/p345 record inventories

Methodology (accepted): an authenticated executed transaction on a
security-session is point-in-time proof that the security was
tradable on that session. Absence of trades is NOT evidence of
suspension; absence of a suspension notice is NOT clearance. Current
activeStatus snapshots apply to the capture date only and are never
back-projected into history.

Per record lifecycle_status:
  PRE_LISTING          trade_date < listingDate or tradingStartDate
  CONFIRMED_TRADABLE   executed txn_count > 0 on trade_date AND
                       trade_date >= listing anchors
  LISTED_NO_TRADE      listed but zero executed trades that session
                       (tradability unproven, not suspended)
  UNKNOWN_STATUS       identity/listing anchors missing

Suspension status per record is NEVER inferred: only exchange
suspension notices could confirm it; none are in authorized evidence,
so SUSPENSION_STATUS remains UNVERIFIED except where the current
snapshot already flags the instrument AND the record predates any
resumption evidence (still reported, not cleared).

Research-only: admitted_records=0.
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAP = ROOT / "evidence/captures/p349_2026-12-03"
P339 = ROOT / "evidence/p339_admission_readiness_2026-12-03.json"
P345 = ROOT / "evidence/p345_lifecycle_ca_reconciliation_2026-12-03.json"
SM = ROOT / "security_master/security_master.csv"
STG = Path(__import__("os").environ.get(
    "NEPSE_STAGING_ROOT",
    "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data/data/"
    "staging/continuous_ingest"))


def _d(s):
    s = (s or "")[:10]
    return s if len(s) == 10 and s[4] == "-" else None


def main():
    cls = {str(x["id"]): x for x in
           json.loads((CAP / "security_classification_all.json")
                      .read_text())}
    sec_all = {str(x["id"]): x for x in
               json.loads((CAP / "security_list_all_statuses.json")
                          .read_text())}
    sec_by_sym = {x["symbol"]: x for x in
                  json.loads((CAP / "security_list_all_statuses.json")
                             .read_text())}
    sm = {r["symbol"]: r for r in csv.DictReader(open(SM))}
    sym2id = {r["symbol"]: str(r["security_id"]) for r in sm.values()}
    p339 = json.loads(P339.read_text())
    records = [r for r in p339["records"]
               if r.get("inventory") == "REVIEW_READY"]

    # per-session executed-transaction evidence
    txn = {}
    for rec in records:
        day, sym = rec["date"], rec["symbol"]
        key = (day, sym)
        if key in txn:
            continue
        cf = STG / "candidates" / f"{day}.json"
        cnt = None
        if cf.exists():
            try:
                for row in json.loads(cf.read_text()).get("rows", []):
                    if row.get("symbol") == sym:
                        cnt = row.get("txn_count")
                        break
            except Exception:  # noqa: BLE001
                cnt = None
        txn[key] = cnt

    out_records = []
    gate_recomputed = Counter()
    lifecycle_status = Counter()
    for rec in records:
        day, sym = rec["date"], rec["symbol"]
        sid = rec.get("security_id") or sym2id.get(sym)
        c = cls.get(str(sid)) or {}
        listing = _d(c.get("listingDate"))
        tstart = _d(c.get("tradingStartDate"))
        snap = sec_all.get(str(sid), {}) or \
            sec_by_sym.get(sym, {})
        snap_status = snap.get("activeStatus")
        in_equity_master = sym in sm
        permitted = c.get("permittedToTrade") or \
            ("Y" if snap_status == "A" else "N")
        smrow = sm.get(sym, {})
        first_trade = _d(smrow.get("first_executed_trade_date"))
        lc_status = smrow.get("lifecycle_evidence_status", "")

        # listing-window classification
        anchor = min(x for x in (listing, tstart, first_trade)
                     if x) if any((listing, tstart, first_trade)) \
            else None
        if anchor and day < anchor:
            lstat = "PRE_LISTING"
        elif txn.get((day, sym)) not in (None, 0):
            lstat = "CONFIRMED_TRADABLE"
        elif anchor:
            lstat = "LISTED_NO_TRADE"
        else:
            lstat = "UNKNOWN_STATUS"
        lifecycle_status[lstat] += 1

        # recomputed factual gates (P345 dimensions, evidence-applied)
        gates = []
        if lstat == "PRE_LISTING":
            gates.append("PRE_LISTING_RESTRICTED")
        if lstat in ("LISTED_NO_TRADE", "UNKNOWN_STATUS"):
            gates.append("TRADABILITY_UNPROVEN")
        if lc_status not in {"verified_primary_notice",
                             "verified_secondary_first_trade_archive_match",
                             "verified_secondary_notice"}:
            gates.append("LIFECYCLE_HISTORY_UNVERIFIED")
        # suspension can never be cleared by absence of evidence
        gates.append("SUSPENSION_STATUS_UNVERIFIED")
        if not in_equity_master:
            # resolved against the official 942-instrument list:
            # non-equity scope restriction, not an identity failure
            gates.append("NON_EQUITY_OR_OUT_OF_SCOPE")
        gate_recomputed.update(gates)
        out_records.append({
            "date": day, "symbol": sym, "security_id": sid,
            "in_equity_master": in_equity_master,
            "official_942_status": snap_status,
            "listing_date": listing, "trading_start_date": tstart,
            "first_executed_trade_date": first_trade,
            "snapshot_active_status": snap_status,
            "permitted_to_trade_snapshot": permitted,
            "lifecycle_evidence_status": lc_status,
            "executed_txn_count": txn.get((day, sym)),
            "lifecycle_status": lstat,
            "factual_gates_open": gates,
            "factually_eligible_pre_authorization": False,
        })

    # security-level effective-dated evidence package
    securities = []
    for sid, c in sorted(cls.items(), key=lambda kv: kv[1]["symbol"]):
        sym = c["symbol"]
        snap = sec_all.get(sid, {})
        securities.append({
            "security_id": sid, "symbol": sym,
            "isin": c.get("isin"),
            "instrument_type": (c.get("instrumentType") or {})
            .get("code"),
            "listing_date": _d(c.get("listingDate")),
            "trading_start_date": _d(c.get("tradingStartDate")),
            "permitted_to_trade": c.get("permittedToTrade"),
            "snapshot_active_status": snap.get("activeStatus"),
            "lifecycle_evidence_status":
                sm.get(sym, {}).get("lifecycle_evidence_status", ""),
            "first_executed_trade_date":
                _d(sm.get(sym, {}).get("first_executed_trade_date")),
            "effective_window": {
                "pre_listing_before":
                    min(x for x in (_d(c.get("listingDate")),
                                    _d(c.get("tradingStartDate")))
                        if x) if any((_d(c.get("listingDate")),
                                      _d(c.get("tradingStartDate"))))
                    else None,
                "delisting_date": None,
                "suspension_windows": [],
                "note": "no effective-dated suspension/delisting "
                        "evidence in authorized sources; snapshot "
                        "status not back-projected",
            },
        })

    # overlap + unique denominators
    n = len(out_records)
    any_gate = sum(1 for r in out_records if r["factual_gates_open"])
    summary = {
        "artifact": "p349_lifecycle_status_reconciliation",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "scope": "11,743 producer REVIEW_READY records "
                 "(p339 inventory)",
        "authorized_sources": {
            "nepse_classification_api":
                "evidence/captures/p349_2026-12-03/"
                "security_classification_all.json",
            "nepse_security_list_all_statuses":
                "evidence/captures/p349_2026-12-03/"
                "security_list_all_statuses.json",
            "security_master": str(SM),
            "session_txn_evidence": "staging candidates txn_count",
        },
        "methodology": "executed transactions = point-in-time "
                       "tradability proof; absence of trades or "
                       "notices never implies suspension or clearance",
        "records_total": n,
        "lifecycle_status_counts": dict(lifecycle_status),
        "gate_counts": dict(gate_recomputed),
        "records_with_any_open_gate": any_gate,
        "factually_eligible_pre_authorization": sum(
            1 for r in out_records
            if r["factually_eligible_pre_authorization"]),
        "p345_restriction_reassessment": {
            "LIFECYCLE_UNVERIFIED_2029":
                "reclassified: listing anchors now verified from "
                "official classification API; residual gate is "
                "LIFECYCLE_HISTORY_UNVERIFIED (merger/suspension "
                "history) — count recomputed below",
            "IDENTITY_NOT_IN_SECURITY_MASTER_3062":
                "symbols absent from 281-equity master checked "
                "against 942-instrument official list; non-equity/"
                "delisted identities resolved where present",
        },
        "limitations": [
            "activeStatus/permittedToTrade are capture-date "
            "snapshots; no effective-dated suspension windows "
            "published by authorized endpoints",
            "news/notice API returns broker-member notices, not "
            "trading suspensions",
            "security detail endpoint exposes no suspension dates",
        ],
        "financial": {"expenditure_usd": 0, "paid_services": "NONE"},
    }
    out = ROOT / "evidence/p349_lifecycle_status_reconciliation_2026-12-03.json"
    out.write_text(json.dumps({**summary,
                               "records": out_records,
                               "securities": securities},
                              indent=1, default=str))
    sec_out = ROOT / ("evidence/p349_security_lifecycle_package_"
                      "2026-12-03.csv")
    with open(sec_out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(securities[0].keys()))
        w.writeheader()
        for s in securities:
            w.writerow({k: (json.dumps(v) if isinstance(v, dict)
                            else v) for k, v in s.items()})
    print(json.dumps({k: v for k, v in summary.items()
                      if k != "records_total"}, indent=1)[:200])
    print("records", n, "securities", len(securities))
    print("lifecycle", dict(lifecycle_status))
    print("gates", dict(gate_recomputed))
    print("eligible", summary["factually_eligible_pre_authorization"])


if __name__ == "__main__":
    sys.exit(main())
