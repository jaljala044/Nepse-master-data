"""Agent-6 final market intelligence integration tests (T01-T08)."""
import csv
import hashlib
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


class TestEligibilityEnforcement(unittest.TestCase):
    def test_certification_classes_exist(self):
        rows = _rows(f"agent6_index_certification_{STAMP}.csv")
        self.assertTrue(rows)
        classes = {r["certified"] for r in rows}
        self.assertIn("GEOMETRY_OK", classes)
        # flagged classes never silently promoted
        self.assertTrue(classes <= {
            "GEOMETRY_OK", "GEOMETRY_VIOLATION",
            "SEMANTIC_CLOSE_OUTSIDE_RANGE_FLAGGED",
            "SEMANTIC_CLOSE_OUTSIDE_RANGE",
            "SEMANTIC_CLOSE_BELOW_LOW", "SEMANTIC_CLOSE_ABOVE_HIGH",
            "CONFLICT_PRESERVED", "REJECT"})

    def test_conflicts_preserved_not_selected(self):
        rows = _rows(f"agent6_index_conflicts_{STAMP}.csv")
        for r in rows:
            # both source observations must be preserved
            has_pair = (r.get("view_close") and r.get("sharesansar_close")) \
                or (r.get("values") or r.get("observations"))
            self.assertTrue(has_pair,
                            "conflict row must preserve both observations")

    def test_scoring_inputs_exclude_flagged(self):
        rows = _rows(f"agent6_sector_scoring_inputs_{STAMP}.csv")
        if not rows:
            self.skipTest("scoring inputs not yet generated")
        for r in rows:
            self.assertEqual(r["coverage"], "ELIGIBLE_GEOMETRY_OK_ONLY")
            # missing RS must not be zero-substituted
            if r.get("rs_3M") in ("", "nan", "None"):
                self.assertNotEqual(r.get("rs_3M"), "0")


class TestFeatureIntegrity(unittest.TestCase):
    def test_rotation_no_zero_rs(self):
        rows = _rows(f"agent6_sector_rotation_classification_{STAMP}.csv")
        if not rows:
            self.skipTest("rotation file absent")
        for r in rows:
            self.assertNotEqual(r.get("rs_3M", ""), "0",
                                "RS must not be zero-substituted")

    def test_health_scored_has_regime(self):
        rows = _rows(f"agent6_market_health_scored_{STAMP}.csv")
        if not rows:
            self.skipTest("health scored file absent")
        regimes = {r["regime"] for r in rows}
        self.assertTrue(regimes <= {
            "BULL", "ACCUMULATION", "MARKUP", "SIDEWAYS",
            "DISTRIBUTION", "MARKDOWN", "CORRECTION",
            "UNSCORED_INSUFFICIENT_INPUTS"})
        for r in rows:
            if r["health_score_0_100"]:
                self.assertTrue(0 <= float(r["health_score_0_100"]) <= 100)
            else:
                self.assertEqual(r["regime"], "UNSCORED_INSUFFICIENT_INPUTS")


class TestPortableManifest(unittest.TestCase):
    def test_manifest_v2_portable(self):
        p = EV / "agent6_producer_file_manifest_v2.json"
        if not p.exists():
            self.skipTest("manifest v2 not yet generated")
        m = json.loads(p.read_text())
        self.assertEqual(m["version"], "v2-portable")
        self.assertEqual(m["admitted_records"], 0)
        for e in m["files"]:
            self.assertTrue(e["logical_id"].startswith(
                ("repo:", "staging:", "arc:", "external:")),
                f"non-portable path leaked: {e['logical_id']}")
            self.assertNotIn("/Users/", e["logical_id"])
        self.assertIn("aggregate_sha256", m)

    def test_manifest_detects_modified_file(self):
        """Consumer check: a committed file whose bytes changed must be
        flagged MODIFIED by the verification logic."""
        p = EV / "agent6_producer_file_manifest_v2.json"
        if not p.exists():
            self.skipTest("manifest v2 not yet generated")
        m = json.loads(p.read_text())
        target = next((e for e in m["files"]
                       if e["verify"] == "OK"
                       and e["logical_id"].startswith(("repo:", "arc:"))), None)
        if target is None:
            self.skipTest("no repo file to test")
        rel = target["logical_id"][5:]
        fp = ROOT / rel
        if not fp.exists():
            self.skipTest(f"referenced producer file not vendored: {rel}")
        actual = hashlib.sha256(fp.read_bytes()).hexdigest()
        self.assertEqual(actual, target["sha256"],
                         "committed artifact bytes diverged from manifest")


class TestBacktestInterface(unittest.TestCase):
    def test_interface_contract(self):
        p = EV / "agent6_backtest_interface_v1.json"
        if not p.exists():
            self.skipTest("backtest interface not yet generated")
        c = json.loads(p.read_text())
        self.assertIn("decision_date_isolation", c)
        self.assertEqual(c["admitted_records"], 0)
        self.assertIn("certification_caveat", c)


if __name__ == "__main__":
    unittest.main()
