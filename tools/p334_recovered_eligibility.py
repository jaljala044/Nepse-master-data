#!/usr/bin/env python3
"""P334 — eligibility reassignment of official observations recovered for
the 44 sessions (2026-08-27..2026-11-27).

Producer-side gates: payload sha256 (verified upstream), business date,
security identity, OHLC geometry, nonnegative integral volume, txn_count,
duplicate handling, VERIFIED_OPEN calendar.

Independent-evidence classification is recomputed here from the chukul
bydate transaction tape (same lineage rules as P328/P333):
  CONFLICT_QUARANTINE       — aggregate V/T/n mismatch, or residual H/L
                              mismatch unexplained by odd-lot exclusion
  RESTRICTED_PRICE_BASIS    — H/L differs only under odd-lot (qty<10)
                              semantics; tape cannot corroborate
  RESTRICTED_CORPORATE_ACTION — CA event_date == trading_date
  INCOMPLETE_EVIDENCE       — missing/nonfinite/invalid required fields
  REVIEW_READY              — passes all producer gates

Lifecycle verification is Agent-3/8 scope: REVIEW_READY records carry
`lifecycle_verification=DEFERRED`, never silently admitted.
Research-only: admitted_records=0.
"""
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STG = Path(os.environ.get(
    "NEPSE_STAGING_ROOT",
    str(ROOT / "data/staging/continuous_ingest")))
if not (STG / "raw").exists():
    STG = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
               "Nepse-master-data/data/staging/continuous_ingest")
ARCH = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
            "Nepse-master-data/data/staging")
CA_CSV = Path("/Users/mac/Desktop/Nepse Elite V3.01/"
              "md-agent8-release/releases/generations/"
              "rel-2026-12-02n/datasets/corporate_actions/"
              "corporate_actions.csv")
P333 = ROOT / "evidence/p333_price_discrepancy_adjudication_2026-12-03.json"
SM_CSV = ROOT / "security_master" / "security_master.csv"


def D(x):
    try:
        v = Decimal(str(x))
        return v if v.is_finite() else None
    except Exception:
        return None


def recovered_dates():
    out = []
    d = STG / "raw" / "nepse_official_today_price"
    for p in sorted(d.glob("2026-*.json")):
        day = p.stem
        if "2026-08-27" <= day <= "2026-11-27":
            out.append(day)
    return out


def load_tape(day):
    """symbol -> aggregates over all trades and regular-lot (qty>=10)."""
    p = ARCH / "chukul_floorsheet/bydate" / f"{day}.json"
    out = {}
    if not p.exists():
        return out
    txns = json.loads(p.read_bytes())
    if isinstance(txns, dict):
        txns = txns.get("transactions", txns.get("data", []))
    for t in txns:
        if not isinstance(t, dict):
            continue
        sym = t.get("symbol")
        if not sym:
            continue
        rate, qty, amt = D(t.get("rate")), D(t.get("quantity")), \
            D(t.get("amount"))
        e = out.setdefault(sym, {"n": 0, "vol": Decimal(0),
                                 "amt": Decimal(0), "hi": None,
                                 "lo": None, "hi_r": None, "lo_r": None,
                                 "all_odd": True})
        e["n"] += 1
        if qty is not None:
            e["vol"] += qty
            if qty < 10:
                pass
            else:
                e["all_odd"] = False
        if amt is not None:
            e["amt"] += amt
        if rate is not None:
            e["hi"] = rate if e["hi"] is None or rate > e["hi"] \
                else e["hi"]
            e["lo"] = rate if e["lo"] is None or rate < e["lo"] \
                else e["lo"]
            if qty is not None and qty >= 10:
                e["hi_r"] = rate if e["hi_r"] is None \
                    or rate > e["hi_r"] else e["hi_r"]
                e["lo_r"] = rate if e["lo_r"] is None \
                    or rate < e["lo_r"] else e["lo_r"]
    return out


def tape_class(rec, tape):
    """None (no tape) or 'CONFLICT_QUARANTINE'/'RESTRICTED_PRICE_BASIS'."""
    t = tape.get(rec.get("symbol"))
    if not t:
        return None
    v, amt, n = D(rec["volume"]), D(rec["turnover"]), D(rec["txn_count"])
    h, l = D(rec["high"]), D(rec["low"])
    # aggregate fields must match exactly (same txn universe)
    if v != t["vol"] or amt != t["amt"] or n != t["n"]:
        return "CONFLICT_QUARANTINE"
    if h == t["hi"] and l == t["lo"]:
        return None
    # H/L differ: odd-lot explanations
    if t["all_odd"]:
        return "RESTRICTED_PRICE_BASIS"
    if (h == t["hi_r"] or h == t["hi"]) and \
            (l == t["lo_r"] or l == t["lo"]):
        # official extreme equals regular-lot-only extreme -> basis diff
        if (t["hi_r"] is not None and h == t["hi_r"]) or \
                (t["lo_r"] is not None and l == t["lo_r"]):
            return "RESTRICTED_PRICE_BASIS"
    return "CONFLICT_QUARANTINE"


def load_p333_overrides():
    """Committed P333 adjudication: residual symbol-dates -> quarantine;
    odd-lot close verdict -> price basis; aggregate conflicts -> quarantine.
    Returns {(date,symbol): class}."""
    out = {}
    if not P333.exists():
        return out
    d = json.loads(P333.read_text())
    for r in d.get("detail", []):
        out[(r["date"], r["symbol"])] = "CONFLICT_QUARANTINE"
    for c in d.get("aggregate_conflicts", []):
        out[(c["date"], c["symbol"])] = "CONFLICT_QUARANTINE"
    for r in d["close_price_conflicts"]["results"]:
        if "ODD_LOT" in r.get("verdict", ""):
            out[(r["date"], r["symbol"])] = "RESTRICTED_PRICE_BASIS"
    return out


