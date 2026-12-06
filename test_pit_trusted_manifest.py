import unittest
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
                 producer=self.m["producer"], reviewer=self.review["reviewer"], source_identity=self.m["source_identity"])]))
        self.pin = digest(self.registry)
    def check(self, cutoff="2024-01-02T09:18:00Z"):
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
