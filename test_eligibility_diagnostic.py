import hashlib, tempfile, unittest
from pathlib import Path
from tools.eligibility_diagnostic import build_diagnostic, verify_pin, turnover_disposition
def ledger(**kw):
 d={"symbol":"AAA","security_id":"1","trade_date":"2024-01-01","identity":"VERIFIED","lifecycle":"VERIFIED","session":"VERIFIED","source_bytes":"VERIFIED","source_provenance":"VERIFIED","price_basis":"RAW_UNADJUSTED","ca_clearance":"UNVERIFIED","point_in_time":"UNVERIFIED","admission_authority":"VERIFIED","raw_price_eligible":"VERIFIED","raw_price_authenticated":"VERIFIED","adjusted_series_eligible":"UNVERIFIED","turnover_evidence":"SOURCE_TURNOVER_MISSING","eligible":"BLOCKED"}; d.update(kw); return d
def ca(**kw):
 d={"symbol":"AAA","security_id":"1","trade_date":"2024-01-01","ca_candidate_status":"NO_DETECTED_CA_EVENT_IN_WINDOW","ca_clearance":"UNVERIFIED"}; d.update(kw); return d
def overlay(**kw):
 d={"symbol":"AAA","security_id":"1","trade_date":"2024-01-01","floorsheet_sources":"kaggle;hf","floorsheet_candidate":"1000"}; d.update(kw); return d
class DiagnosticTests(unittest.TestCase):
 def test_exact_two_source_candidate_is_not_admitted(self):
  self.assertEqual(turnover_disposition(overlay())[0],"AVAILABLE_NOT_IMPORTED")
  _,s=build_diagnostic([ledger()],[overlay()],[ca()])
  self.assertEqual(s["admitted_records_after"],0)
 def test_verified_turnover_is_not_downgraded(self):
  l=ledger(turnover_evidence="VERIFIED",ca_clearance="VERIFIED",point_in_time="VERIFIED",adjusted_series_eligible="VERIFIED")
  r,_=build_diagnostic([l],[overlay()],[ca(ca_clearance="VERIFIED")])
  self.assertNotIn("turnover",r[0]["blockers"])
 def test_no_detected_ca_does_not_clear_ca_gate(self):
  r,_=build_diagnostic([ledger()],[overlay()],[ca()])
  self.assertIn("corporate_action",r[0]["blockers"])
 def test_before_after_unchanged(self):
  r,s=build_diagnostic([ledger()],[overlay()],[ca()])
  self.assertEqual(r[0]["ledger_eligible_before"],r[0]["ledger_eligible_after"])
  self.assertFalse(s["admission_status_changed"])
 def test_duplicate_key_rejected(self):
  with self.assertRaisesRegex(ValueError,"duplicate join key"): build_diagnostic([ledger(),ledger()],[overlay()],[ca()])
 def test_ca_mapping_must_match_all_ledger_rows(self):
  with self.assertRaisesRegex(ValueError,"one-to-one"): build_diagnostic([ledger()],[overlay()],[])
 def test_hash_pin_enforced(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"in.csv"; p.write_text("immutable\n"); h=hashlib.sha256(p.read_bytes()).hexdigest()
   self.assertEqual(verify_pin(p,h,"fixture"),h)
   with self.assertRaisesRegex(ValueError,"SHA-256 mismatch"): verify_pin(p,"0"*64,"fixture")
if __name__=="__main__": unittest.main()
