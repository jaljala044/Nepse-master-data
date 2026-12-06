import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from tools.pit_evidence_candidates import canonical, digest
from tools.pit_trusted_manifest import authenticate

class TrustedManifestTests(unittest.TestCase):
    def setUp(self):
        self.doc = b"synthetic document only"
        self.row = dict(symbol="TEST", security_id="1", trade_date="2024-01-02",
            release_id="r", generation_id="g", price_basis="RAW_UNADJUSTED",
            published_at="2024-01-02T09:16:00Z", revision_published_at="2024-01-02T09:16:00Z",
            evidence_available_at="2024-01-02T09:17:00Z", retrieved_at="2024-01-02T09:18:00Z")
        self.m = dict(schema="nepse-pit-producer/1", producer="producer-A", source_identity="exchange-B",
            source_commit="a"*40, document_sha256=digest(self.doc), record_sha256=digest(canonical(self.row)),
            key=["TEST","1","2024-01-02"], release_id="r", generation_id="g", extracted_fields=dict(self.row))
        self.review = dict(schema="nepse-pit-attestation/1", reviewer="reviewer-C",
            decision="VERIFIED_SOURCE_EXTRACTION", reviewed_at="2024-01-03T00:00:00Z")
        self.bind()
    def bind(self):
        self.mb = canonical(self.m)
        self.review["manifest_sha256"] = digest(self.mb)
        self.rb = canonical(self.review)
        self.registry = canonical(dict(schema="nepse-pit-trust-registry/1", approved_pairs=[
            dict(manifest_sha256=digest(self.mb), review_sha256=digest(self.rb),
                 producer=self.m["producer"], reviewer=self.review["reviewer"], source_identity=self.m["source_identity"], valid_from="2024-01-01T00:00:00Z", valid_until="2025-01-01T00:00:00Z")]))
        self.pin = digest(self.registry)
    def check(self, cutoff="2024-01-02T09:18:00Z"):
        with patch("tools.pit_trusted_manifest.datetime") as clock:
            clock.now.return_value = datetime(2024, 1, 4, tzinfo=timezone.utc)
            return authenticate(self.mb,self.rb,self.doc,self.row,self.registry,self.pin,cutoff)
    def test_valid_review_only(self):
        result=self.check()
        self.assertEqual(result["status"],"AUTHENTICATED_REVIEW_ONLY")
        self.assertEqual(result["admitted_records"],0)
    def test_forged_manifest(self):
        self.m["source_commit"]="b"*40
        self.mb=canonical(self.m)
        self.assertEqual(self.check()["reason"],"untrusted_attestation_pair")
    def test_forged_registry(self):
        self.registry=canonical({"schema":"nepse-pit-trust-registry/1","approved_pairs":[]})
        self.assertEqual(self.check()["reason"],"manifest_digest_mismatch")
    def test_self_review_rebound(self):
        self.review["reviewer"]="PRODUCER-A"
        self.bind()
        self.assertEqual(self.check()["reason"],"self_attestation")
    def test_document_substitution(self):
        self.doc=b"substituted"
        self.assertEqual(self.check()["reason"],"document_digest")
    def test_record_substitution(self):
        self.row["symbol"]="OTHER"
        self.assertEqual(self.check()["reason"],"record_binding")
    def test_future_retrieval(self):
        self.assertEqual(self.check("2024-01-02T09:17:59Z")["reason"],"chronology")
    def test_rebound_adjustment(self):
        self.row["price_basis"]="ADJUSTED"
        self.m["record_sha256"]=digest(canonical(self.row))
        self.m["extracted_fields"]=dict(self.row)
        self.bind()
        self.assertEqual(self.check()["reason"],"adjusted_price")

    def test_missing_registry(self):
        self.registry = None
        self.assertEqual(self.check()["reason"], "missing_trust_registry")

    def test_unsigned_unpinned_review(self):
        self.rb = b""
        self.assertEqual(self.check()["reason"], "untrusted_attestation_pair")

    def test_expired_reviewer(self):
        import json
        registry = json.loads(self.registry)
        registry["approved_pairs"][0]["valid_until"] = "2024-01-04T00:00:00Z"
        self.registry = canonical(registry)
        self.pin = digest(self.registry)
        self.assertEqual(self.check()["reason"], "review_authorization_expired_or_not_yet_valid")

    def test_unauthorized_reviewer(self):
        import json
        registry = json.loads(self.registry)
        registry["approved_pairs"][0]["reviewer"] = "different-authority"
        self.registry = canonical(registry)
        self.pin = digest(self.registry)
        self.assertEqual(self.check()["reason"], "unauthorized_identity")

    def test_generation_substitution(self):
        self.row["generation_id"] = "other-generation"
        self.m["record_sha256"] = digest(canonical(self.row))
        self.m["extracted_fields"] = dict(self.row)
        self.bind()
        self.assertEqual(self.check()["reason"], "generation_binding")

    def test_revision_after_availability(self):
        self.row["revision_published_at"] = "2024-01-02T09:17:30Z"
        self.m["record_sha256"] = digest(canonical(self.row))
        self.m["extracted_fields"] = dict(self.row)
        self.bind()
        self.assertEqual(self.check()["reason"], "chronology")

    def test_caller_clock_override_rejected(self):
        with self.assertRaises(TypeError):
            authenticate(self.mb,self.rb,self.doc,self.row,self.registry,self.pin,
                         "2024-01-02T09:18:00Z", authorization_at="2024-01-04T00:00:00Z")

    def test_future_cutoff_relative_to_server(self):
        self.assertEqual(self.check("2024-01-05T00:00:00Z")["reason"], "future_cutoff")
