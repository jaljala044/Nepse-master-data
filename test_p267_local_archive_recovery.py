import unittest
from tools.p267_local_archive_recovery import EXPECTED, validate
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parent
class TestP267(unittest.TestCase):
 def test_exact_13_dates_and_dispositions(self):
  d=json.loads((ROOT/"evidence/p267_local_archive_candidates_2015_2016.json").read_text())
  self.assertEqual({x["trade_date"] for x in d["dates"]},EXPECTED)
  self.assertEqual(sum(x["disposition"]=="PARTIAL" for x in d["dates"]),6)
  self.assertEqual(sum(x["disposition"]=="NOT_FOUND" for x in d["dates"]),7)
 def test_manifest_rows_match_p213_transaction_counts(self):
  d=json.loads((ROOT/"evidence/p267_local_archive_candidates_2015_2016.json").read_text())
  for x in d["dates"]:
   if x["disposition"]=="PARTIAL":
    p=next(y for y in d["p213_reconstruction"] if y["date"]==x["trade_date"])
    self.assertEqual(x["manifest_rows"],p["transaction_rows"])
 def test_not_found_has_no_candidate_hash(self):
  d=json.loads((ROOT/"evidence/p267_local_archive_candidates_2015_2016.json").read_text())
  for x in d["dates"]:
   if x["disposition"]=="NOT_FOUND": self.assertIsNone(x["manifest_sha256"])
 def test_zero_admission_and_validator(self):
  self.assertEqual(validate()["admitted_records"],0)
if __name__=="__main__": unittest.main()
