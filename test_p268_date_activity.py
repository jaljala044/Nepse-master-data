import json, unittest
from pathlib import Path
from tools.p268_validate_date_activity import validate, DATES, EVID
class TestP268(unittest.TestCase):
 def test_all_seven_dates_have_sampled_activity(self):
  d=json.loads((EVID/"p268_date_activity_crosscheck_2015_2016.json").read_text())
  self.assertEqual({x["date"] for x in d["date_activity_rows"]},DATES)
  self.assertTrue(all(x["volume"]>0 for x in d["date_activity_rows"]))
 def test_geometry_flags_are_preserved(self):
  r=validate()
  self.assertEqual(r["geometry_valid"],14)
  self.assertEqual(r["geometry_invalid"],10)
 def test_no_floorsheet_inference(self):
  d=json.loads((EVID/"p268_date_activity_crosscheck_2015_2016.json").read_text())
  self.assertTrue(all(not x["floorsheet_contract_evidence"] for x in d["date_activity_rows"]))
  self.assertEqual(d["conclusions"]["raw_floorsheet_rows_recovered"],0)
 def test_sapd_identity_conflict_not_resolved(self):
  d=json.loads((EVID/"p268_date_activity_crosscheck_2015_2016.json").read_text())
  s=d["socrateai_2016_04_05"]
  self.assertFalse(s["SKDBL_row_present"])
  self.assertIn("identity",s["interpretation"])
 def test_zero_admission(self):
  self.assertEqual(validate()["admitted_records"],0)
if __name__=="__main__": unittest.main()
