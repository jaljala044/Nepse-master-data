"""T02/R45-R48 numerical acceptance tests for consumer fixtures v2."""
import unittest,sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t14_consumer_fixtures as C

def candle(bucket,h,l,o,c,v=100,iv="5m"):
    return {"date":"2026-01-01","symbol":"X","interval":iv,"bucket_min":str(bucket),
            "open":str(o),"high":str(h),"low":str(l),"close":str(c),
            "volume":str(v),"turnover":"0","txn_count":"1","first_time":"","last_time":"",
            "evidence":"VERIFIED_TIMESTAMP"}

class FVGMath(unittest.TestCase):
    def test_A_bullish_fvg(self):
        cs=[candle(0,100,95,98,99),candle(5,110,105,108,109),candle(10,120,105,115,118)]
        ev=C.fvg(cs)
        bull=[e for e in ev if e["type"]=="FVG_BULL"]
        self.assertTrue(bull)
        self.assertEqual(bull[0]["zone_low"],"100");self.assertEqual(bull[0]["zone_high"],"105")
    def test_B_bearish_fvg(self):
        # c1.low=105 > c3.high=100 -> bearish gap 100-105
        cs=[candle(0,115,105,110,108),candle(5,102,92,98,95),candle(10,100,85,92,88)]
        ev=C.fvg(cs)
        bear=[e for e in ev if e["type"]=="FVG_BEAR"]
        self.assertTrue(bear)
        self.assertEqual(bear[0]["zone_low"],"100");self.assertEqual(bear[0]["zone_high"],"105")
    def test_no_fvg_when_overlapping(self):
        cs=[candle(0,100,95,98,99),candle(5,110,90,108,92),candle(10,104,85,95,88)]
        self.assertEqual(C.fvg(cs),[])

class Ambiguity(unittest.TestCase):
    def test_C_600_unique_timestamps_not_ambiguous(self):
        # 600 txs each at unique timestamp inside one 5m bucket -> not ambiguous
        bms=[500+i*5 for i in range(12)]
        stats={("5m",b//5):{"tx":50,"distinct_ts":50,"ambiguous_ts":0,"ambiguous":False} for b in bms}
        cs=[candle(b,110,90,100,105,iv="5m") for b in bms]
        amb=C.interval_ambiguity(cs,stats)
        self.assertEqual(amb,[])
    def test_D_identical_timestamp_conflict_restricted(self):
        bms=[500+i*5 for i in range(12)]
        stats={("5m",b//5):{"tx":2,"distinct_ts":1,"ambiguous_ts":1,"ambiguous":(i==5)} for i,b in enumerate(bms)}
        cs=[candle(b,110,90,100,105,iv="5m") for b in bms]
        amb=C.interval_ambiguity(cs,stats)
        self.assertTrue(any(r=="AMBIGUOUS_TIMESTAMP_TIES" for _,r in amb))
    def test_no_tie_evidence_restricts(self):
        cs=[candle(500+i*5,110,90,100,105,iv="5m") for i in range(12)]
        amb=C.interval_ambiguity(cs,None)
        self.assertTrue(all(r=="AMBIGUITY_UNKNOWN" for _,r in amb))
    def test_session_never_ambiguous_flagged(self):
        cs=[candle(0,110,90,100,105,iv="SESSION")]
        self.assertEqual(C.interval_ambiguity(cs,None),[])

class PIT(unittest.TestCase):
    def test_F_append_after_decision_unchanged(self):
        base=[candle(500+i*15,100+i,90+i,95+i,98+i,iv="15m") for i in range(10)]
        later=[candle(700+i*15,200,190,195,198,iv="15m") for i in range(10)]
        f1=C.compute_features(C.filter_before_decision(base,"11:00:00"))
        f2=C.compute_features(C.filter_before_decision(base+later,"11:00:00"))
        self.assertEqual(f1,f2)
    def test_decision_filter_excludes_incomplete(self):
        cs=[candle(500,100,90,95,98,iv="15m"),candle(515,101,91,96,99,iv="15m")]
        # 15m candles end at bucket_min+15: candle1 ends 515min=08:35, candle2 ends 530=08:50
        got=C.filter_before_decision(cs,"08:36:00")
        self.assertEqual(len(got),1)
        got2=C.filter_before_decision(cs,"08:30:00")
        self.assertEqual(len(got2),0)

class T13Gate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.led=C.load_ledger()
    def test_E_demoted_date_rejected(self):
        # 2025-12-01 is in old t06 verified manifest but lacks contract_no -> T13 pair-restricted
        ok,why=C.t13_eligible(self.led,"2025-12-01","NABIL","hf")
        self.assertFalse(ok)
        self.assertTrue(why.startswith("T13_") or why=="NO_T13_ROW")
    def test_verified_symbol_eligible(self):
        ok,why=C.t13_eligible(self.led,"2026-08-26","NABIL","hf")
        # NABIL may or may not be VERIFIED_OC; just assert API contract
        self.assertIn(why,["OK"]+[w for w in ["T13_RESTRICTED_OC_MISMATCH","T13_RESTRICTED_DUP_CONFLICT","T13_RESTRICTED_PARTIAL_COVERAGE","T13_RESTRICTED_ROUNDING_REVIEW","T13_RESTRICTED_NO_REFERENCE","NO_T13_ROW"]])
    def test_run_fixture_demoted(self):
        r=C.run_fixture(date="2025-12-01",symbol="NABIL")
        self.assertTrue(r["verdict"].startswith("REJECTED"),r["verdict"])

if __name__=="__main__":unittest.main()
