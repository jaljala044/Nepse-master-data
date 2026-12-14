import unittest
from tools.verify_t04_owner_policy_reconciliation import load_and_validate

class T04OwnerPolicyReconciliationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = load_and_validate()

    def test_complete_4967_identity_register_and_dispositions(self):
        s = self.result["summary"]
        self.assertEqual(s["policy_identities"], 4967)
        self.assertEqual(s["dispositions"]["OWNER_APPROVED_FINAL_TURNOVER"], 590)
        self.assertEqual(s["dispositions"]["OWNER_SELECTED_CHUKUL_NO_FURTHER_VERIFICATION"], 1044)
        self.assertEqual(s["dispositions"]["UNRESOLVED_EXISTING_VALUE_RETAINED"], 3319)
        self.assertEqual(s["prior_dispositions"]["records"], 14)

    def test_all_source_artifact_hash_pins_match(self):
        s = self.result["summary"]
        self.assertTrue(s["checks"]["all_four_committed_source_artifact_sha256_pins_match"])
        self.assertTrue(s["checks"]["original_owner_policy_sha256_preserved"])
        self.assertEqual(
            s["owner_policy_register"]["original_sha256"],
            "70fc7a783212078c2d580a49960138c1863832e2c45ad31822fb1e5980452e95",
        )
        self.assertNotEqual(
            s["owner_policy_register"]["original_sha256"],
            s["owner_policy_register"]["committed_projection_sha256"],
        )
        self.assertTrue(s["checks"]["chukul_transaction_counts_and_volumes_are_integral"])

    def test_1044_chukul_owner_selections_match_policy_exactly(self):
        self.assertEqual(len(self.result["overlay"]), 1044)
        self.assertTrue(self.result["summary"]["checks"]["1044_chukul_owner_selections_exact_identity_and_amount"])

    def test_18_approvals_split_into_16_exact_and_2_held_identity_mismatches(self):
        s = self.result["summary"]
        approval = s["november_29_specific_owner_approval"]
        self.assertEqual(len(self.result["approval"]), 18)
        self.assertEqual(approval["exact_composite_key_matches"], 16)
        self.assertEqual(approval["identity_mismatches_held"], 2)
        self.assertEqual(approval["identity_mismatch_rows_applied_to_policy"], 0)
        self.assertTrue(s["checks"]["18_november_29_amounts_match_unique_security_date_rows"])
        self.assertTrue(s["checks"]["identity_mismatch_rows_not_applied"])
        self.assertEqual(
            {row["approval_symbol"] for row in approval["identity_mismatch_details"]},
            {"CSSH", "EPPER"},
        )

    def test_only_exact_key_predecessor_values_are_superseded(self):
        approval = self.result["summary"]["november_29_specific_owner_approval"]
        self.assertGreater(
            float(approval["exact_key_superseded_predecessor_total_npr"]),
            float(approval["exact_key_selected_total_npr"]),
        )
        self.assertGreater(float(approval["held_selected_total_npr"]), 0)
        self.assertGreater(float(approval["held_predecessor_total_npr"]), 0)

    def test_590_corrections_are_exact_and_disjoint_from_chukul_selection(self):
        self.assertEqual(len(self.result["corrections"]), 590)
        self.assertTrue(self.result["summary"]["checks"]["590_owner_approved_exact_identity_and_amount"])

    def test_unresolved_and_prior_dispositions_are_preserved(self):
        self.assertTrue(self.result["summary"]["checks"]["3319_unresolved_retained"])
        self.assertTrue(self.result["summary"]["checks"]["14_prior_dispositions_preserved"])
        self.assertTrue(self.result["summary"]["checks"]["protected_cycl_owner_decision_preserved"])

    def test_zero_certification_and_admission(self):
        self.assertFalse(self.result["summary"]["certification"]["independent_certification_granted"])
        self.assertEqual(self.result["summary"]["certification"]["canonical_admission"], 0)
        self.assertTrue(self.result["summary"]["checks"]["all_records_uncertified_and_unadmitted"])

if __name__ == "__main__":
    unittest.main()
