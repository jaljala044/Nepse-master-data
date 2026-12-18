"""AGENT 10 — ledger v5 price-basis/provenance rule tests (N27).

Covers the mandatory adversarial cases for the v5 rebind rule:
  - adjusted-only match           -> BASIS_MISMATCH (no rebind)
  - ambiguous multi-source match  -> AMBIGUOUS_MULTI_SOURCE (no rebind)
  - incorrect price-basis metadata-> BASIS_METADATA_MISMATCH /
                                    BASIS_METADATA_MISSING (no rebind)
  - single basis-eligible match   -> REBIND
  - bound artifact already correct-> PRIMARY_VALUE_MATCH
value_hits is stubbed; artifact_basis/declared_basis/classify logic is
real.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import agent10_ledger_v5_provenance as V  # noqa: E402


def _row(basis="unadjusted", field="close"):
    return {"symbol": "TST", "trade_date": "2020-01-02",
            "affected_field": field, "proposed_value": "100",
            "price_basis": basis, "replacement_source_hash": "x",
            "source_row_ref": "", "source_lineage": "T",
            "correction_rationale": ""}


def _p(name):
    return Path("/tmp") / name


class BasisRuleTests(unittest.TestCase):
    def _classify_with(self, row, bound, hits):
        with mock.patch.object(V, "value_hits",
                               return_value=(bound, hits, None)):
            return V.classify(row)

    def test_artifact_basis_classification(self):
        self.assertEqual(
            V.artifact_basis(Path("evidence/merolagani_unadjusted/"
                                  "AHPC_adj1.json"),"close"), "adjusted")
        # adj1 suffix outside the merolagani dir is not an adjusted
        # series marker
        self.assertEqual(V.artifact_basis(_p("x_adj1.json"),"close"),
                         "unadjusted")
        self.assertEqual(
            V.artifact_basis(Path("evidence/merolagani_unadjusted/"
                                  "AHPC_adj0.json"),"close"), "unadjusted")
        self.assertEqual(V.artifact_basis(_p("2016_01_01_floorsheet.csv"),"close"),
                         "unadjusted")
        self.assertEqual(V.artifact_basis(_p("SKBBL.json"),"close"), "unadjusted")

    def test_adjusted_only_match_rejected_for_unadjusted(self):
        row = _row("unadjusted")
        bound = _p("other.json")
        hits = [(Path("evidence/merolagani_unadjusted/T_adj1.json"),
                 "adjusted")]
        action, status, target = self._classify_with(row, bound, hits)
        self.assertEqual((action, status), ("flag", "BASIS_MISMATCH"))
        self.assertIsNone(target)

    def test_adjusted_only_match_rejected_for_adjusted_declared(self):
        # symmetric: declared adjusted, only unadjusted artifact has it
        row = _row("adjusted")
        hits = [(_p("2016_01_01_floorsheet.csv"), "unadjusted")]
        action, status, _ = self._classify_with(row, _p("b.json"), hits)
        self.assertEqual((action, status), ("flag", "BASIS_MISMATCH"))

    def test_ambiguous_multi_source_no_rebind(self):
        row = _row("unadjusted")
        hits = [(_p("a_floorsheet.csv"), "unadjusted"),
                (_p("b_floorsheet.csv"), "unadjusted")]
        action, status, _ = self._classify_with(row, _p("bound.json"), hits)
        self.assertEqual((action, status),
                         ("flag", "AMBIGUOUS_MULTI_SOURCE"))

    def test_incorrect_basis_metadata_on_bound(self):
        # bound artifact evidences value but is adjusted while row
        # declares unadjusted -> flag, never silent-accept
        row = _row("unadjusted")
        bound = Path("evidence/merolagani_unadjusted/T_adj1.json")
        hits = [(bound, "adjusted")]
        action, status, _ = self._classify_with(row, bound, hits)
        self.assertEqual((action, status),
                         ("flag", "BASIS_METADATA_MISMATCH"))

    def test_missing_basis_metadata_flagged(self):
        row = _row("")
        action, status, _ = self._classify_with(row, _p("b.json"), [])
        self.assertEqual((action, status),
                         ("flag", "BASIS_METADATA_MISSING"))

    def test_single_eligible_rebind(self):
        row = _row("unadjusted")
        target = _p("2016_01_01_floorsheet.csv")
        hits = [(target, "unadjusted")]
        action, status, t = self._classify_with(row, _p("bound.json"),
                                              hits)
        self.assertEqual((action, status),
                         ("rebind", "REBIND_SINGLE_SOURCE"))
        self.assertEqual(t, target)

    def test_primary_match_kept(self):
        row = _row("unadjusted")
        bound = _p("2016_01_01_floorsheet.csv")
        hits = [(bound, "unadjusted")]
        action, status, _ = self._classify_with(row, bound, hits)
        self.assertEqual((action, status),
                         ("keep", "PRIMARY_VALUE_MATCH"))

    def test_no_value_anywhere_unverified(self):
        row = _row("unadjusted")
        action, status, _ = self._classify_with(row, _p("bound.json"), [])
        self.assertEqual((action, status), ("flag", "VALUE_UNVERIFIED"))

    def test_volume_is_basis_neutral(self):
        # adj1 carries identical per-date share volume -> unadjusted
        p = Path("evidence/merolagani_unadjusted/AHPC_adj1.json")
        self.assertEqual(V.artifact_basis(p, "volume"), "unadjusted")
        self.assertEqual(V.artifact_basis(p, "turnover"), "unadjusted")
        self.assertEqual(V.artifact_basis(p, "close"), "adjusted")

    def test_adjusted_series_legitimate_when_declared(self):
        row = _row("adjusted")
        target = Path("evidence/merolagani_unadjusted/T_adj1.json")
        hits = [(target, "adjusted")]
        action, status, t = self._classify_with(row, _p("bound.json"),
                                              hits)
        self.assertEqual((action, status),
                         ("rebind", "REBIND_SINGLE_SOURCE"))
        self.assertEqual(t, target)


if __name__ == "__main__":
    unittest.main()
