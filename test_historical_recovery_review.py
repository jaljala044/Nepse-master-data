import csv
import unittest
import tempfile
from unittest.mock import patch
from pathlib import Path
from tools.historical_recovery_review import bound, unique, symbol_key, turnover_class, numeric_equal, reconcile
from tools.build_agent2_exception_registers import load_owner_closure, OWNER_CLOSURE_NAME
from tools.build_extension import sha

class RecoveryTests(unittest.TestCase):
    def row(self, sources="hf;kaggle", detail="hf=10;kaggle=10", candidate="10"):
        return dict(floorsheet_sources=sources,floorsheet_detail=detail,floorsheet_candidate=candidate)
    def test_hash(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"x";p.write_text("symbol,trade_date\nX,2020-01-01\n")
            self.assertEqual(len(bound(p,sha(p))),1)
            with self.assertRaises(ValueError): bound(p,"0"*64)
    def test_bound_single_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"input"
            p.write_bytes(b"symbol,trade_date\nX,2020-01-01\n")
            pin=sha(p)
            raw=p.read_bytes()
            with patch.object(Path,"read_bytes",return_value=raw) as read_bytes:
                self.assertEqual(bound(p,pin)[0]["symbol"],"X")
                self.assertEqual(read_bytes.call_count,1)
    def test_bound_rejects_invalid_csv(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"input"
            for raw in (b"symbol,symbol\nX,Y\n",b"symbol,trade_date\nX\n",b"symbol\nX,Y\n"):
                p.write_bytes(raw)
                with self.assertRaises(ValueError): bound(p,sha(p))
    def test_duplicate_key(self):
        r=dict(symbol="X",trade_date="2020-01-01")
        with self.assertRaises(ValueError): unique([r,r],symbol_key)
    def test_duplicate_labels(self):
        with self.assertRaises(ValueError): turnover_class(self.row(detail="hf=10;hf=10;kaggle=10"))
    def test_conflict(self):
        self.assertEqual(turnover_class(self.row(detail="hf=10;kaggle=11",candidate="")),"SOURCE_CONFLICT")
    def test_malformed(self):
        for detail in ("","hf=NaN;kaggle=10","hf=bad;kaggle=10","hf=10;kaggle"):
            self.assertEqual(turnover_class(self.row(detail=detail)),"AGREEMENT_DETAIL_UNVERIFIED")
    def test_agreement(self):
        self.assertEqual(turnover_class(self.row()),"EXACT_AGREEMENT_REVIEW")
    def test_numeric(self):
        self.assertTrue(numeric_equal("1.00","1"))
        self.assertFalse(numeric_equal("1","2"))
        self.assertTrue(numeric_equal("",""))
    def test_single(self):
        self.assertEqual(turnover_class(self.row("hf","hf=10","")),"SINGLE_SOURCE_RESTRICTED")
    def test_uncovered(self):
        self.assertEqual(turnover_class(self.row("","","")),"UNCOVERED")
    def test_full_deterministic_hold(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            data={
              "original":"symbol,security_id,trade_date,eligible,turnover_evidence\nA,1,2020-01-01,BLOCKED,SOURCE_TURNOVER_MISSING\nMPFL,471,2017-08-06,BLOCKED,SOURCE_TURNOVER_MISSING\nCYCL,8065,2022-06-22,BLOCKED,SOURCE_TURNOVER_MISSING\n",
              "extension":"symbol,trade_date,open,high,low,close,volume\nB,2020-01-01,1,2,1,2,10\n",
              "research":"symbol,security_id,trade_date,open,high,low,close,volume,population\nB,2,2020-01-01,1.0,2,1,2,10,nonuniverse_price_histories\nC,3,2020-01-01,1,2,1,2,10,historydata_recovered_nonuniverse_symbols\n",
              "master":"symbol,security_id,effective_from,effective_to\nB,2,2019-01-01,\nC,3,2019-01-01,\nMPFL,471,2017-01-01,\nCYCL,8065,2022-01-01,\n",
              "sidecar":"symbol,security_id,trade_date,turnover\n"}
            paths={k:p/k for k in (*data,"overlay")}
            for k,v in data.items():
                paths[k].write_text(v)
            sidecar_hash=sha(paths["sidecar"])
            with paths["overlay"].open("w",newline="",encoding="utf-8") as f:
                writer=csv.writer(f,lineterminator="\n")
                writer.writerow(["symbol","security_id","trade_date","turnover_status","turnover_value","ledger_turnover_evidence","corroboration","floorsheet_sources","floorsheet_candidate","floorsheet_detail","sidecar_sha256"])
                writer.writerow(["A","1","2020-01-01","MISSING","","SOURCE_TURNOVER_MISSING","","hf;kaggle","10","hf=10;kaggle=10",sidecar_hash])
                writer.writerow(["MPFL","471","2017-08-06","MISSING","","SOURCE_TURNOVER_MISSING","","","","",sidecar_hash])
                writer.writerow(["CYCL","8065","2022-06-22","MISSING","","SOURCE_TURNOVER_MISSING","","","","",sidecar_hash])
            pins={k:sha(v) for k,v in paths.items()}
            owner_closure,owner_closure_raw=load_owner_closure()
            a=reconcile(**paths,pins=pins,output=p/"a",expected=(3,1,2,1),
                        owner_closure=owner_closure,owner_closure_raw=owner_closure_raw)
            b=reconcile(**paths,pins=pins,output=p/"b",expected=(3,1,2,1),
                        owner_closure=owner_closure,owner_closure_raw=owner_closure_raw)
            self.assertEqual(a,b)
            self.assertEqual(a["admitted_records"],0)
            self.assertEqual(a["snapshot_rows"],3)
            self.assertEqual(a["owner_closure_integration"]["matched_rows"],2)
            self.assertEqual(a["owner_closure_integration"]["canonical_admissions"],0)
            self.assertEqual((p/"a"/OWNER_CLOSURE_NAME).read_bytes(),owner_closure_raw)
            with (p/"a"/"turnover_review_hold.csv").open(newline="",encoding="utf-8") as f:
                snapshot=list(csv.DictReader(f))
            self.assertEqual(len(snapshot),3)
            owner_rows={r["symbol"]:r for r in snapshot if r["owner_collection_status"]}
            self.assertEqual(set(owner_rows),{"MPFL","CYCL"})
            self.assertEqual(owner_rows["MPFL"]["owner_accepted_turnover_npr"],"6050")
            self.assertEqual(owner_rows["MPFL"]["owner_chart_provider"],"ShareHub")
            self.assertEqual(owner_rows["MPFL"]["owner_chart_adjustment_factor_verified"],"False")
            self.assertEqual(owner_rows["CYCL"]["owner_accepted_turnover_npr"],"")
            self.assertEqual(owner_rows["CYCL"]["owner_observed_turnover_npr"],"5436.10")
            self.assertEqual(owner_rows["CYCL"]["owner_chart_provider"],"NepseAlpha")
            self.assertEqual(owner_rows["CYCL"]["owner_chart_volume"],"10")
            self.assertEqual(owner_rows["CYCL"]["owner_technical_status"],"NO_TRADE_CONFLICT_PRESERVED")
            self.assertEqual(owner_rows["CYCL"]["owner_observed_turnover_scope"],"ALL_RECOVERED_TRANSACTIONS_SEGMENT_UNVERIFIED")
            for row in snapshot:
                self.assertEqual((row["action"],row["eligible"]),("HOLD","false"))
            sums=(p/"a"/"SHA256SUMS.txt").read_text()
            self.assertIn(OWNER_CLOSURE_NAME,sums)
            with self.assertRaises(ValueError):
                reconcile(**paths,pins=dict(pins,research="0"*64),output=p/"c",expected=(3,1,2,1),
                           owner_closure=owner_closure,owner_closure_raw=owner_closure_raw)
            with patch("tools.historical_recovery_review.sha",
                       side_effect=lambda path: "0"*64 if Path(path)==paths["research"] else sha(path)):
                with self.assertRaisesRegex(ValueError,"input changed during build"):
                    reconcile(**paths,pins=pins,output=p/"failed",expected=(3,1,2,1),
                               owner_closure=owner_closure,owner_closure_raw=owner_closure_raw)
            self.assertFalse((p/"failed").exists())
            self.assertEqual(list(p.glob(".recovery-*")),[])
            with self.assertRaises(FileExistsError):
                reconcile(**paths,pins=pins,output=p/"a",expected=(3,1,2,1),
                           owner_closure=owner_closure,owner_closure_raw=owner_closure_raw)
    def test_snapshot_kind_without_owner_closure(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            data={
              "original":"symbol,security_id,trade_date,eligible,turnover_evidence\nA,1,2020-01-01,BLOCKED,SOURCE_TURNOVER_MISSING\n",
              "extension":"symbol,trade_date,open,high,low,close,volume\nB,2020-01-01,1,2,1,2,10\n",
              "research":"symbol,security_id,trade_date,open,high,low,close,volume,population\nB,2,2020-01-01,1,2,1,2,10,nonuniverse_price_histories\n",
              "master":"symbol,security_id,effective_from,effective_to\nA,1,2019-01-01,\nB,2,2019-01-01,\n",
              "sidecar":"symbol,security_id,trade_date,turnover\n"}
            paths={k:p/k for k in (*data,"overlay")}
            for k,v in data.items():
                paths[k].write_text(v)
            sidecar_hash=sha(paths["sidecar"])
            with paths["overlay"].open("w",newline="",encoding="utf-8") as f:
                writer=csv.writer(f,lineterminator="\n")
                writer.writerow(["symbol","security_id","trade_date","turnover_status","turnover_value","ledger_turnover_evidence","corroboration","floorsheet_sources","floorsheet_candidate","floorsheet_detail","sidecar_sha256"])
                writer.writerow(["A","1","2020-01-01","MISSING","","SOURCE_TURNOVER_MISSING","","","","",sidecar_hash])
            pins={k:sha(v) for k,v in paths.items()}
            result=reconcile(**paths,pins=pins,output=p/"a",expected=(1,1,1,0))
            self.assertEqual(result["snapshot_kind"],"TECHNICAL_HOLD_REVIEW")
            self.assertNotIn("owner_closure_integration",result)
