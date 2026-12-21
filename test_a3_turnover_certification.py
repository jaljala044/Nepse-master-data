"""A3 P0 turnover certification — adversarial tests.

Covers missing, duplicate, conflicting and altered turnover evidence
for tools/a3_turnover_propagation.py. Synthetic fixtures only.
"""
import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import a3_turnover_propagation as prop
from tools import a3_turnover_floorsheet_index as fsi


def _write_csv(path, fields, rows):
    import csv
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)



class FloorsheetIndexFailClosedTests(unittest.TestCase):
    def test_kaggle_amount_without_symbol_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.csv"
            path.write_text("Symbol,Amount\n,100\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing_kaggle_symbol"):
                fsi.iter_kaggle(path).__next__()

    def test_hf_amount_without_symbol_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.csv.gz"
            with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
                stream.write("stock_symbol,amount\n,100\n")
            with self.assertRaisesRegex(ValueError, "missing_hf_symbol"):
                fsi.iter_hf(path).__next__()

    def test_chukul_malformed_json_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("[", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid_chukul_json"):
                fsi.iter_chukul(path).__next__()

    def test_chukul_non_list_payload_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text('{"symbol":"AAA","amount":10}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not_list"):
                fsi.iter_chukul(path).__next__()

    def test_invalid_only_symbol_is_counted_and_withheld(self):
        sums, tainted, rows_seen = fsi.aggregate_transactions(
            [("AAA", None, "NaN")], {"AAA"})
        self.assertNotIn("AAA", sums)
        self.assertEqual(tainted["AAA"], "NaN")
        self.assertEqual(rows_seen, 1)

    def test_invalid_row_taints_valid_subtotal(self):
        sums, tainted, rows_seen = fsi.aggregate_transactions(
            [("AAA", fsi._dec("100"), "100"),
             ("AAA", None, "NaN")], {"AAA"})
        self.assertEqual(str(sums["AAA"][0]), "100")
        self.assertIn("AAA", tainted)
        self.assertEqual(rows_seen, 2)

    def test_output_inside_staging_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            staging = root / "staging"
            staging.mkdir()
            sidecar = root / "sidecar.csv"
            _write_csv(sidecar, ["symbol", "security_id", "trade_date",
                                 "turnover"], [])
            ledger = root / "ledger.csv"
            _write_csv(ledger, ["symbol", "security_id", "trade_date",
                                "turnover_evidence"], [])
            output = staging / "index.jsonl"
            argv = ["a3_turnover_floorsheet_index.py",
                    "--staging", str(staging), "--sidecar", str(sidecar),
                    "--ledger", str(ledger), "--source", "chukul",
                    "--out", str(output)]
            with patch("sys.argv", argv):
                with self.assertRaisesRegex(ValueError, "outside_read_only_staging"):
                    fsi.main()
            self.assertFalse(output.exists())

    def test_malformed_source_does_not_replace_existing_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            staging = root / "staging"
            source = staging / "chukul_floorsheet" / "bydate"
            source.mkdir(parents=True)
            (source / "2024-01-02.json").write_text("[", encoding="utf-8")
            sidecar = root / "sidecar.csv"
            _write_csv(sidecar, ["symbol", "security_id", "trade_date",
                                 "turnover"],
                       [{"symbol": "AAA", "security_id": "1",
                         "trade_date": "2024-01-02", "turnover": "100"}])
            ledger = root / "ledger.csv"
            _write_csv(ledger, ["symbol", "security_id", "trade_date",
                                "turnover_evidence"], [])
            output = root / "index.jsonl"
            output.write_text("previous-valid-index\\n", encoding="utf-8")
            argv = ["a3_turnover_floorsheet_index.py",
                    "--staging", str(staging), "--sidecar", str(sidecar),
                    "--ledger", str(ledger), "--source", "chukul",
                    "--out", str(output)]
            with patch("sys.argv", argv):
                with self.assertRaisesRegex(RuntimeError, "source_file_rejected"):
                    fsi.main()
            self.assertEqual(output.read_text(encoding="utf-8"),
                             "previous-valid-index\\n")
            self.assertEqual([p.name for p in root.iterdir()
                              if p.name.startswith(".index.jsonl.")], [])


class LoaderAdversarialTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_duplicate_sidecar_key_rejected(self):
        p = self.dir / "s.csv"
        _write_csv(p, ["symbol", "security_id", "trade_date",
                       "turnover"],
                   [{"symbol": "AAA", "security_id": "1",
                     "trade_date": "2024-01-02", "turnover": "100"},
                    {"symbol": "AAA", "security_id": "1",
                     "trade_date": "2024-01-02", "turnover": "200"}])
        with self.assertRaises(ValueError):
            prop.load_sidecar(p)

    def test_non_decimal_sidecar_rejected(self):
        for bad in ("", "abc", "NaN", "Infinity"):
            p = self.dir / "s.csv"
            _write_csv(p, ["symbol", "security_id", "trade_date",
                           "turnover"],
                       [{"symbol": "AAA", "security_id": "1",
                         "trade_date": "2024-01-02",
                         "turnover": bad}])
            with self.assertRaises(ValueError, msg=bad):
                prop.load_sidecar(p)

    def test_non_exact_corroboration_verdict_rejected(self):
        p = self.dir / "c.csv"
        _write_csv(p, ["symbol", "security_id", "trade_date",
                       "agent8_source_turnover", "official_turnover",
                       "official_evidence_sha256", "verdict"],
                   [{"symbol": "AAA", "security_id": "1",
                     "trade_date": "2024-01-02",
                     "agent8_source_turnover": "100",
                     "official_turnover": "100",
                     "official_evidence_sha256": "x",
                     "verdict": "MISMATCH"}])
        with self.assertRaises(ValueError):
            prop.load_corroboration(p)

    def test_corroboration_agent8_amount_mismatch_rejected(self):
        p = self.dir / "c.csv"
        _write_csv(p, ["symbol", "security_id", "trade_date",
                       "agent8_source_turnover", "official_turnover",
                       "official_evidence_sha256", "verdict"],
                   [{"symbol": "AAA", "security_id": "1",
                     "trade_date": "2024-01-02",
                     "agent8_source_turnover": "200",
                     "official_turnover": "100",
                     "official_evidence_sha256": "x",
                     "verdict": "EXACT_AGREE"}])
        with self.assertRaisesRegex(ValueError, "not_equal"):
            prop.load_corroboration(p)

    def test_corroboration_missing_agent8_amount_rejected(self):
        p = self.dir / "c.csv"
        _write_csv(p, ["symbol", "security_id", "trade_date",
                       "official_turnover", "verdict"],
                   [{"symbol": "AAA", "security_id": "1",
                     "trade_date": "2024-01-02",
                     "official_turnover": "100",
                     "verdict": "EXACT_AGREE"}])
        with self.assertRaises(ValueError):
            prop.load_corroboration(p)

    def test_duplicate_corroboration_key_rejected(self):
        row = {"symbol": "AAA", "security_id": "1",
               "trade_date": "2024-01-02",
               "agent8_source_turnover": "100",
               "official_turnover": "100",
               "official_evidence_sha256": "x",
               "verdict": "EXACT_AGREE"}
        p = self.dir / "c.csv"
        _write_csv(p, list(row), [row, dict(row)])
        with self.assertRaises(ValueError):
            prop.load_corroboration(p)

    def test_unknown_floorsheet_source_rejected(self):
        p = self.dir / "i.jsonl"
        p.write_text(json.dumps({
            "symbol": "AAA", "trade_date": "2024-01-02",
            "source": "madeup", "turnover": "1", "rows": 1}) + "\n")
        with self.assertRaises(ValueError):
            prop.load_fs_index([p])

    def test_duplicate_floorsheet_key_rejected(self):
        row = {"symbol": "AAA", "trade_date": "2024-01-02",
               "source": "kaggle", "turnover": "1", "rows": 1}
        p = self.dir / "i.jsonl"
        p.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n")
        with self.assertRaises(ValueError):
            prop.load_fs_index([p])

    def test_non_decimal_floorsheet_rejected(self):
        p = self.dir / "i.jsonl"
        p.write_text(json.dumps({
            "symbol": "AAA", "trade_date": "2024-01-02",
            "source": "kaggle", "turnover": "NaN", "rows": 1}) + "\n")
        with self.assertRaises(ValueError):
            prop.load_fs_index([p])

    def test_verified_fs_index_digest_binding(self):
        p = self.dir / "i.jsonl"
        p.write_text(json.dumps({
            "symbol": "AAA", "trade_date": "2024-01-02",
            "source": "kaggle", "turnover": "1", "rows": 1}) + "\n")
        good = prop.sha256_file(p)
        idx, digests = prop.verified_fs_index([p], [good])
        self.assertIn(("AAA", "2024-01-02"), idx)
        self.assertEqual(digests[str(p)], good)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            prop.verified_fs_index([p], ["0" * 64])
        with self.assertRaisesRegex(ValueError, "count"):
            prop.verified_fs_index([p], [])
        with self.assertRaisesRegex(ValueError, "count"):
            prop.verified_fs_index([p], [good, good])


class ClassifyTests(unittest.TestCase):
    def _fs(self, **kw):
        slot = {}
        for src, val in kw.items():
            slot[src] = (prop.dec(val), 3)
        return slot

    def test_missing_never_gets_value(self):
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_MISSING", {}, {}, {})
        self.assertEqual(rec["turnover_status"], "MISSING")
        self.assertEqual(rec["turnover_value"], "")

    def test_missing_single_floorsheet_source_no_candidate(self):
        fsidx = {("AAA", "2024-01-02"): self._fs(kaggle="100")}
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_MISSING", {}, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "MISSING")
        self.assertEqual(rec["floorsheet_candidate"], "")

    def test_missing_two_agreeing_sources_candidate_only(self):
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100.0", hf="100")}
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_MISSING", {}, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "MISSING")
        self.assertEqual(rec["turnover_value"], "")
        self.assertEqual(rec["floorsheet_candidate"], "100")

    def test_missing_conflicting_sources_no_candidate(self):
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100", hf="200")}
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_MISSING", {}, {}, fsidx)
        self.assertEqual(rec["floorsheet_candidate"], "")

    def test_bijection_violation_fails_closed(self):
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            {}, {}, {})
        self.assertEqual(rec["turnover_status"], "BIJECTION_VIOLATION")
        self.assertEqual(rec["turnover_value"], "")

    def test_corroborated_official_exact(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100.00")}
        corr = {key: prop.dec("100")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, corr, {})
        self.assertEqual(rec["turnover_status"], "CORROBORATED_OFFICIAL")
        self.assertEqual(rec["turnover_value"], "100")

    def test_corroboration_conflict(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        corr = {key: prop.dec("101")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, corr, {})
        self.assertEqual(rec["turnover_status"],
                         "CORROBORATION_CONFLICT")

    def test_floorsheet_single_agreement(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        fsidx = {("AAA", "2024-01-02"): self._fs(kaggle="100.0")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(rec["turnover_status"],
                         "CORROBORATED_FLOORSHEET")

    def test_floorsheet_conflict_when_disagree(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="200", hf="100")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        # hf agrees -> corroborated, kaggle conflict recorded in sources
        self.assertEqual(rec["turnover_status"],
                         "CORROBORATED_FLOORSHEET")
        fsidx2 = {("AAA", "2024-01-02"):
                  self._fs(kaggle="200", hf="300")}
        rec2 = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                             side, {}, fsidx2)
        self.assertEqual(rec2["turnover_status"], "FLOORSHEET_CONFLICT")

    def test_rounding_variance_not_agreement(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100.6")}
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100.55", hf="100.55",
                          chukul="100.55")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "ROUNDING_VARIANCE")

    def test_rounding_requires_mutual_consistency(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100.6")}
        # sources disagree with each other -> not rounding variance
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100.55", hf="105.55")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "FLOORSHEET_CONFLICT")

    def test_large_variance_is_conflict(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="101", hf="101")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "FLOORSHEET_CONFLICT")

    def test_floorsheet_detail_kept_for_corroborated_rows(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="200", hf="100")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(rec["turnover_status"], "CORROBORATED_FLOORSHEET")
        self.assertEqual(rec["floorsheet_detail"], "hf=100;kaggle=200")
        self.assertEqual(rec["floorsheet_verdicts"], "hf=EXACT_AGREE;kaggle=CONFLICT")
        corr = {key: prop.dec("100")}
        rec2 = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                             side, corr, fsidx)
        self.assertEqual(rec2["turnover_status"], "CORROBORATED_OFFICIAL")
        self.assertEqual(rec2["floorsheet_detail"], "hf=100;kaggle=200")
        self.assertEqual(rec2["floorsheet_verdicts"], "hf=EXACT_AGREE;kaggle=CONFLICT")

    def test_rounding_and_conflict_verdicts_retained_per_source(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100.6")}
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100.55", hf="100.55", chukul="102")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, fsidx)
        self.assertEqual(
            rec["floorsheet_detail"],
            "chukul=102;hf=100.55;kaggle=100.55")
        self.assertEqual(
            rec["floorsheet_verdicts"],
            "chukul=CONFLICT;hf=CONFLICT;kaggle=CONFLICT")

    def test_missing_record_detail_is_not_misrepresented_as_comparison(self):
        fsidx = {("AAA", "2024-01-02"):
                 self._fs(kaggle="100", hf="100")}
        rec = prop.classify(("AAA", "1", "2024-01-02"),
                            "SOURCE_TURNOVER_MISSING", {}, {}, fsidx)
        self.assertEqual(rec["floorsheet_detail"], "hf=100;kaggle=100")
        self.assertEqual(
            rec["floorsheet_verdicts"],
            "hf=NO_SIDECAR_COMPARISON;kaggle=NO_SIDECAR_COMPARISON")


    def test_single_source_default(self):
        key = ("AAA", "1", "2024-01-02")
        side = {key: prop.dec("100")}
        rec = prop.classify(key, "SOURCE_TURNOVER_PRESENT_NOT_CARRIED",
                            side, {}, {})
        self.assertEqual(rec["turnover_status"], "SINGLE_SOURCE")
        self.assertEqual(rec["turnover_value"], "100")



class BijectionValidationTests(unittest.TestCase):
    def test_exact_eligible_ledger_sidecar_bijection(self):
        ledger = [
            ("AAA", "1", "2024-01-02", "SOURCE_TURNOVER_MISSING"),
            ("BBB", "2", "2024-01-03", "SOURCE_TURNOVER_PRESENT_NOT_CARRIED"),
        ]
        sidecar = {("BBB", "2", "2024-01-03"): prop.dec("10")}
        result = prop.validate_ledger_sidecar_bijection(ledger, sidecar)
        self.assertEqual(result["ledger_keys"], 2)
        self.assertEqual(result["eligible_keys"], 1)
        self.assertEqual(result["sidecar_keys"], 1)

    def test_missing_eligible_sidecar_key_rejected(self):
        ledger = [("AAA", "1", "2024-01-02",
                   "SOURCE_TURNOVER_PRESENT_NOT_CARRIED")]
        with self.assertRaisesRegex(ValueError, "missing_sidecar=1"):
            prop.validate_ledger_sidecar_bijection(ledger, {})

    def test_sidecar_key_on_missing_ledger_row_rejected(self):
        ledger = [("AAA", "1", "2024-01-02", "SOURCE_TURNOVER_MISSING")]
        sidecar = {("AAA", "1", "2024-01-02"): prop.dec("10")}
        with self.assertRaisesRegex(ValueError, "unexpected_sidecar=1"):
            prop.validate_ledger_sidecar_bijection(ledger, sidecar)

    def test_duplicate_ledger_key_rejected(self):
        row = ("AAA", "1", "2024-01-02",
               "SOURCE_TURNOVER_PRESENT_NOT_CARRIED")
        with self.assertRaisesRegex(ValueError, "duplicate_ledger_key"):
            prop.validate_ledger_sidecar_bijection([row, row],
                                                   {row[:3]: prop.dec("10")})



class AtomicPublicationTests(unittest.TestCase):
    def test_atomic_write_replaces_complete_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "overlay.csv"
            path.write_text("old,partial")
            prop.atomic_write_text(path, "new,complete\n")
            self.assertEqual(path.read_text(), "new,complete\n")
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()),
                             ["overlay.csv"])


class OverlayIntegrityTests(unittest.TestCase):
    def test_sidecar_orphan_surfaced(self):
        ledger = [("AAA", "1", "2024-01-02",
                   "SOURCE_TURNOVER_MISSING")]
        sidecar = {("AAA", "1", "2024-01-03"): prop.dec("5")}
        out, counts, orphans = prop.build_overlay(
            ledger, sidecar, {}, {}, "deadbeef")
        self.assertEqual(orphans, [("AAA", "1", "2024-01-03")])
        self.assertEqual(counts["MISSING"], 1)

    def test_overlay_row_count_equals_ledger(self):
        ledger = [("A", "1", "2024-01-01",
                   "SOURCE_TURNOVER_MISSING"),
                  ("B", "2", "2024-01-02",
                   "SOURCE_TURNOVER_PRESENT_NOT_CARRIED")]
        sidecar = {("B", "2", "2024-01-02"): prop.dec("7")}
        out, counts, orphans = prop.build_overlay(
            ledger, sidecar, {}, {}, "x")
        self.assertEqual(len(out), 2)
        self.assertFalse(orphans)
        self.assertEqual(counts["SINGLE_SOURCE"], 1)


class FloorsheetIndexInvalidAmountTests(unittest.TestCase):
    def test_invalid_amount_withholds_aggregate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fs_dir = root / "staging" / "nepse_historical_floorsheet" / "2024"
            fs_dir.mkdir(parents=True)
            (fs_dir / "2024_01_02_floorsheet.csv").write_text(
                "Symbol,Amount\nAAA,100\nAAA,NaN\nBBB,50\n")
            _write_csv(root / "sidecar.csv",
                       ["symbol", "security_id", "trade_date", "turnover"],
                       [{"symbol": "AAA", "security_id": "1",
                         "trade_date": "2024-01-02", "turnover": "999"},
                        {"symbol": "BBB", "security_id": "2",
                         "trade_date": "2024-01-02", "turnover": "999"}])
            _write_csv(root / "ledger.csv",
                       ["symbol", "security_id", "trade_date",
                        "turnover_evidence"],
                       [{"symbol": "AAA", "security_id": "1",
                         "trade_date": "2024-01-02",
                         "turnover_evidence": "SOURCE_TURNOVER_MISSING"},
                        {"symbol": "BBB", "security_id": "2",
                         "trade_date": "2024-01-02",
                         "turnover_evidence": "SOURCE_TURNOVER_MISSING"}])
            out = root / "index.jsonl"
            argv = ["fsi", "--staging", str(root / "staging"),
                    "--sidecar", str(root / "sidecar.csv"),
                    "--ledger", str(root / "ledger.csv"),
                    "--source", "kaggle", "--out", str(out)]
            with patch.object(sys, "argv", argv):
                self.assertEqual(fsi.main(), 0)
            rows = [json.loads(line) for line in out.read_text().splitlines()]
            by_sym = {r["symbol"]: r for r in rows}
            self.assertNotIn("AAA", by_sym)
            self.assertEqual(by_sym["BBB"]["turnover"], "50")

    def test_chukul_json_fraction_precision(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "d.json"
            path.write_text('[{"symbol":"AAA","amount":123456789.123456789}]')
            rows = list(fsi.iter_chukul(path))
            self.assertEqual(len(rows), 1)
            self.assertEqual(str(rows[0][1]), "123456789.123456789")


if __name__ == "__main__":
    unittest.main()
