import copy
import unittest
from tools.pit_evidence_candidates import canonical,digest
from tools.pit_revision_chain import select

class RevisionChainTests(unittest.TestCase):
    def setUp(self):
        self.key=["TEST","1","2024-01-02"]
        self.artifacts={}
        self.versions=[]
        self.m={"schema":"nepse-pit-revision-chain/1","release_id":"r","generation_id":"g","sessions":{"2024-01-02":{"status":"VERIFIED_OPEN","close_at":"2024-01-02T15:00:00+05:45"}},"chains":[{"key":self.key,"versions":self.versions}]}
        self.add("ORIGINAL","2024-01-02T09:16:00Z","2024-01-02T09:17:00Z",100)
        self.add("CORRECTION","2024-01-03T09:16:00Z","2024-01-03T09:17:00Z",101)
    def add(self,kind,rev,ret,value):
        row=dict(symbol="TEST",security_id="1",trade_date="2024-01-02",release_id="r",generation_id="g",price_basis="RAW_UNADJUSTED",published_at="2024-01-02T09:16:00Z",revision_published_at=rev,evidence_available_at=rev,retrieved_at=ret,revision_kind=kind,close=value)
        h=digest(canonical(row))
        source=canonical({"synthetic":value})
        sh=digest(source)
        review=canonical(dict(schema="nepse-pit-independent-review/1",record_sha256=h,source_sha256=sh,decision="VERIFIED_CONTEMPORANEOUS_CAPTURE",reviewer="synthetic-reviewer",source_authority="synthetic-publisher",source_reference="synthetic fixture",extraction_method="fixture",reviewed_at="2024-01-04T00:00:00Z"))
        rh=digest(review)
        self.artifacts.update({sh:source,rh:review})
        self.versions.append(dict(record=row,record_sha256=h,source_sha256=sh,review_sha256=rh,previous_record_sha256=self.versions[-1]["record_sha256"] if self.versions else None))
    def check(self,cut="2024-01-02T09:17:00Z",gen="g",pin=None):
        raw=canonical(self.m)
        return select(raw,pin or digest(raw),self.artifacts,cut,"r",gen,self.key)
    def test_original_before_revision(self):
        self.assertEqual(self.check()["selected"]["record"]["close"],100)
    def test_correction_after_retrieval(self):
        self.assertEqual(self.check("2024-01-03T09:17:00Z")["selected"]["record"]["close"],101)
    def test_correction_not_before_retrieval(self):
        self.assertEqual(self.check("2024-01-03T09:16:59Z")["selected"]["record"]["close"],100)
    def test_no_available_version(self):
        self.assertEqual(self.check("2024-01-02T09:16:59Z")["status"],"HOLD")
    def test_broken_link(self):
        self.versions[1]["previous_record_sha256"]="0"*64
        self.assertEqual(self.check()["status"],"REJECT")
    def test_source_tampering(self):
        self.artifacts[self.versions[0]["source_sha256"]]=b"tampered"
        self.assertEqual(self.check()["status"],"REJECT")
    def test_review_tampering(self):
        self.artifacts[self.versions[0]["review_sha256"]]=b"tampered"
        self.assertEqual(self.check()["status"],"REJECT")
    def test_cross_generation(self):
        self.assertEqual(self.check(gen="other")["status"],"REJECT")
    def test_manifest_pin(self):
        self.assertEqual(self.check(pin="0"*64)["status"],"REJECT")
    def test_duplicate_version(self):
        self.versions.append(copy.deepcopy(self.versions[-1]))
        self.assertEqual(self.check()["status"],"REJECT")
    def test_missing_review_bytes(self):
        del self.artifacts[self.versions[1]["review_sha256"]]
        self.assertEqual(self.check()["status"],"REJECT")
    def test_no_admission(self):
        self.assertEqual(self.check()["admitted_records"],0)

    def test_null_review_identity_rebound(self):
        import json
        version = self.versions[0]
        original = json.loads(self.artifacts[version["review_sha256"]])
        for field in ("reviewer", "source_authority", "source_reference", "extraction_method"):
            with self.subTest(field=field):
                review = dict(original, **{field: " NULL "})
                raw = canonical(review)
                version["review_sha256"] = digest(raw)
                self.artifacts[digest(raw)] = raw
                result = self.check()
                self.assertEqual(result["status"], "REJECT")
                self.assertEqual(result["reason"], "independent_review")
                self.assertEqual(result["admitted_records"], 0)

    def test_future_review_rebound(self):
        import json
        v=self.versions[0]
        review=json.loads(self.artifacts[v["review_sha256"]])
        review["reviewed_at"]="2099-01-01T00:00:00Z"
        raw=canonical(review)
        v["review_sha256"]=digest(raw)
        self.artifacts[digest(raw)]=raw
        result=self.check()
        self.assertEqual(result["status"],"REJECT")
        self.assertEqual(result["reason"],"chronology")

    def test_future_cutoff(self):
        self.assertEqual(self.check("2099-01-01T00:00:00Z")["reason"],"future_cutoff")
