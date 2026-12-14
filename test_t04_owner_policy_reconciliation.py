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
        self.assertTrue(s["checks"]["all_four_source_artifact_sha256_pins_match"])
        self.assertTrue(s["checks"]["chukul_transaction_counts_and_volumes_are_integral"])

    def test_1044_chukul_owner_selections_match_policy_exactly(self):
        self.assertEqual(len(self.result["overlay"]), 1044)
        self.assertTrue(self.result["summary"]["checks"]["1044_chukul_owner_selections_exact_identity_and_amount"])

    def test_18_november_29_approvals_are_subset_not_additional(self):
        self.assertEqual(len(self.result["approval"]), 18)
        self.assertTrue(self.result["summary"]["checks"]["18_november_29_approvals_are_subset_not_additional_keys"])
        self.assertTrue(self.result["summary"]["checks"]["18_november_29_chukul_amounts_match_existing_1044_overlay"])

    def test_all_18_predecessor_values_are_superseded(self):
        self.assertEqual(self.result["summary"]["november_29_specific_owner_approval"]["difference_npr"], "2523963.90")
        self.assertTrue(self.result["summary"]["checks"]["18_predecessor_amounts_superseded"])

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
