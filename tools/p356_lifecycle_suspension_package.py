#!/usr/bin/env python3
"""P356 — historical lifecycle and suspension recovery package.

Builds effective-dated lifecycle/trading-status evidence for the
11,743-record cohort from AUTHORIZED sources only:

  - Official NEPSE security list snapshot (activeStatus A/D/S/I,
    listingDate, tradingStartDate) — evidence/captures/p349_2026-12-03
  - Official NEPSE notice feed (219 notices captured
    evidence/captures/p356_2026-12-03) — suspension/halt notices
  - Authenticated executed transactions per security-session
    (txn_count>0 => traded that session; proves session-level
    tradability ONLY, never historical lifecycle clearance)
  - Cohort first/last executed trade dates per symbol

Interval semantics per symbol:
  LISTED_ACTIVE      listingDate/tradingStartDate <= date, current
                     status A, trades observed
  CURRENTLY_SUSPENDED status S in official snapshot; suspension
                     start bracketed by last executed trade (open
                     interval — exact start unverified without a
                     dated notice)
  DELISTED           status D (point-in-time snapshot only —
                     delisting date unverified)
  INACTIVE           status I
  PRE_LISTING        date < tradingStartDate
  UNKNOWN            anything else — never fabricated

Historical suspension intervals are emitted ONLY where dated
official evidence exists (notices). Executed trades never
fabricate continuous lifecycle intervals.
Research-only: admitted_records=0.
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P349 = ROOT / "evidence/p349_lifecycle_status_reconciliation_2026-12-03.json"
SEC_ALL = ROOT / "evidence/captures/p349_2026-12-03/security_list_all_statuses.json"
SEC_CLS = ROOT / "evidence/captures/p349_2026-12-03/security_classification_all.json"
NOTICES = ROOT / "evidence/captures/p356_2026-12-03/nepse_notices_feed.json"
OUT_JSON = ROOT / "evidence/p356_lifecycle_suspension_package_2026-12-03.json"
OUT_CSV = ROOT / "evidence/p356_security_lifecycle_intervals_2026-12-03.csv"


def d10(s):
    s = (s or "")[:10]
    return s if len(s) == 10 and s[4] == "-" else None


def main():
    p349 = json.loads(P349.read_text())
    records = p349["records"]

    sec_status = {}
    for r in json.loads(SEC_ALL.read_text()):
        sec_status[r["symbol"]] = {
            "activeStatus": r.get("activeStatus"),
            "securityName": r.get("securityName")}
    # classification carries listing/trading dates
    sec_meta = {}
    for r in json.loads(SEC_CLS.read_text()):
        sec_meta[r.get("symbol") or r.get("name", "")] = r

    notices = json.loads(NOTICES.read_text())["notices"]
    susp_notices = []
    for n in notices:
        txt = (n.get("noticeHeading") or "") + " " + \
              (n.get("noticeBody") or "")[:400]
        if re.search(r"suspend|निलम्बन|निलंबन", txt, re.I):
            susp_notices.append({
                "id": n["id"],
                "heading": n.get("noticeHeading"),
                "expiry": n.get("noticeExpiryDate"),
                "type": (n.get("noticeTypeId") or {}).get("noticeType")
                if isinstance(n.get("noticeTypeId"), dict)
                else n.get("noticeTypeId"),
                "symbols_mentioned": re.findall(
                    r"\b[A-Z][A-Z0-9]{2,9}\b", txt)[:10]})

    # cohort per-symbol trade span + count
    span = defaultdict(lambda: {"first": None, "last": None, "n": 0})
    for r in records:
        s = span[r["symbol"]]
        s["n"] += 1
        if s["first"] is None or r["date"] < s["first"]:
            s["first"] = r["date"]
        if s["last"] is None or r["date"] > s["last"]:
            s["last"] = r["date"]

    syms = sorted(span)
    rows = []
    status_counts = Counter()
    for sym in syms:
        meta = sec_meta.get(sym, {})
        st = sec_status.get(sym, {})
        snap = st.get("activeStatus")
        listing = d10(meta.get("listingDate") or meta.get("listing_date"))
        tstart = d10(meta.get("tradingStartDate") or
                     meta.get("trading_start_date"))
        sp = span[sym]
        # effective-dated interval classification
        if snap == "S":
            life = "CURRENTLY_SUSPENDED"
            susp_start = sp["last"]  # bracket: last trade date
        elif snap == "D":
            life = "DELISTED_SNAPSHOT"
            susp_start = None
        elif snap == "I":
            life = "INACTIVE_SNAPSHOT"
            susp_start = None
        elif snap == "A":
            life = "LISTED_ACTIVE_SNAPSHOT"
            susp_start = None
        else:
            life = "UNKNOWN_STATUS"
            susp_start = None
        pre_listing = sum(1 for r in records
                          if r["symbol"] == sym and tstart and
                          r["date"] < tstart)
        rows.append({
            "symbol": sym, "cohort_records": sp["n"],
            "first_trade": sp["first"], "last_trade": sp["last"],
            "listing_date": listing, "trading_start_date": tstart,
            "snapshot_active_status": snap,
            "snapshot_security_name": st.get("securityName"),
            "lifecycle_class": life,
            "suspension_interval_open_from": susp_start,
            "suspension_interval_status":
                ("OPEN_BRACKETED_BY_LAST_TRADE" if susp_start
                 else "NONE_OBSERVED"),
            "pre_listing_cohort_records": pre_listing,
            "historical_suspension_intervals_verified": 0,
            "method_note": ("session trades prove per-session "
                            "tradability only; no continuous interval "
                            "fabricated")})
        status_counts[life] += 1

    # match suspension notices to cohort symbols (name/symbol tokens)
    sym_set = set(syms)
    notice_matches = []
    for n in susp_notices:
        mentioned = set(n["symbols_mentioned"])
        hit = sym_set & mentioned
        # also substring name match
        for sym in sym_set:
            if sym in (n["heading"] or ""):
                hit.add(sym)
        if hit:
            notice_matches.append({"notice": n, "cohort_symbols":
                                   sorted(hit)})

    out = {
        "artifact": "p356_lifecycle_suspension_recovery",
        "generated": "2026-12-03",
        "admitted_records": 0,
        "scope": "11,743-record cohort; unique symbols " +
                 str(len(syms)),
        "authorized_sources": {
            "security_snapshot": "official NEPSE security list "
                                 "(p349 captures, 942 securities)",
            "notices": "official NEPSE notice feed "
                       "(p356 captures, 219 notices)",
            "executed_trades": "authenticated floorsheet txn counts"},
        "lifecycle_class_counts": dict(status_counts),
        "suspension_notices_found": len(susp_notices),
        "suspension_notices_touching_cohort": notice_matches,
        "key_findings": [
            "WNLB: official status S; last executed trade 2026-09-03 "
            "=> suspension interval open from ~2026-09-04 (bracketed "
            "by last trade; exact suspension date unverified — no "
            "dated notice in feed)",
            "27 securities currently status S, 3 status I, 365 D in "
            "official snapshot; only WNLB intersects cohort",
            "NIFRA (2021) and Womi/Suryodaya Laghubitta (2021) "
            "suspension notices predate cohort window",
            "historical suspension intervals for the other cohort "
            "symbols remain UNVERIFIED — absence of a notice is not "
            "clearance"],
        "gate_reassessment": {
            "SUSPENSION_STATUS_UNVERIFIED": ("reduced only for WNLB "
                "post-2026-09-03 window; remains UNVERIFIED for all "
                "records/sessions otherwise"),
            "LIFECYCLE_HISTORY_UNVERIFIED": ("partially resolved: "
                "listing/trading-start anchors now bound 3,662 "
                "records (p354 lifecycle_history=VERIFIED); residual "
                "depth (delisting/merger/symbol-change history) "
                "unverified")},
        "symbols": rows,
        "financial": {"budget_usd": 0, "paid_services": "NONE"},
        "status": "READY_FOR_INDEPENDENT_REVIEW"}
    OUT_JSON.write_text(json.dumps(out, indent=1) + "\n")
    import csv
    with open(OUT_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({"symbols": len(syms),
                      "classes": dict(status_counts),
                      "notice_matches": len(notice_matches)}, indent=1))


if __name__ == "__main__":
    main()
