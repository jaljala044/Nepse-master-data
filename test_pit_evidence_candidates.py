import copy
import unittest
from tools.pit_evidence_candidates import canonical,digest,validate,unresolved_register

class PITCandidatesTests(unittest.TestCase):
    def setUp(self):
        self.source=b"synthetic original record"
        self.row=dict(symbol="TEST",security_id="synthetic",trade_date="2024-01-02",
            release_id="synthetic-release",generation_id="synthetic-generation",
            published_at="2024-01-02T15:01:00+05:45",revision_published_at="2024-01-02T15:01:00+05:45",
            evidence_available_at="2024-01-02T09:17:00Z",retrieved_at="2024-01-02T09:18:00Z",
            revision_kind="ORIGINAL",price_basis="RAW_UNADJUSTED")
        self.manifest=dict(schema="nepse-pit-evidence/1",release_id=self.row["release_id"],generation_id=self.row["generation_id"],
            sessions={"2024-01-02":{"status":"VERIFIED_OPEN","close_at":"2024-01-02T15:00:00+05:45"}},
            records=[dict(key=["TEST","synthetic","2024-01-02"],record_sha256=digest(canonical(self.row)),
                source_sha256=digest(self.source),availability_basis="CONTEMPORANEOUS_CAPTURE_REVIEWED",review_evidence="synthetic fixture")])
        self.cut="2024-01-02T09:18:00Z"
    def run_check(self,bind=True,source=None,expected=None,generation="synthetic-generation"):
        if bind:
            self.manifest["records"][0]["record_sha256"]=digest(canonical(self.row))
        raw=canonical(self.manifest)
        return validate(self.row,self.source if source is None else source,raw,digest(raw) if expected is None else expected,self.cut,"synthetic-release",generation)
    def denied(self,**kw):
        self.assertEqual(self.run_check(**kw)["status"],"RESTRICTED")
    def test_placeholder_identity_fails_closed(self):
        for placeholder in ("unknown", "UNVERIFIED", "null", "N/A", " "):
            with self.subTest(value=placeholder):
                self.row["release_id"] = placeholder
                self.manifest["release_id"] = placeholder
                self.manifest["records"][0]["record_sha256"] = digest(canonical(self.row))
                raw = canonical(self.manifest)
                verdict = validate(self.row, self.source, raw, digest(raw),
                                   self.cut, placeholder, "synthetic-generation")
                self.assertEqual(verdict["status"], "RESTRICTED")

    def test_placeholder_generation_fails_closed(self):
        for placeholder in ("unknown", "UNVERIFIED", "none", "N/A", " "):
            with self.subTest(value=placeholder):
                self.row["generation_id"] = placeholder
                self.manifest["generation_id"] = placeholder
                self.manifest["records"][0]["record_sha256"] = digest(canonical(self.row))
                raw = canonical(self.manifest)
                verdict = validate(self.row, self.source, raw, digest(raw),
                                   self.cut, "synthetic-release", placeholder)
                self.assertEqual(verdict["status"], "RESTRICTED")

    def test_missing_review_attestation_fails_closed(self):
        self.manifest["records"][0]["review_evidence"] = "   "
        self.denied()

    def test_noncanonical_session_day_fails_closed(self):
        self.row["trade_date"] = "20240102"
        self.manifest["records"][0]["key"][2] = "20240102"
        self.denied()

    def test_duplicate_manifest_json_key_fails_closed(self):
        raw = canonical(self.manifest)
        self.manifest["records"][0]["record_sha256"] = digest(canonical(self.row))
        raw = canonical(self.manifest)
        tampered = raw[:-1] + b',"schema":"nepse-pit-evidence/1"}'
        verdict = validate(self.row, self.source, tampered, digest(tampered),
                           self.cut, "synthetic-release", "synthetic-generation")
        self.assertEqual(verdict["status"], "RESTRICTED")

    def test_valid_boundary(self):
        result=self.run_check()
        self.assertEqual(result["status"],"PIT_REVIEW_CANDIDATE")
        self.assertEqual(result["admitted_records"],0)
    def test_future_cutoff(self):
        self.cut="2024-01-02T09:17:59Z"
        self.denied()
    def test_future_trade(self):
        self.cut="2024-01-01T23:00:00Z"
        self.denied()
    def test_naive(self):
        self.row["published_at"]="2024-01-02T15:01:00"
        self.denied()
    def test_unknown_offset(self):
        self.row["published_at"]="2024-01-02T09:16:00-00:00"
        self.denied()
    def test_missing_publication(self):
        del self.row["published_at"]
        self.denied()
    def test_retrieval_not_publication(self):
        self.row["retrieved_at"]="2026-12-05T00:00:00Z"
        self.denied()
    def test_unreviewed_availability(self):
        self.manifest["records"][0]["availability_basis"]="CURRENT_RETRIEVAL"
        self.denied()
    def test_revised(self):
        self.row["revision_kind"]="CORRECTION"
        self.denied()
    def test_revision_date(self):
        self.row["revision_published_at"]="2024-01-02T09:17:00Z"
        self.denied()
    def test_adjusted(self):
        self.row["price_basis"]="ADJUSTED"
        self.denied()
    def test_tamper_record(self):
        self.row["extra"]="tampered"
        self.denied(bind=False)
    def test_tamper_source(self):
        self.denied(source=b"changed")
    def test_tamper_manifest(self):
        self.denied(expected="0"*64)
    def test_cross_generation(self):
        self.denied(generation="other")
    def test_session_closed(self):
        self.manifest["sessions"]["2024-01-02"]["status"]="CLOSED"
        self.denied()
    def test_session_wrong_nepal_date(self):
        self.manifest["sessions"]["2024-01-02"]["close_at"]="2024-01-01T15:00:00Z"
        self.denied()
    def test_preclose(self):
        self.row["published_at"]="2024-01-02T09:14:00Z"
        self.row["revision_published_at"]=self.row["published_at"]
        self.denied()
    def test_duplicate_binding(self):
        self.manifest["records"].append(copy.deepcopy(self.manifest["records"][0]))
        self.denied()
    def test_register(self):
        raw=b"symbol,security_id,trade_date,point_in_time,eligible\nTEST,1,2024-01-02,UNVERIFIED,BLOCKED\n"
        a,s=unresolved_register(raw,digest(raw),1)
        self.assertEqual(s["restricted"],1)
        self.assertEqual(s["register_sha256"],digest(a))
        self.assertEqual((a,s),unresolved_register(raw,digest(raw),1))
        self.assertIn(b"UNKNOWN",a)
    def test_register_rejects_bad_hash(self):
        with self.assertRaises(ValueError): unresolved_register(b"data","0"*64,1)
    def test_register_rejects_eligible(self):
        raw=b"symbol,security_id,trade_date,point_in_time,eligible\nTEST,1,2024-01-02,VERIFIED,ELIGIBLE\n"
        with self.assertRaises(ValueError): unresolved_register(raw,digest(raw),1)
