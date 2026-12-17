"""Keep daily OHLCV leads separate from contract-level floorsheet admission."""
import csv
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parent
DATES = {"2019-09-12", "2020-07-26", "2020-08-26", "2020-08-30"}


def read_rows(relative_path):
    with (ROOT / relative_path).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class P126OhlcvLeadEvidenceTests(unittest.TestCase):
    def test_sharesansar_audit_leads_are_not_floor_tapes_or_admitted_rows(self):
        rows = read_rows("evidence/p126_daily_ohlcv_leads_2026-12-17.csv")
        self.assertEqual({row["date"] for row in rows}, DATES)
        for row in rows:
            self.assertEqual(
                row["audit_file_sha256"],
                "20a4c50aaa72c55e3b37f382a53db630c3bff4e0c9c4acf1202f419b2f7d22a3",
            )
            self.assertEqual(row["lineage"], "ShareSansar_derived")
            self.assertEqual(row["raw_daily_file_materialized"], "false")
            self.assertEqual(row["source_file_hash_reverified"], "false")
            self.assertEqual(row["floorsheet_status"],
                             "NOT_ESTABLISHED_BY_DAILY_OHLCV_AUDIT")
            self.assertEqual(row["admission_status"],
                             "NOT_ADMITTED_RESEARCH_LEAD_ONLY")
            self.assertEqual(row["row_date_mismatches"], "0")
            self.assertEqual(row["duplicate_symbol_rows"], "0")
            self.assertEqual(row["invalid_value_rows"], "0")

    def test_socrateai_ohlcv_leads_remain_unverified_and_not_independent(self):
        rows = read_rows("evidence/p126_socrateai_ohlcv_leads_2026-12-17.csv")
        self.assertEqual({row["date"] for row in rows}, DATES)
        for row in rows:
            self.assertEqual(row["repository_commit_sha"],
                             "ffcc5c12f25a8344ec4e08fe1ff699301ead7c69")
            self.assertEqual(row["row_count"], row["unique_symbols"])
            self.assertEqual(row["duplicate_symbol_rows"], "0")
            self.assertEqual(row["invalid_ohlc_rows"], "0")
            self.assertEqual(row["source_lineage_status"],
                             "UNVERIFIED_REPOSITORY_SOURCE_ORIGIN")
            self.assertEqual(row["source_rights_status"], "NOT_REVIEWED")
            self.assertEqual(row["independent_corroboration"], "NOT_ESTABLISHED")
            self.assertEqual(row["floorsheet_status"], "NOT_A_FLOORSHEET")
            self.assertEqual(row["admission_status"],
                             "NOT_ADMITTED_RESEARCH_LEAD_ONLY")

    def test_20200726_session_control_remains_candidate_only(self):
        rows = read_rows("evidence/p126_session_control_leads_2026-12-17.csv")
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["date"], "2020-07-26")
        self.assertEqual(row["companies_reported"], "190")
        self.assertEqual(row["shares_reported"], "4500603")
        self.assertEqual(row["turnover_npr_reported"], "1942679380")
        self.assertEqual(row["status"], "DATED_OPEN_CANDIDATE")
        self.assertEqual(row["canonical_approved"], "false")


if __name__ == "__main__":
    unittest.main()
