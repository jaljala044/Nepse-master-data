import unittest
from tools.build_extension import defects, build, trade_date, calendar_state
from pathlib import Path
import tempfile
import json
import hashlib

class TestExtension(unittest.TestCase):
    def row(self, **kw):
        return dict(open="2",high="3",low="1",close="2",volume="10") | kw
    def test_valid(self):
        self.assertEqual(defects(self.row()),[])
    def test_missing(self):
        self.assertIn(("open","MISSING"),defects(self.row(open="")))
    def test_malformed(self):
        self.assertIn(("open","MALFORMED"),defects(self.row(open="bad")))
    def test_nonfinite(self):
        self.assertIn(("open","NONFINITE"),defects(self.row(open="NaN")))
    def test_nonpositive(self):
        self.assertIn(("low","NONPOSITIVE"),defects(self.row(low="0")))
    def test_multiple(self):
        d=defects(self.row(low="4",open="-1"))
        self.assertIn(("open","NONPOSITIVE"),d)
        self.assertIn(("low:high","GEOMETRY"),d)
    def test_build_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            data={
                "extension":"symbol,trade_date,open,high,low,close,volume\nX,2020-01-01,2,3,1,2,10\nX,2020-01-01,0,3,1,2,10\n",
                "original":"symbol,trade_date,security_id\nX,2020-01-01,9\n",
                "master":"symbol,security_id,effective_from,effective_to,lifecycle_class\nX,9,2019-01-01,,ACTIVE\n",
                "calendar":"date,status\n2020-01-01,verified_open\n",
                "baseline":"date,status\n2020-01-01,verified_open\n",
                "provenance":json.dumps({"symbols_detail":{"X":{"bars":2,"sha256":"a"*64}}})
            }
            paths={k:p/k for k in data}
            for k,v in data.items(): paths[k].write_text(v)
            pins={k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in paths.items()}
            a=build(**paths,output=p/"a",pins=pins,expected=2,original_expected=1)
            b=build(**paths,output=p/"b",pins=pins,expected=2,original_expected=1)
            self.assertEqual(a,b)
            self.assertEqual(a["admitted_records"],0)
            self.assertEqual(a["affected_rows"],1)
            self.assertIn("RAW_SOURCE_UNAVAILABLE",(p/"a"/"extension_certification_ledger.csv").read_text())
            self.assertEqual((p/"a"/"SHA256SUMS.txt").read_bytes(),(p/"b"/"SHA256SUMS.txt").read_bytes())
            with self.assertRaises(ValueError):
                build(**paths,output=p/"c",pins={},expected=2,original_expected=1)

    def test_alias_conflict(self):
        with self.assertRaises(ValueError):
            trade_date({"trade_date":"2020-01-01","date":"2020-01-02"})
        self.assertEqual(trade_date({"trade_date":"2020-01-01"}),"2020-01-01")
    def test_volume_domains(self):
        for value,reason in [("","MISSING"),("bad","MALFORMED"),("Inf","NONFINITE"),("-1","NEGATIVE_VOLUME"),("0","ZERO_VOLUME")]:
            self.assertIn(("volume",reason),defects(self.row(volume=value)))
    def test_calendar_states(self):
        self.assertEqual(calendar_state(["verified_closed"],["verified_closed"]),"CLOSED")
        self.assertEqual(calendar_state([],["verified_open"]),"UNKNOWN")
        self.assertEqual(calendar_state(["verified_closed"],["verified_open"]),"CONFLICTING")
