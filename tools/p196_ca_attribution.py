"""P196 — corporate-action attribution for OHLC-price divergences.

Joins the 36,565 ohl_price_discrepancy + 2,643 price_and_volume rows
against corporate_actions evidence; classifies explained/unexplained.
"""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"


def load_ca():
    events = defaultdict(list)
    for p in (ROOT / "verified/corporate_actions").glob("*.csv"):
        for r in csv.DictReader(open(p, newline="", encoding="utf-8-sig")):
            sym = r.get("symbol", "")
            for dk in ("ex_date", "effective_date", "record_date",
                       "date", "action_date"):
                d = r.get(dk, "")
                if d:
                    events[sym].append({"date": d[:10],
                                        "type": r.get("action_type") or
                                                r.get("type") or "",
                                        "file": p.name})
                    break
    return events


def ratio_test(z, c):
    """Check if chukul/zeuton price ratio is consistent with a CA factor."""
    try:
        zc, cc = float(z[3]), float(c[3])
        if zc and cc:
            return round(cc / zc, 4)
    except (TypeError, ValueError, IndexError, ZeroDivisionError):
        pass
    return None


def main():
    reg = list(csv.DictReader(open(
        EV / "p184_ohlcv_divergence_register_2026-12-01.csv",
        newline="", encoding="utf-8-sig")))
    ca = load_ca()
    price_rows = [r for r in reg if r["class"] in
                  ("ohl_price_discrepancy", "price_and_volume_discrepancy")]
    out = Counter()
    ratios = Counter()
    explained_samples = []
    for r in price_rows:
        sym, d = r["symbol"], r["date"]
        evs = [e for e in ca.get(sym, [])
               if abs((__import__("datetime").date.fromisoformat(d) -
                       __import__("datetime").date.fromisoformat(e["date"])
                       ).days) <= 10]
        if evs:
            out["near_corporate_action"] += 1
            if len(explained_samples) < 100:
                explained_samples.append({"symbol": sym, "date": d,
                                          "events": evs[:3],
                                          "ratio": ratio_test(
                                              eval(r["zeuton"]),
                                              eval(r["chukul"]))})
        else:
            out["no_nearby_ca"] += 1
        rt = ratio_test(eval(r["zeuton"]), eval(r["chukul"]))
        if rt:
            ratios[rt] += 1
    res = {
        "task": "P196", "generated": "2026-12-01",
        "price_discrepancy_rows": len(price_rows),
        "attribution": dict(out),
        "top_price_ratios": ratios.most_common(20),
        "ca_events_loaded_symbols": len(ca),
        "samples": explained_samples[:30],
        "note": "HOLD — no adjustment factors computed or admitted; "
                "attribution is proximity-based only",
        "admitted_records": 0,
    }
    (EV / "p196_corporate_action_attribution_2026-12-01.json").write_text(
        json.dumps(res, indent=1, default=str) + "\n")
    print(json.dumps({"attribution": dict(out),
                      "top_ratios": ratios.most_common(10)}, indent=1))


if __name__ == "__main__":
    main()
