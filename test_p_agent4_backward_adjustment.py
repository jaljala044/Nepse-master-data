import unittest

from tools.p_agent4_backward_adjustment import backward_adjust, verified_events
from tools.p_agent4_adjustment_engine import detect_collisions, load_events


def ev(sym, etype, edate, **kw):
    base = {"symbol": sym, "event_type": etype, "event_date": edate,
            "quantity_ratio": kw.get("ratio"),
            "subscription_price_npr": kw.get("sub"),
            "reference_price_npr": kw.get("ref"),
            "announced_date": "", "source": "test", "notes": ""}
    from tools.p_agent4_adjustment_engine import compute_factor
    f, reason = compute_factor(base)
    return {**base, "factor": f, "decision": reason}


def bar(sym, d, c):
    return {"symbol": sym, "trade_date": d, "open": c, "high": c,
            "low": c, "close": c}


class BackwardAdjustTest(unittest.TestCase):
    def test_bonus_adjusts_pre_event_bars_only(self):
        # 10% bonus on 2025-01-05 -> factor 1/1.1 = 0.9090...
        e = [ev("AAA", "BONUS", "2025-01-05", ratio=0.10)]
        rows = [bar("AAA", "2024-12-31", 110.0), bar("AAA", "2025-01-06", 100.0)]
        out, rep = backward_adjust(rows, e)
        self.assertAlmostEqual(float(out[0]["close"]), 100.0, places=3)
        self.assertEqual(float(out[1]["close"]), 100.0)  # on/after ex-date: raw
        self.assertEqual(float(out[0]["close_raw"]), 110.0)
        self.assertIn("BONUS@2025-01-05", out[0]["adjustment_events"])

    def test_rights_factor(self):
        e = [ev("BBB", "RIGHTS", "2025-02-27", ratio=1.0, sub=100.0, ref=150.0)]
        rows = [bar("BBB", "2025-01-01", 200.0)]
        out, _ = backward_adjust(rows, e)
        # f=(150+1*100)/(150*2)=250/300=0.8333 -> 200*0.8333=166.67
        self.assertAlmostEqual(float(out[0]["close"]), 166.6667, places=3)

    def test_split_and_consolidation(self):
        sp = [ev("CCC", "SPLIT", "2024-06-01", ratio=5.0)]  # 1:5 -> 0.2
        co = [ev("DDD", "CONSOLIDATION", "2024-06-01", ratio=5.0)]  # -> 5.0
        rows = [bar("CCC", "2024-05-31", 500.0), bar("DDD", "2024-05-31", 10.0)]
        out, _ = backward_adjust(rows, sp + co)
        self.assertAlmostEqual(float(out[0]["close"]), 100.0, places=2)
        self.assertAlmostEqual(float(out[1]["close"]), 50.0, places=2)

    def test_multiple_events_cumulative(self):
        e = [ev("EEE", "BONUS", "2024-01-01", ratio=0.10),
             ev("EEE", "BONUS", "2025-01-01", ratio=0.20)]
        rows = [bar("EEE", "2023-12-31", 121.0), bar("EEE", "2024-06-01", 110.0)]
        out, _ = backward_adjust(rows, e)
        f1 = 1 / 1.1
        f2 = 1 / 1.2
        self.assertAlmostEqual(float(out[0]["close"]), 121 * f1 * f2, places=2)
        self.assertAlmostEqual(float(out[1]["close"]), 110 * f2, places=2)

    def test_as_of_leakage_guard(self):
        e = [ev("FFF", "BONUS", "2025-06-01", ratio=0.10)]
        rows = [bar("FFF", "2025-01-01", 100.0)]
        out_full, rep_full = backward_adjust(rows, e, as_of=None)
        out_past, rep_past = backward_adjust(rows, e, as_of="2025-01-01")
        self.assertNotEqual(out_full[0].get("close"), out_past[0].get("close"))
        self.assertEqual(rep_past["events_excluded_future"],
                         [("FFF", "2025-06-01", "BONUS")])
        self.assertEqual(float(out_past[0]["close"]), 100.0)

    def test_missing_data_and_held_events(self):
        bad = ev("GGG", "BONUS", "", ratio=0.10)  # no date -> HOLD
        rows = [bar("GGG", "2024-01-01", 50.0),
                {"symbol": "GGG", "trade_date": "", "close": "50"}]
        out, rep = backward_adjust(rows, [bad])
        self.assertEqual(rep["rows_adjusted"], 0)
        self.assertEqual(len(rep["events_held"]), 1)
        self.assertNotIn("close_raw", out[1])

    def test_raw_never_mutated(self):
        e = [ev("HHH", "BONUS", "2025-01-01", ratio=0.10)]
        rows = [bar("HHH", "2024-01-01", 100.0)]
        out, _ = backward_adjust(rows, e)
        self.assertEqual(float(rows[0]["close"]), 100.0)  # input untouched
        self.assertIn("close_raw", out[0])


class EngineLoadTest(unittest.TestCase):
    def test_curated_events_load_and_collisions(self):
        evs = detect_collisions(load_events())
        self.assertTrue(evs)
        usable, held = verified_events(evs)
        self.assertTrue(all(e["factor"] is not None for e in usable))
        self.assertTrue(all(e["factor"] is None for e in held))


if __name__ == "__main__":
    unittest.main()