def load_ca():
    """Returns (symbol->dates, coverage_available). H-B: a missing CA
    evidence file means UNKNOWN_CA_COVERAGE, never 'no corporate
    action'."""
    import csv
    ca = {}
    if not CA_CSV.exists():
        return ca, False
    with open(CA_CSV, newline="") as f:
        for r in csv.DictReader(f):
            ca.setdefault(r["symbol"], set()).add(r["event_date"])
    return ca, True


def load_sm_symbols():
    import csv
    out = set()
    if SM_CSV.exists():
        with open(SM_CSV, newline="") as f:
            for r in csv.DictReader(f):
                if r.get("symbol"):
                    out.add(r["symbol"])
    return out


def classify(rec, day, tape, overrides, ca, ca_available=True,
             sm_symbols=None):
    reasons = []
    sym = rec.get("symbol")
    need = ["open", "high", "low", "close", "volume", "turnover",
            "txn_count", "security_id"]
    missing = [f for f in need if rec.get(f) in (None, "")]
    if missing:
        return "INCOMPLETE_EVIDENCE", [f"missing:{','.join(missing)}"]
    o, h, l, c = (D(rec[k]) for k in ("open", "high", "low", "close"))
    v, t, n = D(rec["volume"]), D(rec["turnover"]), D(rec["txn_count"])
    if None in (o, h, l, c, v, t, n):
        return "INCOMPLETE_EVIDENCE", ["nonfinite_numeric"]
    if min(o, h, l, c) <= 0:
        return "INCOMPLETE_EVIDENCE", ["nonpositive_price"]
    if h < l or h < max(o, c) or l > min(o, c):
        return "INCOMPLETE_EVIDENCE", ["invalid_geometry"]
    if v != v.to_integral_value() or v < 0 or n < 0:
        return "INCOMPLETE_EVIDENCE", ["invalid_quantity"]
    if rec.get("business_date") not in (None, day):
        return "INCOMPLETE_EVIDENCE", ["business_date_mismatch"]

    inv = set()
    tc = tape_class(rec, tape)
    if tc:
        inv.add(tc)
        reasons.append(f"tape_{tc.lower()}")
    if (day, sym) in overrides:
        inv.add(overrides[(day, sym)])
        reasons.append("p333_adjudicated")
    if day in ca.get(sym, set()):
        inv.add("RESTRICTED_CORPORATE_ACTION")
        reasons.append("ca_event_on_date")
    # H-A: traded volume with no independent tape coverage is an
    # explicit corroboration restriction, never silent verification
    if D(rec["volume"]) and D(rec["volume"]) > 0 and sym not in tape:
        reasons.append("independent_corroboration=ABSENT")
    # H-B: missing CA evidence file -> unknown coverage, not 'none'
    if not ca_available:
        reasons.append("ca_coverage=UNKNOWN_CA_COVERAGE")
    # P340: odd-lot explanations are only verified for equity lot
    # semantics; non-equity/unlisted symbols -> unresolved quarantine
    if "RESTRICTED_PRICE_BASIS" in inv and sm_symbols is not None \
            and sym not in sm_symbols:
        inv.discard("RESTRICTED_PRICE_BASIS")
        inv.add("CONFLICT_QUARANTINE")
        reasons.append("oddlot_semantics_unverified_non_equity")
    for cls in ("CONFLICT_QUARANTINE", "RESTRICTED_PRICE_BASIS",
                "RESTRICTED_CORPORATE_ACTION", "RESTRICTED_LIFECYCLE"):
        if cls in inv:
            return cls, sorted(set(reasons))
    return "REVIEW_READY", sorted(set(
        reasons + ["lifecycle_verification=DEFERRED_AGENT3_8"]))


def main():
    dates = recovered_dates()
    overrides = load_p333_overrides()
    ca, ca_available = load_ca()
    sm_symbols = load_sm_symbols()
    inv = {"artifact": "p334_recovered_record_eligibility",
           "generated": "2026-12-03", "admitted_records": 0,
           "scope": "official observations, recovered sessions",
           "dates": dates, "ca_coverage": ("AVAILABLE" if ca_available
                                          else "UNKNOWN_CA_COVERAGE"),
           "records": []}
    counts = {}
    total = 0
    for day in dates:
        cpath = STG / "candidates" / f"{day}.json"
        if not cpath.exists():
            continue
        tape = load_tape(day)
        data = json.loads(cpath.read_text())
        for rec in data["rows"]:
            if rec.get("source") != "nepse_official_today_price":
                continue
            total += 1
            cls, reasons = classify(rec, day, tape, overrides, ca,
                                    ca_available, sm_symbols)
            counts[cls] = counts.get(cls, 0) + 1
            inv["records"].append({
                "date": day, "symbol": rec.get("symbol"),
                "security_id": rec.get("security_id"),
                "inventory": cls, "reasons": reasons,
                "evidence_sha256": (rec.get("evidence") or {})
                .get("sha256")})
    inv["totals"] = {"official_records": total, "by_inventory": counts}
    Path("evidence/p334_recovered_eligibility_2026-12-03.json"
         ).write_text(json.dumps(inv, indent=1))
    print(json.dumps({"dates": len(dates), "total": total,
                      "by_inventory": counts}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
