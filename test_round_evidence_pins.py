"""Regression pins for round-4..14 evidence artifacts."""
import csv
import json
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"


def _json(name):
    return json.loads((EV / name).read_text())


class TripleSourceDivergenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = _json("exception_triple_source_divergence_2026-11-29.json")

    def test_verdict_counts(self):
        self.assertEqual(self.d["keys"], 1329)
        v = self.d["verdicts"]
        self.assertEqual(v["ALL_AGREE_HL"], 794)
        self.assertEqual(v["LEDGER_ARCHIVE_AGREE_HL"], 283)
        self.assertEqual(v["LEDGER_ANOMALY"], 21)
        self.assertEqual(v["ALL_DIFFER"], 6)
        self.assertEqual(v["LEDGER_ONLY"], 174)
        self.assertEqual(sum(v.values()), 1329)
        self.assertEqual(self.d["admitted_records"], 0)


class NonSessionAuditTest(unittest.TestCase):
    def test_phantom_quantities(self):
        d = _json("non_session_candidate_audit_2026-11-29.json")
        nv = d["non_verified_open_rows"]
        self.assertEqual(nv["sharesansar_history|NOT_IN_CALENDAR"], 55338)
        self.assertEqual(nv["sharesansar_history|VERIFIED_CLOSED"], 24092)
        self.assertEqual(nv["chukul_history|NOT_IN_CALENDAR"], 614)
        self.assertEqual(nv["chukul_history|VERIFIED_EXCEPTIONAL_OPEN"], 121)
        self.assertEqual(
            d["sharesansar_phantom_detail"]["rows_on_non_session_dates"],
            79430)


class DebutAdjudicationTest(unittest.TestCase):
    def test_counts(self):
        d = _json("sweep_v2_debut_adjudication_2026-11-29.json")
        self.assertEqual(d["n_symbols"], 77)
        self.assertEqual(d["multi_archive_candidates"], 26)
        self.assertEqual(d["two_archive_candidates"], 50)


class AtoRepairCandidatesTest(unittest.TestCase):
    def test_keys(self):
        d = _json("ato_repair_candidates_chukul_2026-11-29.json")
        self.assertEqual(d["keys"], 565)
        self.assertEqual(d["missing_chukul_rows"], 0)


class Final72ResolutionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (EV / "final_72_resolution_2026-11-29" /
              "final_72_resolution.csv").open() as f:
            cls.rows = list(csv.DictReader(f))

    def test_status_counts_and_zero_admission(self):
        c = Counter(r["final_status"] for r in self.rows)
        self.assertEqual(len(self.rows), 72)
        self.assertEqual(c["VERIFIED_OHLCV_UNADJUSTED"], 58)
        self.assertEqual(c["VERIFIED_HLC_UNADJUSTED"], 3)
        self.assertEqual(c["UNRESOLVED_SINGLE_SOURCE"], 4)
        self.assertEqual(c["UNRESOLVED_FLOORSHEET_ONLY"], 3)
        self.assertEqual(c["OUT_OF_SCOPE_PRE2012"], 2)
        self.assertEqual(c["REJECTED_NON_SESSION_ARTIFACT"], 1)
        self.assertEqual(c["UNRESOLVED_NO_VALID_SOURCE"], 1)
        self.assertTrue(all(r["admitted_records"] == "0" for r in self.rows))


class Revalidated1257Test(unittest.TestCase):
    def test_counts(self):
        with (EV / "final_72_resolution_2026-11-29" /
              "revalidated_1257_records.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 1257)
        c = Counter(r.get("revalidation_status", r.get("status", ""))
                    for r in rows)
        self.assertEqual(c.get("REVALIDATED_PASS_FIELD_LEVEL"), 1025)


class RepeatUnresolvedNonfloorTest(unittest.TestCase):
    def test_disposition(self):
        d = _json("repeat_unresolved_nonfloor_disposition_2026-11-29.json")
        self.assertEqual(d["pairs"], 370)
        self.assertEqual(d["pairs_touching_admitted_tier_a"], [])
        self.assertEqual(d["admitted_records"], 0)
        with (EV / "repeat_unresolved_nonfloor_disposition_2026-11-29.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 370)
        self.assertTrue(all(r["disposition"] == "NON_FLOOR_INSTRUMENT_CARRY_FORWARD"
                            for r in rows))


class SapdblPrimaryExecutionTest(unittest.TestCase):
    def test_verdict_and_counts(self):
        d = _json("sapdbl_primary_execution_verification_2026-11-29.json")
        self.assertEqual(d["verdict"], "PRIMARY_EXECUTION_VERIFIED")
        self.assertEqual(d["security_id"], "2860")
        tape = d["floorsheet_contract_tape"]["per_date"]
        self.assertEqual(tape["2019-10-01"]["contracts"], 12)
        self.assertEqual(tape["2019-10-01"]["volume"], 273)
        self.assertEqual(tape["2019-09-30"]["contracts"], 0)
        self.assertEqual(d["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
