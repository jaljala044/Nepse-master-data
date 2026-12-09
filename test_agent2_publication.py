import hashlib
import tempfile
import unittest
from pathlib import Path
from tools.verify_agent2_publication import validate

class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.head="a"*40
        self.file=self.root/"evidence.csv"
        self.file.write_bytes(b"original")
        self.manifest=self.root/"SHA256SUMS.txt"
        self.manifest.write_text(hashlib.sha256(b"original").hexdigest()+"  evidence.csv\n")
    def test_stale_head(self):
        with self.assertRaises(ValueError): validate(self.root,self.head,"b"*40)
    def test_withdrawn_evidence_not_recreated(self):
        self.file.unlink()
        with self.assertRaises(ValueError): validate(self.root,self.head,self.head)
        self.assertFalse(self.file.exists())
    def test_withdrawn_manifest_not_recreated(self):
        self.manifest.unlink()
        with self.assertRaises(ValueError): validate(self.root,self.head,self.head)
        self.assertFalse(self.manifest.exists())
    def test_tamper(self):
        self.file.write_bytes(b"tampered")
        with self.assertRaises(ValueError): validate(self.root,self.head,self.head)
    def test_valid(self):
        self.assertEqual(validate(self.root,self.head,self.head),{"evidence.csv"})
    def test_unmanifested_file(self):
        (self.root/"unexpected.csv").touch()
        with self.assertRaises(ValueError): validate(self.root,self.head,self.head)
    def test_workflow_has_no_write_or_push_authority(self):
        text=Path(".github/workflows/agent2-exception-register-publication.yml").read_text()
        for forbidden in ("contents: write","persist-credentials: true","git push","secrets.","  push:","github.ref_name"):
            self.assertNotIn(forbidden,text)
        self.assertIn("contents: read",text)
        self.assertIn("github.event.pull_request.head.sha",text)
