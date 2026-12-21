"""T04: T+2 intraday scanner integration evaluation.

Consumes ONLY T13 ledger + T17 candles via t14_consumer_fixtures primitives.
For each (date,symbol) VERIFIED_OC session evaluates 5m/15m/30m/60m/SESSION
feature sets and derives a T+2 research setup:
  entry proxy, support/resistance (most recent CONFIRMED swings), FVG zones,
  invalidation, data-quality flags, sequencing restrictions.
BUY eligibility is BLOCKED whenever sequencing-dependent features are
restricted (ambiguous timestamp ties) or the session verdict is a rejection.
No order-book depth is inferred; zones are chart-derived only.

Output: evidence/t23_intraday_scanner_eval.json + per-eval rows.
"""
import json, sys
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/"tools"))
import t14_consumer_fixtures as C  # noqa: E402

EVALS = [
    ("2025-12-01","NABIL"),("2026-02-02","NABIL"),("2026-04-07","NABIL"),
    ("2026-06-10","NABIL"),("2026-08-11","NABIL"),
    ("2025-12-01","ADBL"),("2026-02-02","ADBL"),("2026-04-07","ADBL"),
    ("2026-06-10","ADBL"),("2026-08-11","ADBL"),
]
INTERVALS = ["5m","15m","30m","60m","SESSION"]


def session_eval(date, symbol, source="hf"):
    """Run the full PIT pipeline per interval; return compact eval record."""
    out = {"date": date, "symbol": symbol, "source": source, "intervals": {}}
    led, conf = C.load_ledger()
    ok, why = C.t13_eligible(led, conf, date, symbol, source)
    if not ok:
        out["verdict"] = f"REJECTED_{why}"
        return out
    decision_dt = datetime.fromisoformat(date).replace(hour=18, minute=0,
                                          tzinfo=C.NPT)
    for iv in INTERVALS:
        candles, err = C.load_candles(date, symbol, source, iv)
        rec = {"interval": iv}
        if err:
            rec["status"] = f"REJECTED_{err}"
            out["intervals"][iv] = rec
            continue
        candles = [c for c in candles if c.get("evidence") != "LEGACY_T06"]
        ok2, clean, reason = C.validate_candles(candles)
        if not ok2:
            rec["status"] = f"REJECTED_{reason}"
            out["intervals"][iv] = rec
            continue
        pre = C.filter_before_decision(clean, decision_dt)
        if len(pre) < 3:
            rec["status"] = "REJECTED_INSUFFICIENT_COMPLETED_INTERVALS"
            out["intervals"][iv] = rec
            continue
        ties = None if iv == "SESSION" else C.compute_tie_stats(date, symbol, source)
        feat = C.compute_features(pre, iv, ties)
        # T+2 setup derivation (chart-only, no order-book claims)
        closes = [C.d(c["close"]) for c in pre]
        highs = [C.d(c["high"]) for c in pre]
        lows = [C.d(c["low"]) for c in pre]
        last_close = closes[-1] if closes and closes[-1] is not None else None
        # most recent confirmed swing levels from bos_choch internals:
        # reuse swing detection window=2 fractal over completed candles
        swings_hi, swings_lo = [], []
        n = len(pre)
        for i in range(2, n - 2):
            h, l = highs[i], lows[i]
            if h is None or l is None:
                continue
            if all(h > highs[j] for j in (i-2, i-1, i+1, i+2)):
                swings_hi.append((i+2, h))
            if all(l < lows[j] for j in (i-2, i-1, i+1, i+2)):
                swings_lo.append((i+2, l))
        res = swings_hi[-1][1] if swings_hi else None
        sup = swings_lo[-1][1] if swings_lo else None
        setup = {
            "last_close": str(last_close) if last_close is not None else None,
            "inferred_resistance": str(res) if res is not None else None,
            "inferred_support": str(sup) if sup is not None else None,
            "fvg_zones": feat["fvg"][-3:] if feat["fvg"] else [],
            "t2_entry_zone": None,
            "t2_invalidation": None,
        }
        if last_close is not None and sup is not None and res is not None:
            # T+2 research zone: retest of nearest confirmed swing / FVG
            if last_close > res:
                setup["t2_entry_zone"] = {"type": "BREAKOUT_RETEST",
                                          "low": str(res), "high": str(last_close)}
                setup["t2_invalidation"] = str(sup)
            elif sup < last_close < res:
                setup["t2_entry_zone"] = {"type": "RANGE_RETEST",
                                          "low": str(sup), "high": str(res)}
                setup["t2_invalidation"] = str(sup)
        blocked = bool(feat["sequencing_restricted_features"])
        rec.update({
            "status": "OK",
            "completed_intervals": len(pre),
            "bos_choch": feat["bos_choch"],
            "fvg_count": len(feat["fvg"]),
            "sweeps": feat["sweeps"],
            "volume_confirmation": feat["volume_confirmation"]
                if isinstance(feat["volume_confirmation"], str)
                else len(feat["volume_confirmation"]),
            "ambiguous_intervals": len(feat["ambiguous_intervals"]),
            "sequencing_restricted": feat["sequencing_restricted_features"],
            "t2_setup": setup,
            "buy_eligibility": "BLOCKED_SEQUENCING_RESTRICTED" if blocked
                               else "RESEARCH_ONLY_NO_ADMISSION",
        })
        out["intervals"][iv] = rec
    out["verdict"] = "EVALUATED_RESEARCH_ONLY"
    return out


def main():
    results = [session_eval(d, s) for d, s in EVALS]
    n_ok = sum(1 for r in results if r.get("verdict") == "EVALUATED_RESEARCH_ONLY")
    n_blocked = sum(
        1 for r in results for iv in r.get("intervals", {}).values()
        if iv.get("buy_eligibility") == "BLOCKED_SEQUENCING_RESTRICTED")
    summ = {
        "task": "T23_intraday_scanner_eval",
        "consumer": "t14_consumer_fixtures_v3 + t23 T+2 derivation",
        "consumer_module_sha256": C.sha(ROOT/"tools/t14_consumer_fixtures.py"),
        "producer_module_sha256": C.sha(ROOT/"tools/t17_t13_candles.py"),
        "evaluations": results,
        "sessions_evaluated": n_ok,
        "interval_rows_blocked_by_sequencing": n_blocked,
        "chart_only_caveat": ("inferred S/R and FVG zones are chart-derived; "
                              "no order-book depth is claimed or verified"),
        "status": "INTEGRATION_PASS" if n_ok == len(EVALS) else "PARTIAL",
        "admitted_records": 0,
    }
    (ROOT/"evidence/t23_intraday_scanner_eval.json").write_text(
        json.dumps(summ, indent=1, default=str))
    print(json.dumps({"sessions_evaluated": n_ok, "of": len(EVALS),
                      "blocked_interval_rows": n_blocked,
                      "status": summ["status"]}, indent=1))


if __name__ == "__main__":
    main()
