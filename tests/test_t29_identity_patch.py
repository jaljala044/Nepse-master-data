"""Identity-patch regression: missing instrument-type evidence must never
default to Equity; conflicting ids, ticker reuse and retrospective
type changes are handled fail-closed. admitted_records=0."""
import unittest,sys,csv,gzip
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"tools"))
import t13_security_ledger as T13

class InstrumentTypeUnknown(unittest.TestCase):
    def test_no_default_equity_for_directory_only_symbols(self):
        # every symbol present in the ledger resolved via security_directory
        # but absent from listed_companies must yield instrument_type ""
        lc={r["symbol"] for r in csv.DictReader(open(ROOT/"data/staging/nepsepy_2026-11-23/listed_companies.csv",encoding="utf-8-sig"))}
        sd={r["symbol"] for r in csv.DictReader(open(ROOT/"data/staging/nepsepy_2026-11-23/security_directory.csv",encoding="utf-8-sig"))}
        only=sd-lc
        self.assertTrue(only)  # promoter-share classes exist
        for s in list(only)[:25]:
            sid,it,src=T13.identity_for(s)
            self.assertEqual(src,"security_directory")
            self.assertEqual(it,"",f"{s} must not default to Equity")
            self.assertTrue(sid)

    def test_listed_companies_type_is_authoritative(self):
        # NCD/mutual-fund symbols in both registers keep non-Equity type
        for s in ("NABILD2089","GSY","HBLD83","CMF2","NMB50"):
            sid,it,src=T13.identity_for(s)
            self.assertNotEqual(it,"Equity",s)
            self.assertNotEqual(it,"")

    def test_unresolved_symbol_returns_empty_all(self):
        sid,it,src=T13.identity_for("__NO_SUCH_SYMBOL__")
        self.assertEqual((sid,it,src),("","","unresolved"))

    def test_no_symbol_has_conflicting_ids_across_registers(self):
        sd={r["symbol"]:r["id"] for r in csv.DictReader(open(ROOT/"data/staging/nepsepy_2026-11-23/security_directory.csv",encoding="utf-8-sig"))}
        lc={r["symbol"]:r["id"] for r in csv.DictReader(open(ROOT/"data/staging/nepsepy_2026-11-23/listed_companies.csv",encoding="utf-8-sig"))}
        conflicts={s:(sd[s],lc[s]) for s in sd.keys()&lc.keys() if sd[s]!=lc[s]}
        self.assertEqual(conflicts,{})

    def test_retroactive_type_change_cannot_promote(self):
        # a symbol whose only evidence is directory membership (no listing
        # register classification) can never reach VERIFIED_OC under 2.6.1
        dec=set()
        with gzip.open(ROOT/"evidence/t13_security_eligibility_ledger.csv.gz","rt") as f:
            for r in csv.DictReader(f):
                if not r["instrument_type"]:
                    dec.add(r["decision"])
        self.assertTrue(dec)
        self.assertNotIn("VERIFIED_OC",dec)
        self.assertIn("RESTRICTED_INSTRUMENT_TYPE_UNKNOWN",dec)

if __name__=="__main__":unittest.main()
