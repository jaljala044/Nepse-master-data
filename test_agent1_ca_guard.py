"""Synthetic, filesystem-isolated adversarial regression for Agent 1 CA gate."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from tools.agent1_ca_guard import validate_event, record_review


class CorporateActionGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = {}
        self.commit = "a" * 40
        self.docsha = self.put("evidence/notice.pdf", b"synthetic verified PDF bytes")
        self.event = {
            "event_id": "BONUS-001", "security_id": "137",
            "symbol": "GBBL", "action_type": "bonus",
            "unit_verified": True, "approval_status": "VERIFIED_APPROVED",
            "effective_date": "2026-12-04",
            "published_date": "2026-12-01",
            "date_evidence": {
                "verified": True, "date_type": "ex_date",
                "date": "2026-12-04", "path": "evidence/notice.pdf",
                "sha256": self.docsha},
            "input_price_basis": "RAW_UNADJUSTED",
            "target_price_basis": "SHARE_COUNT_ONLY",
            "factor_basis": "share_count_multiplier",
            "factor": "1.10",
            "declared_percent": "10",
            "declared_percent_unit": "percent",
            "evidence": self.ref("evidence/notice.pdf"),
        }
        self.identities = {
            "137": {"symbol": "GBBL", "verified": True,
                    "evidence": None}}
        self._put_attestation("proof/identity.json", {
            "verification_status": "VERIFIED_CANONICAL_IDENTITY",
            "security_id": "137", "symbol": "GBBL"})
        self.identities["137"]["evidence"] = self.ref("proof/identity.json")
        self.refresh_attestations()

    def put(self, path, contents):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(contents)
        digest = hashlib.sha256(contents).hexdigest()
        self.manifest[path] = digest
        return digest

    def _put_attestation(self, path, document):
        self.put(path, json.dumps(document, sort_keys=True).encode())

    def ref(self, path):
        return {"path": path, "sha256": self.manifest[path],
                "source_commit": self.commit}

    def refresh_attestations(self):
        ev = self.event
        base = {"event_id": ev["event_id"], "security_id": ev["security_id"],
                "source_sha256": ev["evidence"]["sha256"]}
        self._put_attestation("proof/approval.json", dict(base,
                              verification_status="VERIFIED_APPROVED"))
        self._put_attestation("proof/units.json", dict(base,
                              verification_status="VERIFIED_ACTION_UNITS",
                              action_type=ev["action_type"],
                              declared_percent=ev.get("declared_percent"),
                              ratio_numerator=ev.get("ratio_numerator"),
                              ratio_denominator=ev.get("ratio_denominator"),
                              ratio_direction=ev.get("ratio_direction")))
        self._put_attestation("proof/date.json", dict(base,
                              verification_status="VERIFIED_EFFECTIVE_DATE",
                              date=ev["effective_date"],
                              date_type=ev["date_evidence"]["date_type"]))
        ev["approval_attestation"] = self.ref("proof/approval.json")
        ev["unit_attestation"] = self.ref("proof/units.json")
        ev["date_attestation"] = self.ref("proof/date.json")

    def errors(self, event=None, **kwargs):
        return validate_event(
            event if event is not None else self.event,
            self.manifest, kwargs.get("root", self.root),
            kwargs.get("identities", self.identities),
            kwargs.get("applied_keys", ()))

    def test_valid_synthetic_bonus_only(self):
        self.assertEqual([], self.errors())

    def test_valid_price_multiplier_inverts_share_factor(self):
        self.event["factor_basis"] = "price_multiplier"
        self.event["target_price_basis"] = "ADJUSTED"
        self.event["factor"] = str(1 / 1.1)
        self.assertEqual([], self.errors())

    def test_tampered_committed_bytes(self):
        (self.root / "evidence/notice.pdf").write_bytes(b"altered")
        self.assertIn("EVIDENCE_BYTES_TAMPERED", self.errors())

    def test_manifest_hash_does_not_match_source(self):
        self.manifest["evidence/notice.pdf"] = "0" * 64
        self.assertIn("SOURCE_MANIFEST_MISMATCH", self.errors())

    def test_metadata_only_without_source_bytes_rejected(self):
        self.assertIn("PHYSICAL_SOURCE_NOT_VERIFIED", self.errors(root=None))

    def test_missing_source_rejected(self):
        (self.root / "evidence/notice.pdf").unlink()
        self.assertIn("EVIDENCE_UNAVAILABLE_OR_OUTSIDE_ROOT", self.errors())

    def test_missing_effective_date_rejected(self):
        self.event["effective_date"] = None
        self.assertIn("MISSING_OR_INVALID_EFFECTIVE_DATE", self.errors())

    def test_invalid_calendar_date_rejected(self):
        self.event["effective_date"] = "2026-02-30"
        self.assertIn("MISSING_OR_INVALID_EFFECTIVE_DATE", self.errors())

    def test_announcement_date_is_not_effective_date(self):
        self.event["date_evidence"]["date_type"] = "announcement_date"
        self.refresh_attestations()
        self.assertIn("EFFECTIVE_DATE_PROVENANCE_UNVERIFIED", self.errors())

    def test_book_closure_is_not_ex_date(self):
        self.event["date_evidence"]["date_type"] = "book_closure"
        self.refresh_attestations()
        self.assertIn("DATE_ATTESTATION_UNVERIFIED", self.errors())

    def test_forged_effective_date_even_with_attested_document_hash(self):
        self.event["effective_date"] = "2026-12-03"
        self.assertIn("DATE_ATTESTATION_UNVERIFIED", self.errors())

    def test_unverified_approval_flag(self):
        self.event["approval_status"] = "DECLARED_UNATTESTED"
        self.assertIn("UNVERIFIED_APPROVAL", self.errors())

    def test_missing_approval_attestation(self):
        self.event.pop("approval_attestation")
        self.assertIn("APPROVAL_ATTESTATION_UNVERIFIED", self.errors())

    def test_identity_symbol_mismatch(self):
        self.event["symbol"] = "OTHER"
        self.assertIn("CANONICAL_SECURITY_ID_NOT_VERIFIED", self.errors())

    def test_unauthenticated_identity_map(self):
        self.identities["137"]["verified"] = False
        self.assertIn("CANONICAL_SECURITY_ID_NOT_VERIFIED", self.errors())

    def test_identity_evidence_tampering(self):
        (self.root / "proof/identity.json").write_text("{}")
        self.assertIn("IDENTITY_EVIDENCE_BYTES_TAMPERED", self.errors())

    def test_already_adjusted_prices_rejected(self):
        self.event["input_price_basis"] = "ADJUSTED"
        self.assertIn("INPUT_PRICE_BASIS_UNSAFE", self.errors())

    def test_unknown_price_basis_rejected(self):
        self.event["input_price_basis"] = "UNKNOWN"
        self.assertIn("INPUT_PRICE_BASIS_UNSAFE", self.errors())

    def test_double_adjustment_rejected(self):
        self.assertIn("DOUBLE_ADJUSTMENT", self.errors(
            applied_keys={("137", "BONUS-001")}))

    def test_bonus_percent_100x_error_rejected(self):
        self.event["factor"] = "11"
        self.assertIn("FACTOR_UNIT_OR_DIRECTION_MISMATCH", self.errors())

    def test_unit_not_verified_rejected(self):
        self.event["unit_verified"] = False
        self.assertIn("UNVERIFIED_UNITS", self.errors())

    def test_invalid_factors_rejected(self):
        for bad in ("NaN", "Infinity", "-1", "0", True):
            with self.subTest(bad=bad):
                self.event["factor"] = bad
                self.assertIn("INVALID_ADJUSTMENT_FACTOR", self.errors())

    def test_wrong_split_factor_rejected(self):
        self.event.update(action_type="stock_split", ratio_numerator="2",
                          ratio_denominator="1", ratio_direction="new_per_old",
                          factor="0.5")
        self.refresh_attestations()
        self.assertIn("FACTOR_UNIT_OR_DIRECTION_MISMATCH", self.errors())

    def test_merger_unknown_direction_rejected(self):
        self.event.update(action_type="merger", ratio_numerator="1",
                          ratio_denominator="10", ratio_direction="unknown",
                          factor="0.1")
        self.refresh_attestations()
        self.assertIn("MERGER_RATIO_DIRECTION_UNVERIFIED", self.errors())

    def test_rights_unknown_direction_rejected(self):
        self.event.update(action_type="rights", ratio_numerator="1",
                          ratio_denominator="2", ratio_direction="existing_per_new",
                          factor="1.5")
        self.refresh_attestations()
        self.assertIn("RIGHTS_RATIO_DIRECTION_UNVERIFIED", self.errors())

    def test_rights_price_adjustment_requires_pricing_terms(self):
        self.event.update(action_type="rights", ratio_numerator="1",
                          ratio_denominator="2", ratio_direction="new_per_existing",
                          factor_basis="price_multiplier", factor="0.6666666667")
        self.refresh_attestations()
        self.assertIn("PRICING_TERMS_NOT_VERIFIED", self.errors())

    def test_merger_price_adjustment_requires_pricing_terms(self):
        self.event.update(action_type="merger", ratio_numerator="1",
                          ratio_denominator="10",
                          ratio_direction="predecessor_to_successor",
                          factor_basis="price_multiplier", factor="10")
        self.refresh_attestations()
        self.assertIn("PRICING_TERMS_NOT_VERIFIED", self.errors())

    def test_unsafe_path_rejected(self):
        self.event["evidence"]["path"] = "../evidence/notice.pdf"
        self.assertIn("SOURCE_MANIFEST_MISMATCH", self.errors())

    def test_publication_after_effective_date_rejected(self):
        self.event["published_date"] = "2026-12-06"
        self.assertIn("PUBLICATION_AFTER_EFFECTIVE_DATE", self.errors())

    def test_missing_event_never_clears_ledger_record(self):
        result = record_review({"security_id": "137", "trade_date": "2026-12-01"},
                               [], complete_inventory=True, manifest=self.manifest,
                               evidence_root=self.root, identities=self.identities)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["admitted_records"], 0)

    def test_incomplete_inventory_never_clears(self):
        result = record_review({"security_id": "137", "trade_date": "2026-12-01"},
                               [self.event], manifest=self.manifest,
                               evidence_root=self.root, identities=self.identities)
        self.assertEqual(result["status"], "BLOCKED")

    def test_valid_event_only_promotes_to_review_not_certification(self):
        result = record_review({"security_id": "137", "trade_date": "2026-12-01"},
                               [self.event], complete_inventory=True,
                               manifest=self.manifest, evidence_root=self.root,
                               identities=self.identities)
        self.assertEqual(result["status"], "FACTUAL_CLEARANCE_REVIEW_ONLY")
        self.assertEqual(result["affected_event_ids"], ["BONUS-001"])
        self.assertEqual(result["admitted_records"], 0)
        self.assertFalse(result["eligible"])

    def test_valid_plus_unverified_same_security_stays_blocked(self):
        record = {"security_id": "137", "trade_date": "2026-12-01"}
        other = copy.deepcopy(self.event)
        other["event_id"] = "BONUS-UNVERIFIED"
        other["effective_date"] = "2026-12-05"
        # The second event reuses the first event's evidence/attestations;
        # its record identity and date are therefore not authenticated.
        result = record_review(record, [self.event, other],
                               complete_inventory=True, manifest=self.manifest,
                               evidence_root=self.root, identities=self.identities)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["reason"], "UNVERIFIED_RELEVANT_EVENT_IN_COHORT")
        self.assertEqual(result["affected_event_ids"], [])
        self.assertEqual(result["admitted_records"], 0)

    def test_unverified_event_before_valid_event_stays_blocked(self):
        record = {"security_id": "137", "trade_date": "2026-12-01"}
        other = copy.deepcopy(self.event)
        other["event_id"] = "BONUS-UNVERIFIED"
        other["approval_status"] = "PENDING"
        result = record_review(record, [other, self.event],
                               complete_inventory=True, manifest=self.manifest,
                               evidence_root=self.root, identities=self.identities)
        self.assertEqual(result["reason"], "UNVERIFIED_RELEVANT_EVENT_IN_COHORT")
        self.assertFalse(result["eligible"])

    def test_unattributable_event_cannot_clear_another_valid_event(self):
        record = {"security_id": "137", "trade_date": "2026-12-01"}
        for bad in (None, {"event_id": "MISSING-SID"}):
            with self.subTest(bad=bad):
                result = record_review(record, [self.event, bad],
                                       complete_inventory=True, manifest=self.manifest,
                                       evidence_root=self.root, identities=self.identities)
                self.assertEqual(result["reason"], "UNATTRIBUTABLE_EVENT_IN_COHORT")
                self.assertEqual(result["affected_event_ids"], [])

    def test_unrelated_invalid_event_does_not_generate_candidate(self):
        record = {"security_id": "137", "trade_date": "2026-12-01"}
        other = copy.deepcopy(self.event)
        other["event_id"] = "BONUS-UNRELATED-PENDING"
        other["security_id"] = "999"
        other["approval_status"] = "PENDING"
        result = record_review(record, [self.event, other],
                               complete_inventory=True, manifest=self.manifest,
                               evidence_root=self.root, identities=self.identities)
        self.assertEqual(result["status"], "FACTUAL_CLEARANCE_REVIEW_ONLY")
        self.assertEqual(result["affected_event_ids"], ["BONUS-001"])
        self.assertEqual(result["admitted_records"], 0)
        self.assertFalse(result["eligible"])

    def test_event_for_unrelated_security_never_applies(self):
        result = record_review({"security_id": "999", "trade_date": "2026-12-01"},
                               [self.event], complete_inventory=True,
                               manifest=self.manifest, evidence_root=self.root,
                               identities=self.identities)
        self.assertEqual(result["status"], "BLOCKED")

    def test_invalid_event_does_not_get_into_record_review(self):
        self.event["effective_date"] = "2026-12-03"
        result = record_review({"security_id": "137", "trade_date": "2026-12-01"},
                               [self.event], complete_inventory=True,
                               manifest=self.manifest, evidence_root=self.root,
                               identities=self.identities)
        self.assertEqual(result["status"], "BLOCKED")


    def test_merger_without_verified_successor_stays_blocked(self):
        self.event.update(action_type="merger", ratio_numerator="1",
                          ratio_denominator="10",
                          ratio_direction="predecessor_to_successor",
                          factor="0.1", predecessor_security_id="137",
                          successor_security_id="999")
        self.refresh_attestations()
        self.assertIn("MERGER_SUCCESSOR_IDENTITY_UNVERIFIED", self.errors())

    def test_merger_with_both_pinned_identities_can_pass_synthetic_gate(self):
        self.event.update(action_type="merger", ratio_numerator="1",
                          ratio_denominator="10",
                          ratio_direction="predecessor_to_successor",
                          factor="0.1", predecessor_security_id="137",
                          successor_security_id="999")
        self._put_attestation("proof/identity.json", {
            "verification_status": "VERIFIED_CANONICAL_IDENTITY",
            "security_id": "137", "symbol": "GBBL",
            "verified_successor_security_id": "999"})
        self.identities["137"]["evidence"] = self.ref("proof/identity.json")
        self._put_attestation("proof/successor.json", {
            "verification_status": "VERIFIED_CANONICAL_IDENTITY",
            "security_id": "999", "symbol": "GBBL2"})
        self.identities["999"] = {
            "symbol": "GBBL2", "verified": True,
            "evidence": self.ref("proof/successor.json")}
        self.refresh_attestations()
        self.assertEqual([], self.errors())

    def test_malformed_date_provenance_returns_errors_not_exception(self):
        self.event["date_evidence"] = "claimed effective date"
        codes = self.errors()
        self.assertIn("EFFECTIVE_DATE_PROVENANCE_UNVERIFIED", codes)

    def test_malformed_evidence_reference_returns_errors_not_exception(self):
        self.event["evidence"] = ["this", "is", "not", "evidence"]
        codes = self.errors()
        self.assertIn("MISSING_IMMUTABLE_EVIDENCE", codes)

    def test_malformed_event_returns_reason(self):
        self.assertEqual(self.errors(event=None), self.errors())
        self.assertEqual(["MALFORMED_EVENT"], self.errors(event="malformed"))

    def test_directory_symlink_chain_is_rejected(self):
        (self.root / "evidence/link").symlink_to(self.root / "evidence",
                                                  target_is_directory=True)
        self.manifest["evidence/link/notice.pdf"] = self.docsha
        self.event["evidence"]["path"] = "evidence/link/notice.pdf"
        self.event["date_evidence"]["path"] = "evidence/link/notice.pdf"
        self.assertIn("EVIDENCE_SYMLINK_REJECTED", self.errors())

    def test_unreasonable_but_finite_factor_is_rejected(self):
        self.event["factor"] = "1e100"
        self.assertIn("INVALID_ADJUSTMENT_FACTOR", self.errors())

    def test_malformed_event_collection_cannot_clear_records(self):
        result = record_review({"security_id": "137", "trade_date": "2026-12-01"},
                               None, complete_inventory=True,
                               manifest=self.manifest, evidence_root=self.root,
                               identities=self.identities)
        self.assertEqual(result["status"], "BLOCKED")


    def test_duplicate_event_in_cohort_does_not_duplicate_clearance(self):
        record = {"security_id": "137", "trade_date": "2026-12-01"}
        result = record_review(record, [self.event, copy.deepcopy(self.event)],
                               complete_inventory=True, manifest=self.manifest,
                               evidence_root=self.root, identities=self.identities)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["reason"], "DUPLICATE_EVENT_IN_COHORT")

    def test_inventory_flag_cannot_be_truthy_string(self):
        result = record_review({"security_id": "137", "trade_date": "2026-12-01"},
                               [self.event], complete_inventory="true",
                               manifest=self.manifest, evidence_root=self.root,
                               identities=self.identities)
        self.assertEqual(result["status"], "BLOCKED")


    def test_price_cannot_use_share_count_multiplier(self):
        self.event["target_price_basis"] = "ADJUSTED"
        self.assertIn("PRICE_SHARE_BASIS_MISMATCH", self.errors())

    def test_share_count_cannot_claim_price_multiplier(self):
        self.event["factor_basis"] = "price_multiplier"
        self.event["factor"] = str(1 / 1.1)
        self.assertIn("PRICE_SHARE_BASIS_MISMATCH", self.errors())

if __name__ == "__main__":
    unittest.main()
