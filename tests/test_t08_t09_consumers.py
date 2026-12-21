"""T08/T09: consumer compatibility tests — gate fail-closed behavior,
chronology containment, identity integration, decision-file integrity."""
import unittest,sys,csv,json,gzip
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t01_full_eligibility_gate as G

class GateFailClosed(unittest.TestCase):
    def setUp(self):
        self.idmap,self.lstate,_=G.load_p168()
         # Explicit synthetic session for gate unit tests; production calendar is qualified separately.
        self.ctx={"calendar":{"2026-08-26"},"idmap":self.idmap,"lstate":self.lstate,
                  "recon_index":{},"t05_contracts":{}}
    def row(self,**kw):
        r={"date":"2026-08-26","symbol":"NABIL","source":"hf","chronology":"FILE_ORDER_ONLY",
           "oc_status":"HOLD_UNRESOLVED_ORDER","bad_rows":"0","high":"100","low":"90",
           "volume":"10","turnover":"1000","txn_count":"5"}
        r.update(kw);return r
    def test_empty_input_rejected(self):
        import subprocess
        out=subprocess.run([sys.executable,str(ROOT/"tools/t01_full_eligibility_gate.py"),
            "/tmp/empty_dec.csv","/tmp/nonexistent_dir_xyz"],capture_output=True,text=True)
        self.assertNotEqual(out.returncode,0)
    def test_oc_blocked_without_verified_chronology(self):
        v=G.row_gates(self.row(),self.ctx);d=G.decide_fields(v)
        self.assertTrue(d["OPEN"].startswith("BLOCKED"));self.assertTrue(d["CLOSE"].startswith("BLOCKED"))
    def test_verified_chronology_still_blocked_by_g2(self):
        r=self.row(chronology="VERIFIED_CHRONOLOGY",oc_status="VERIFIED")
        v=G.row_gates(r,self.ctx);d=G.decide_fields(v)
        # g2 BLOCKED_NO_CONTRACT_EVIDENCE -> upstream_strict false
        self.assertNotEqual(d["OPEN"],"ELIGIBLE_RESEARCH")
    def test_nonfinite_turnover_fails_g3(self):
        v=G.row_gates(self.row(turnover="NaN"),self.ctx)
        self.assertEqual(v["G3_rounding"],"FAIL_NONFINITE_OR_INCONSISTENT")
    def test_future_date_fails_g4(self):
        v=G.row_gates(self.row(date="2030-01-01"),self.ctx)
        self.assertEqual(v["G4_session"],"FAIL_NOT_A_SESSION")
    def test_unknown_symbol_blocked_g5(self):
        v=G.row_gates(self.row(symbol="ZZZZZNOPE"),self.ctx)
        self.assertTrue(v["G5_identity"].startswith("BLOCKED"))
    def test_p168_identity_resolves_nabil(self):
        v=G.row_gates(self.row(),self.ctx)
        self.assertIn(v["G5_identity"],("PASS_EQUITY","CONDITIONAL_TICKER_REUSE","CONDITIONAL_NON_EQUITY"))
    def test_bad_rows_fails_g1(self):
        v=G.row_gates(self.row(bad_rows="3"),self.ctx)
        self.assertEqual(v["G1_tx_integrity"],"FAIL_BAD_ROWS")

class DecisionFiles(unittest.TestCase):
    def test_t05_decisions_rows(self):
        rows=list(csv.DictReader(gzip.open(ROOT/"evidence/t01_field_decisions_t05.csv.gz","rt")))
        self.assertEqual(len(rows),15424)
        oc=[r for r in rows if r["OPEN"].startswith("BLOCKED")]
        self.assertEqual(len(oc),len(rows))
    def test_p311_decisions_rows(self):
        rows=list(csv.DictReader(gzip.open(ROOT/"evidence/t01_field_decisions_p311.csv.gz","rt")))
        self.assertEqual(len(rows),561618)
    def test_no_oc_eligible_anywhere(self):
        for p in ("t01_field_decisions_t05.csv.gz","t01_field_decisions_p311.csv.gz"):
            n=0
            for r in csv.DictReader(gzip.open(ROOT/"evidence"/p,"rt")):
                if r["OPEN"]=="ELIGIBLE_RESEARCH" or r["CLOSE"]=="ELIGIBLE_RESEARCH": n+=1
            self.assertEqual(n,0,p)
    def test_gate_summary_admitted_zero(self):
        for p in ("t01_full_gate_summary.json",):
            d=json.load(open(ROOT/"evidence"/p));self.assertEqual(d["admitted_records"],0)

if __name__=="__main__": unittest.main()
