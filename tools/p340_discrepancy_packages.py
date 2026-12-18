#!/usr/bin/env python3
"""P340 — remaining price-discrepancy evidence packages.

Validates the 2,185 odd-lot explanations against transaction-level
evidence and exchange price semantics:

- every excluded extreme trade had qty in 1..9 (consistent with the
  10-share equity lot rule);
- symbols absent from the equity security master (bonds/funds with
  unverified lot sizes) are downgraded to EMPIRICAL_UNVERIFIED —
  qty<10 does NOT establish the official rule for every category;
- tape last-trade close proxies are INFERRED chronology, not
  authenticated exchange timestamps.

Nothing is manufactured; unresolved values are preserved.
Research-only: admitted_records=0.
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DETAIL = ROOT / "evidence/p333_chukul_field_adjudication_detail_2026-12-03.json"
P333 = ROOT / "evidence/p333_price_discrepancy_adjudication_2026-12-03.json"
SM = ROOT / "security_master" / "security_master.csv"


def main():
    detail = json.loads(DETAIL.read_text())
    obs = detail["observations"]
    sm_syms = {r["symbol"] for r in csv.DictReader(open(SM))}

    explained = [r for r in obs if r[-1] == "EXPLAINED_ODDLOT"]
    unexplained = [r for r in obs if r[-1] == "UNEXPLAINED"]

    # validate odd-lot explanations at txn level
    qty_vals = Counter(q for r in explained for q in r[6])
    lot_ok = all(0 < q < 10 for q in qty_vals)
    non_equity = sorted({r[1] for r in explained} - sm_syms)
    downgraded = [r for r in explained if r[1] in non_equity]
    equity_verified = [r for r in explained if r[1] in sm_syms]

    # residual split: oddlot-only vs true residual (adj_extreme None)
    residual = [{"date": r[0], "symbol": r[1], "field": r[2],
                 "official": r[3], "tape": r[4],
                 "excluded_qtys": r[6],
                 "adjusted_extreme": r[8]}
                for r in unexplained]

    p333 = json.loads(P333.read_text())
    close = p333["close_price_conflicts"]["results"]
    agg = p333["aggregate_conflicts"]

    pkg = {
        "artifact": "p340_remaining_price_discrepancies",
        "generated": "2026-12-03", "admitted_records": 0,
        "odd_lot_validation": {
            "explained_observations": len(explained),
            "excluded_trade_qty_range": [min(qty_vals), max(qty_vals)],
            "all_qty_below_10": lot_ok,
            "equity_semantics_verified": len(equity_verified),
            "non_equity_or_unlisted_empirical_only": len(downgraded),
            "non_equity_symbols": non_equity,
            "downgrade_note": (
                "symbols absent from equity security master have "
                "unverified lot sizes; qty<10 exclusion reconciles "
                "empirically but does NOT establish the official "
                "rule for those categories -> treated as unresolved "
                "for admission purposes"),
            "fields": dict(Counter(r[2] for r in explained))},
        "residual_hl_conflicts": {
            "observations": len(residual),
            "unique_symbol_dates": len({(r["date"], r["symbol"])
                                        for r in residual}),
            "detail": residual,
            "status": "PRESERVED_UNRESOLVED — candidates: auction "
                      "prices absent from txn tape or chukul coverage "
                      "gaps; no replacement values manufactured"},
        "sef2_price_basis": [r for r in close
                             if "ODD_LOT" in r.get("verdict", "")],
        "sef2_note": ("official close = last regular-lot trade; "
                      "tape last txn qty50@9.14 — last-trade ordering "
                      "is INFERRED chronology, not authenticated "
                      "exchange timestamps"),
        "gcil_aggregate_conflict": agg,
        "close_price_conflicts": {
            "count": p333["close_price_conflicts"]["count"],
            "results": close,
            "chronology_caveat": "tape_last values are inferred "
                                "last-transaction proxies"},
        "corrected_closing_observations": "none — no values replaced"}
    out = ROOT / "evidence/p340_discrepancy_packages_2026-12-03.json"
    out.write_text(json.dumps(pkg, indent=1))
    print(json.dumps({"explained": len(explained),
                      "equity_verified": len(equity_verified),
                      "downgraded": len(downgraded),
                      "residual_obs": len(residual),
                      "residual_symbol_dates":
                          len({(r["date"], r["symbol"])
                               for r in residual})}, indent=1))


if __name__ == "__main__":
    sys.exit(main())
