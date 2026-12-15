import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from tools.verify_t04_owner_policy_reconciliation import EVIDENCE, ORIGINAL_APPROVAL_SHA256, load_and_validate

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

    def test_18_original_approvals_match_exact_composite_keys(self):
        s = self.result["summary"]
        approval = s["november_29_specific_owner_approval"]
        self.assertEqual(len(self.result["approval"]), 18)
        self.assertEqual(approval["exact_composite_key_matches"], 18)
        self.assertEqual(approval["identity_mismatches_held"], 0)
        self.assertEqual(approval["identity_mismatch_rows_applied_to_policy"], 0)
        self.assertEqual(approval["identity_mismatch_details"], [])
        self.assertTrue(s["checks"]["18_november_29_amounts_match_unique_security_date_rows"])
        self.assertTrue(s["checks"]["18_november_29_approvals_match_exact_composite_keys"])
        self.assertTrue(s["checks"]["identity_mismatch_rows_not_applied"])
        self.assertIn(("SSHL", "2907", "2023-11-29"), self.result["approval"])
        self.assertIn(("UPPER", "2792", "2023-11-29"), self.result["approval"])
        self.assertIn("zeuton_daily=3488.0/878127.0",
                      self.result["approval"][("SJCL", "2842", "2023-11-29")]["chukul_source_evidence"])

    def test_all_18_predecessor_values_are_superseded(self):
        approval = self.result["summary"]["november_29_specific_owner_approval"]
        self.assertEqual(approval["exact_key_selected_total_npr"], "82215918.70")
        self.assertEqual(approval["exact_key_superseded_predecessor_total_npr"], "84739882.60")
        self.assertEqual(approval["exact_key_difference_npr"], "2523963.90")
        self.assertEqual(approval["held_selected_total_npr"], "0.00")
        self.assertEqual(approval["held_predecessor_total_npr"], "0.00")

    def test_corrupted_approval_and_redefined_hash_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            for filename in (
                "owner_policy_register_4967.csv", "owner_selected_chukul_overlay_1044.csv",
                "chukul_2023_11_29_owner_approval_18.csv", "owner_approved_floorsheet.csv",
                "owner_policy_source_manifest.json",
            ):
                shutil.copy2(EVIDENCE / filename, target / filename)
            approval_path = target / "chukul_2023_11_29_owner_approval_18.csv"
            original = approval_path.read_bytes()
            self.assertEqual(hashlib.sha256(original).hexdigest(), ORIGINAL_APPROVAL_SHA256)
            corrupted = (original.replace(b"\nSSHL,2907,", b"\nCSSH,2907,")
                         .replace(b"\nUPPER,2792,", b"\nEPPER,2792,")
                         .replace(b"zeuton_daily=3488.0/878127.0", b"zeuton_daily=3488.0/8731087.0"))
            approval_path.write_bytes(corrupted)
            with self.assertRaisesRegex(ValueError, "approval SHA-256"):
                load_and_validate(target)
            manifest_path = target / "owner_policy_source_manifest.json"
            manifest = json.loads(manifest_path.read_bytes())
            manifest["source_artifacts"]["november_29_owner_approval_original_sha256"] = hashlib.sha256(corrupted).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Original November 29 approval digest"):
                load_and_validate(target)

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
