"""P196 — corporate-action attribution for OHLC-price divergences.

This corrected version includes the verified event_date field and uses safe
literal parsing. Proximity is not causal attribution; no factors are admitted.
"""
import ast
import csv
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / "evidence"


def load_ca():
    events = defaultdict(list)
    for p in sorted((ROOT / "verified/corporate_actions").glob("*.csv")):
        with p.open(newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                sym = (r.get("symbol") or "").strip()
                if not sym:
                    continue
                for dk in ("event_date", "ex_date", "effective_date", "record_date",
                           "date", "action_date"):
                    d = (r.get(dk) or "").strip()
                    if d:
                        events[sym].append({
                            "date": d[:10],
                            "type": r.get("event_type") or r.get("action_type") or
                                    r.get("type") or "",
                            "file": p.name,
                            "source": r.get("source") or "",
                            "notes": r.get("notes") or "",
                        })
                        break
    return events


def parse_ohlc(raw):
    if not raw:
        return None
    value = ast.literal_eval(raw)
    if not isinstance(value, (tuple, list)) or len(value) < 5:
        raise ValueError(f"unexpected OHLCV literal: {raw!r}")
    return value


def ratio_test(z, c):
    """Check Chukul/Zeuton close ratio; this is descriptive, not an adjustment."""
    try:
        zc, cc = float(z[3]), float(c[3])
        if zc and cc:
            return round(cc / zc, 4)
    except (TypeError, ValueError, IndexError, ZeroDivisionError):
        pass
    return None


def main():
    with (EV / "p184_ohlcv_divergence_register_2026-12-01.csv").open(
        newline="", encoding="utf-8-sig"
    ) as f:
        reg = list(csv.DictReader(f))
    ca = load_ca()
    price_rows = [r for r in reg if r["class"] in
                  ("ohl_price_discrepancy", "price_and_volume_discrepancy")]
    out = Counter()
    ratios = Counter()
    explained_samples = []
    for r in price_rows:
        sym, d = r["symbol"], r["date"]
        current = date.fromisoformat(d)
        evs = [e for e in ca.get(sym, [])
               if abs((current - date.fromisoformat(e["date"])).days) <= 10]
        if evs:
            out["near_corporate_action"] += 1
            if len(explained_samples) < 100:
                explained_samples.append({
                    "symbol": sym, "date": d, "events": evs[:3],
                    "ratio": ratio_test(parse_ohlc(r["zeuton"]), parse_ohlc(r["chukul"])),
                })
        else:
            out["no_nearby_ca"] += 1
        rt = ratio_test(parse_ohlc(r["zeuton"]), parse_ohlc(r["chukul"]))
        if rt is not None:
            ratios[rt] += 1
    res = {
        "task": "P196", "generated": "2026-12-07",
        "price_discrepancy_rows": len(price_rows),
        "attribution": dict(out),
        "top_price_ratios": ratios.most_common(20),
        "ca_events_loaded_symbols": len(ca),
        "ca_events_loaded": sum(len(v) for v in ca.values()),
        "loaded_event_dates": {k: [e["date"] for e in v] for k, v in sorted(ca.items())},
        "samples": explained_samples[:30],
        "note": "HOLD — event_date now loaded; proximity is not causal attribution. "
                "No adjustment factors computed or admitted.",
        "admitted_records": 0,
        "adjustment_factors_admitted": 0,
    }
    out_path = EV / "p196_corporate_action_attribution_2026-12-07.json"
    out_path.write_text(json.dumps(res, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"attribution": dict(out), "ca_events_loaded_symbols": len(ca),
                      "ca_events_loaded": sum(len(v) for v in ca.values()),
                      "top_ratios": ratios.most_common(10)}, indent=2))


if __name__ == "__main__":
    main()
