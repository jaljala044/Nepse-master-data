"""P309 regression tests — P308 hardening before independent review."""
import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p309_p308_hardening as m  # noqa: E402

EV = ROOT / "evidence"
VERIFY = EV / "p309_field_source_verification_2026-12-01.csv"
VERIFY_JSON = EV / "p309_field_source_verification_2026-12-01.json"
PAYLOADS = EV / "p309_admission_request_payloads_2026-12-01.json"
SUMMARY = EV / "p309_hardening_summary_2026-12-01.json"
P308F = EV / "p308_field_corrections_2026-12-01.csv"


class TestHelpers(unittest.TestCase):
    def test_parse_detail(self):
        v = m.parse_detail("recon=620|control=560|srijan=620")
        self.assertEqual(str(v["recon"]), "620")

    def test_src_value_recon_column_mapping(self):
        row = {"first_rate": "100", "last_rate": "200",
               "volume": "50"}
        self.assertEqual(m.src_value("recon", row, "open"),
                         m.dec("100"))
        self.assertEqual(m.src_value("recon", row, "close"),
                         m.dec("200"))
        self.assertEqual(m.src_value("control", row, "open"), None)

    def test_distinct_lineage_requires_artifacts(self):
        prov = {"recon": {"lineage_class": "floorsheet_tape",
                          "artifact_sha256": "abc"},
                "control": {"lineage_class": "chukul_nepse_api",
                            "artifact_sha256": "def"}}
        self.assertTrue(m.distinct_lineage_pair_proven(
            prov, ("recon", "control")))
        # same class -> not proven
        prov2 = {"recon": {"lineage_class": "x",
                           "artifact_sha256": "abc"},
                 "control": {"lineage_class": "x",
                             "artifact_sha256": "def"}}
        self.assertFalse(m.distinct_lineage_pair_proven(
            prov2, ("recon", "control")))
        # missing hash -> not proven
        prov3 = {"recon": {"lineage_class": "x",
                           "artifact_sha256": ""},
                 "control": {"lineage_class": "y",
                             "artifact_sha256": "def"}}
        self.assertFalse(m.distinct_lineage_pair_proven(
            prov3, ("recon", "control")))


class TestArtifacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vrows = list(csv.DictReader(VERIFY.open(newline="")))
        cls.pay = json.loads(PAYLOADS.read_text())["payloads"]
        cls.summary = json.loads(SUMMARY.read_text())
        cls.p308 = {(r["gap_id"], r["field"]): r for r in csv.DictReader(
            P308F.open(newline=""))}

    def test_counts(self):
        c = self.summary["counts"]
        self.assertEqual(c["fields_total"], 16)
        self.assertEqual(c["fields_source_verified"], 16)
        self.assertEqual(c["fields_source_mismatch"], 0)
        self.assertEqual(c["fields_blocked"], 10)
        self.assertEqual(c["fields_proposed"], 6)
        self.assertEqual(c["payloads_emitted"], 14)
        self.assertTrue(c["payloads_reproducible"])
        self.assertEqual(c["approvals"], 0)
        self.assertEqual(c["admissions"], 0)
        self.assertEqual(c["admitted_records"], 0)

    def test_no_null_pins(self):
        for k, v in self.summary["pinned_commits"].items():
            self.assertIsNotNone(v, k)
        self.assertEqual(
            self.summary["pinned_commits"]["p307_commit"],
            "074aee95c50b1b573c8840d4882e7ff1d3310d8c")
        self.assertEqual(
            self.summary["pinned_commits"]["p308_commit"],
            "f4c441c6779df82a368c222ac36fe6ccda211d22")

    def test_blocked_value_never_actionable(self):
        """Adversarial: dissenting/blocked values must not appear as
        actionable proposed_value in any payload."""
        for p in self.pay:
            g = p["gap_id"]
            for fname, fobj in p["proposed_record"]["fields"].items():
                fr = self.p308.get((g, fname))
                if fr is None or not fr["status"].startswith("BLOCKED"):
                    continue
                self.assertFalse(fobj.get("actionable"),
                                 f"{g}.{fname}")
                self.assertIn(fobj.get("proposed_value"),
                              (None, ""), f"{g}.{fname} leaked "
                              f"{fobj.get('proposed_value')}")
                # the dissenting P306 proposed value must not appear
                self.assertNotEqual(
                    fobj.get("proposed_value"),
                    fr["proposed_consensus_value"])

    def test_proposed_values_match_p308(self):
        for p in self.pay:
            g = p["gap_id"]
            for fname, fobj in p["proposed_record"]["fields"].items():
                fr = self.p308.get((g, fname))
                if fr and fr["status"] == "PROPOSED_PENDING_REVIEW":
                    self.assertEqual(
                        fobj["proposed_value"],
                        fr["proposed_consensus_value"])
                    self.assertTrue(fobj["actionable"])

    def test_payload_hash_reproducible(self):
        for p in self.pay:
            self.assertEqual(
                m.sha256_obj(p["proposed_record"]),
                p["proposed_record_sha256"], p["gap_id"])
            self.assertEqual(len(p["proposed_record_sha256"]), 64)

    def test_source_values_verified(self):
        for r in self.vrows:
            self.assertEqual(r["src_values_match_p306"], "True",
                             f"{r['gap_id']}.{r['field']}")
            self.assertTrue(r["lineage_consensus"],
                            f"{r['gap_id']}.{r['field']}")

    def test_lineage_provenance_has_hashes(self):
        for p in self.pay:
            prov = p["lineage_provenance"]
            for src, pv in prov.items():
                self.assertTrue(pv["artifact_sha256"],
                                f"{p['gap_id']} {src}")
                self.assertTrue(pv["lineage_class"])
        self.assertEqual(len(self.pay[0]["lineage_provenance"]), 3)

    def test_requests_pending_no_approval(self):
        for p in self.pay:
            self.assertEqual(p["status"], "PENDING_INDEPENDENT_REVIEW")
            self.assertEqual(p["approved_by"], "")
            self.assertEqual(p["admitted_records"], 0)
            self.assertEqual(p["production_activation"]
                             if "production_activation" in p else False,
                             False)

    def test_p308_evidence_untouched(self):
        # P308 artifacts still exist and parse at original counts
        n = sum(1 for _ in csv.DictReader(P308F.open(newline="")))
        self.assertEqual(n, 16)


if __name__ == "__main__":
    unittest.main()
