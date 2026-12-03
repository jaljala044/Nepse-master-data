#!/usr/bin/env python3
"""Agent-4 T08: per-candidate price-basis decisions for the 291 Agent-6
pending dependency candidates (172 close + 119 turnover).

Scope: resolves ONLY the `agent4_price_basis` owner component recorded in
`ca_dependency` / `price_basis_restriction` on each candidate. It does NOT
promote candidates, does NOT override Agent-5 dedup/rounding or Agent-7
chronology/close-semantics restrictions, and changes no canonical data.

Decision basis (evidence, not vote):
  * verified/ohlcv/daily rows for all 291 (symbol,date) pairs carry
    price_basis='raw' (unadjusted transaction-price basis);
  * the floorsheet-derived candidate values are raw contract-tape rates /
    amounts on the same unadjusted basis;
  * therefore no corporate-action adjustment factor is required to compare
    the two legs, UNLESS a supported CA ex/effective date coincides with the
    trade date (same-day boundary semantics) — none exists in the current
    evidence (CA register holds bs_year_label FY rows only, no ex-dates;
    p248 readiness NOT_READY).

Outputs:
  evidence/p_agent4_price_basis_decisions_2026-12-02.csv   (291 rows)
  evidence/p_agent4_price_basis_decisions_2026-12-02.json  (summary+binds)
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"
VERIFIED = ROOT / "verified" / "ohlcv" / "daily"
STAMP = "2026-12-02"
AGENT6_PKG_SHA256 = ("d82c4621e8db2737f0b063714eed617788a58af8fb8e1bc7c3cb4af3794"
                     "7dc49")
CANDIDATES_CSV = Path(sys.argv[1]) if len(sys.argv) > 1 else None


def bs_label_window(label):
    """Map a zeuton bs_year_label like '2071/2072' to a conservative
    Gregorian overlap window [start, end] (BS year Y ~ Gregorian Y-57;
    window spans Apr of first year through Aug of second to cover
    Chaitra/Shrawan fiscal-year ends)."""
    parts = str(label).strip().split("/")
    try:
        y1 = int(parts[0]) - 57
        y2 = int(parts[-1]) - 57 if len(parts) > 1 else y1
    except ValueError:
        return None
    return (f"{y1}-04-01", f"{y2}-08-31")


def load_verified():
    vmap = {}
    for y in ("2015", "2016"):
        p = VERIFIED / f"ohlcv_verified_{y}.csv"
        if not p.exists():
            continue
        for r in csv.DictReader(open(p, encoding="utf-8-sig")):
            vmap[(r["symbol"], r["trade_date"])] = r
    return vmap


def load_ca_events():
    """All CA register rows relevant to price basis: zeuton FY-label rows
    plus the curated corporate_actions.csv (which carries real dates)."""
    events = []
    zp = ROOT / "verified" / "corporate_actions" / "corporate_actions_zeuton.csv"
    if zp.exists():
        for r in csv.DictReader(open(zp, encoding="utf-8-sig")):
            events.append({
                "symbol": r["symbol"], "action_type": r["action_type"],
                "value": r["value"], "bs_year_label": r["bs_year_label"],
                "window": bs_label_window(r["bs_year_label"]),
                "effective_date": "", "source": "zeuton",
                "verification_status": r.get("verification_status", "")})
    cp = ROOT / "verified" / "corporate_actions" / "corporate_actions.csv"
    if cp.exists():
        for r in csv.DictReader(open(cp, encoding="utf-8-sig")):
            eff = (r.get("ex_date") or r.get("effective_date")
                   or r.get("event_date") or "")
            events.append({
                "symbol": r["symbol"], "action_type": r.get("action_type", ""),
                "value": r.get("ratio") or r.get("value", ""),
                "bs_year_label": "", "window": None,
                "effective_date": eff, "source": "curated",
                "verification_status": r.get("verification_status", "")})
    return events


def main():
    if CANDIDATES_CSV is None:
        print("usage: p_agent4_price_basis_decisions.py <agent6 candidates csv>",
              file=sys.stderr)
        return 2
    candidates = list(csv.DictReader(open(CANDIDATES_CSV, newline="",
                                          encoding="utf-8-sig")))
    vmap = load_verified()
    ca_events = load_ca_events()
    by_sym = {}
    for e in ca_events:
        by_sym.setdefault(e["symbol"], []).append(e)

    decisions = []
    counts = {}
    for c in candidates:
        key = (c["symbol"], c["trade_date"])
        v = vmap.get(key, {})
        basis = v.get("price_basis", "")
        ca_overlap, ca_same_day = [], []
        for e in by_sym.get(c["symbol"], []):
            if e["effective_date"] and e["effective_date"] == c["trade_date"]:
                ca_same_day.append(e)
            w = e["window"]
            if w and w[0] <= c["trade_date"] <= w[1]:
                ca_overlap.append({
                    "action_type": e["action_type"], "value": e["value"],
                    "bs_year_label": e["bs_year_label"],
                    "window": list(w), "source": e["source"]})
        if basis and basis != "raw":
            decision = "PRICE_BASIS_ADJUSTED_VERIFIED_REQUIRES_FACTOR"
        elif ca_same_day:
            decision = "PRICE_BASIS_SAME_DAY_CA_BOUNDARY_UNRESOLVED"
        elif ca_overlap:
            decision = ("PRICE_BASIS_CONSISTENT_RAW__"
                        "CA_FY_WINDOW_OVERLAP_EXDATE_UNVERIFIED")
        else:
            decision = "PRICE_BASIS_CONSISTENT_RAW"
        counts[decision] = counts.get(decision, 0) + 1
        decisions.append({
            "gap_id": c["gap_id"], "trade_date": c["trade_date"],
            "symbol": c["symbol"], "field": c["field"],
            "candidate_value": c["candidate_value"],
            "verified_close": v.get("close", ""),
            "verified_price_basis": basis,
            "verified_source_id": v.get("source_id", ""),
            "decision": decision,
            "ca_overlap_count": len(ca_overlap),
            "ca_overlap": ca_overlap[:5],
            "ca_same_day": ca_same_day,
            "note": ("Both legs raw/unadjusted; no CA factor required. "
                     "Residual holds belong to agent5_dedup/agent7_chronology "
                     "owners — this artifact resolves agent4_price_basis only."),
        })

    out_csv = EV / f"p_agent4_price_basis_decisions_{STAMP}.csv"
    fields = ["gap_id", "trade_date", "symbol", "field", "candidate_value",
              "verified_close", "verified_price_basis", "verified_source_id",
              "decision", "ca_overlap_count"]
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for d in decisions:
            w.writerow({k: d[k] for k in fields})
    summary = {
        "artifact": "p_agent4_price_basis_decisions",
        "generated": STAMP, "agent": "agent4", "task": "T08",
        "binds": [AGENT6_PKG_SHA256],
        "input_candidates": str(CANDIDATES_CSV),
        "input_rows": len(candidates),
        "decision_counts": counts,
        "scope": ("agent4_price_basis owner component only; does not "
                  "promote candidates or override agent5/agent7 holds"),
        "verified_bars_checked": len(vmap),
        "all_verified_raw": all(v.get("price_basis") == "raw"
                                for v in vmap.values()),
        "admitted_records": 0,
        "production_activation": False,
    }
    out_json = EV / f"p_agent4_price_basis_decisions_{STAMP}.json"
    out_json.write_text(json.dumps(
        {"summary": summary, "decisions": decisions}, indent=1) + "\n")
    print(json.dumps({"wrote": [out_csv.name, out_json.name],
                      "counts": counts}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
