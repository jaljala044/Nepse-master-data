"""Agent-6 market regime & risk intelligence tests."""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
STAMP = "2026-12-01"


def _rows(name):
    p = EV / name
    if not p.exists():
        return []
    return list(csv.DictReader(open(p)))


class TestBreadth(unittest.TestCase):
    def test_breadth_complete(self):
        rows = _rows(f"agent6_breadth_intelligence_{STAMP}.csv")
        self.assertTrue(rows)
        self.assertTrue(all(r["trade_date"] >= "2015-01-01" for r in rows))
        tail = rows[-500:]
        universes = sorted(int(r["universe"]) for r in tail)
        # certified universe grows over time; sparse sessions exist but
        # median mature coverage must be substantial
        self.assertGreaterEqual(universes[len(universes) // 2], 100,
                                "certified universe too small")
        self.assertLessEqual(
            sum(1 for u in universes if u < 50), 25,
            "too many sparse sessions in mature window")
        for r in tail:
            adv, dec = int(r["advancing"]), int(r["declining"])
            self.assertLessEqual(adv + dec + int(r["unchanged"]),
                                 int(r["universe"]))
            for k in ("pct_above20", "pct_above50", "pct_above150",
                      "pct_above200"):
                v = float(r[k])
                self.assertTrue(0 <= v <= 1.0001, f"{k} out of range")

    def test_ad_cum_is_cumulative(self):
        rows = _rows(f"agent6_breadth_intelligence_{STAMP}.csv")
        prev = None
        for r in rows[:50]:
            delta = int(r["advancing"]) - int(r["declining"])
            if prev is not None:
                self.assertAlmostEqual(
                    int(r["ad_cum"]) - prev, delta, delta=1)
            prev = int(r["ad_cum"])


class TestRegimeV2(unittest.TestCase):
    def test_scores_bounded_and_regimes_valid(self):
        rows = _rows(f"agent6_market_regime_v2_{STAMP}.csv")
        self.assertTrue(rows)
        valid = {"BULL", "ACCUMULATION", "MARKUP", "SIDEWAYS",
                 "DISTRIBUTION", "MARKDOWN", "CORRECTION",
                 "UNSCORED_INSUFFICIENT_INPUTS"}
        for r in rows:
            self.assertIn(r["regime_v2"], valid)
            s = r["health_score_0_100"]
            if s:
                self.assertTrue(0 <= float(s) <= 100)
                self.assertGreater(float(r["score_coverage_weight"]), 0)
            else:
                self.assertEqual(r["regime_v2"],
                                 "UNSCORED_INSUFFICIENT_INPUTS")

    def test_no_inferred_labels_verified(self):
        rows = _rows(f"agent6_market_regime_v2_{STAMP}.csv")
        for r in rows:
            self.assertIn(r["methodology"],
                          {"regime_v2.0_descriptive",
                           "regime_v2.1_math_acceptance"})


class TestSectorRotationIntel(unittest.TestCase):
    def test_rotation_eligible_only(self):
        rows = _rows(f"agent6_sector_rotation_intelligence_{STAMP}.csv")
        self.assertTrue(rows)
        self.assertEqual(len(rows), 35412)
        for r in rows[:200]:
            self.assertEqual(r["methodology"], "rotation_intel_v1.0")
            # missing values empty, never zero-filled
            if r["rs_3M"] == "":
                self.assertNotEqual(r["rs_1W"], "0")


class TestRiskDashboard(unittest.TestCase):
    def test_risk_levels_transparent(self):
        rows = _rows(f"agent6_market_risk_dashboard_{STAMP}.csv")
        self.assertTrue(rows)
        for r in rows:
            n = int(r["n_risk_flags"])
            self.assertEqual(len(r["risk_flags"].split("|"))
                             if r["risk_flags"] else 0, n)
            expected = ("SEVERE" if n >= 4 else "HIGH" if n == 3 else
                        "ELEVATED" if n == 2 else
                        "MODERATE" if n == 1 else "LOW")
            self.assertEqual(r["risk_level"], expected)


class TestExposureAndApi(unittest.TestCase):
    def test_exposure_research_only(self):
        rows = _rows(f"agent6_market_exposure_rules_{STAMP}.csv")
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r["activation"],
                             "RESEARCH_RULES_NOT_ACTIVATED")
            self.assertTrue(r["exposure_rule"].endswith(
                "RESEARCH_ONLY") or
                r["exposure_rule"] == "CAPITAL_PRESERVATION")

    def test_api_contract(self):
        c = json.loads((EV / "agent6_market_intelligence_api_v1.json")
                       .read_text())
        self.assertEqual(c["admitted_records"], 0)
        self.assertIn("decision_date_isolation", c)
        self.assertIn("incremental_update", c)

    def test_regime_stability_descriptive(self):
        s = json.loads((EV / f"agent6_regime_stability_{STAMP}.json")
                       .read_text())
        self.assertIn("NOT statistically validated", s["caveat"])
        self.assertEqual(s["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
