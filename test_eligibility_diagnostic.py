import hashlib
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from tools.historical_gap_audit import eligibility_diagnostic as diagnostic
from tools.historical_gap_audit.eligibility_diagnostic import (diagnose, normalize_blockers, git_blob_sha1, git_blob_sha1_bytes, load_verified_input, validate_report_targets, _write_csv_temp, _write_text_temp)


def ledger():
    return [{
        "symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
        "identity": "VERIFIED", "lifecycle": "VERIFIED", "session": "VERIFIED",
        "source_bytes": "VERIFIED", "source_provenance": "VERIFIED",
        "price_basis": "RAW_UNADJUSTED", "ca_clearance": "UNVERIFIED",
        "point_in_time": "UNVERIFIED", "admission_authority": "VERIFIED",
        "raw_price_eligible": "VERIFIED", "raw_price_authenticated": "VERIFIED",
        "adjusted_series_eligible": "UNVERIFIED", "eligible": "BLOCKED",
    }]


def gates():
    return [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
             "gate": g, "status": "PASS", "blocker_code": "NONE"}
            for g in ("CORPORATE_ACTION", "PIT", "ADJUSTED_SERIES")]


class EligibilityDiagnosticTests(unittest.TestCase):
    def test_field_certification_separate_from_admission(self):
        overlay = [dict(symbol='AAA', security_id='1', trade_date='2025-01-02',
                        turnover_status='MISSING', floorsheet_sources='chukul;hf',
                        floorsheet_candidate='100', floorsheet_detail='chukul=100;hf=100')]
        rows, summary = diagnose(ledger(), [], overlay, gates())
        self.assertEqual(rows[0]['raw_ohlc_evidence'], 'LEDGER_RAW_PRICE_VERIFIED')
        self.assertEqual(rows[0]['raw_volume_evidence'], 'UNVERIFIED')
        self.assertEqual(rows[0]['turnover_value_evidence'], 'MATCHED_LINEAGE_UNVERIFIED')
        self.assertEqual(summary['value_certification_counts']['turnover_value_evidence'], {'MATCHED_LINEAGE_UNVERIFIED': 1})
        self.assertEqual(rows[0]['admission_status_after'], 'BLOCKED')
        self.assertEqual(summary['admitted_records'], 0)
        overlay[0]['floorsheet_detail'] = 'chukul=100;hf=101'
        rows, _ = diagnose(ledger(), [], overlay, gates())
        self.assertEqual(rows[0]['turnover_value_evidence'], 'CONFLICT_HOLD')
        overlay[0]['floorsheet_detail'] = 'chukul=100;chukul=100'
        rows, _ = diagnose(ledger(), [], overlay, gates())
        self.assertEqual(rows[0]['turnover_value_evidence'], 'INVALID_EVIDENCE_HOLD')

    def test_p275_official_ca_evidence_maps_to_exact_ledger_date_without_clearance(self):
        ca = [{"symbol": "AAA", "event_date": "2025-01-02",
               "verdict": "OFFICIAL_NEWS_CORROBORATED", "news_published_date": "2024-12-20",
               "days_offset": "13", "news_headline": "Book close notice",
               "bonus_pct_extracted": "10", "right_ratio_extracted": "",
               "book_close_dates": "2025-01-02", "news_file": "official.pdf"}]
        rows, summary = diagnose(ledger(), [], [], gates(), ca_evidence=ca)
        self.assertEqual(rows[0]["ca_evidence_verdict"], "OFFICIAL_NEWS_CORROBORATED")
        self.assertEqual(rows[0]["ca_news_published_date"], "2024-12-20")
        self.assertIn("CA_EVIDENCE:OFFICIAL_NEWS_CORROBORATED_REVIEW_ONLY", rows[0]["blockers"])
        self.assertIn("CA_CLEARANCE:UNVERIFIED", rows[0]["blockers"])
        self.assertEqual(summary["ca_evidence_matched_to_unique_ledger_rows"], 1)

    def test_unmatched_ca_event_does_not_clear_or_attach_to_wrong_security(self):
        ca = [{"symbol": "ZZZ", "event_date": "2025-01-02",
               "verdict": "OFFICIAL_NEWS_CORROBORATED"}]
        rows, summary = diagnose(ledger(), [], [], gates(), ca_evidence=ca)
        self.assertEqual(rows[0]["ca_evidence_verdict"], "")
        self.assertEqual(summary["ca_evidence_unmatched"], 1)

    def test_duplicate_ca_symbol_date_rejected(self):
        ca = [{"symbol": "AAA", "event_date": "2025-01-02", "verdict": "OFFICIAL_NEWS_CORROBORATED"},
              {"symbol": "AAA", "event_date": "2025-01-02", "verdict": "OFFICIAL_NEWS_CORROBORATED"}]
        with self.assertRaisesRegex(ValueError, "duplicate CA evidence symbol/date"):
            diagnose(ledger(), [], [], gates(), ca_evidence=ca)

    def test_ca_unmatched_event_reports_symbol_and_nearest_date_without_fuzzy_join(self):
        ca = [{"symbol": "AAA", "event_date": "2025-01-04",
               "verdict": "OFFICIAL_NEWS_CORROBORATED", "news_published_date": "2024-12-20"}]
        rows, summary = diagnose(ledger(), [], [], gates(), ca_evidence=ca)
        self.assertEqual(rows[0]["ca_evidence_verdict"], "")
        record = summary["ca_evidence_unmatched_records"][0]
        self.assertEqual(record["match_status"], "SYMBOL_FOUND_DATE_NOT_IN_LEDGER")
        self.assertEqual(record["candidate_security_ids"], "1")
        self.assertEqual(record["nearest_prior_trade_date"], "2025-01-02")
        self.assertEqual(record["prior_calendar_days"], 2)
        self.assertEqual(record["nearest_next_trade_date"], "")

    def test_ca_symbol_absent_from_ledger_is_classified(self):
        ca = [{"symbol": "ZZZ", "event_date": "2025-01-02",
               "verdict": "OFFICIAL_NEWS_CORROBORATED"}]
        rows, summary = diagnose(ledger(), [], [], gates(), ca_evidence=ca)
        self.assertEqual(summary["ca_evidence_unmatched_records"][0]["match_status"], "SYMBOL_NOT_IN_LEDGER")
        self.assertEqual(summary["ca_evidence_unmatched_records"][0]["candidate_security_ids"], "")

    def test_ca_ambiguous_exact_date_lists_all_security_ids(self):
        records = ledger() + [{**ledger()[0], "security_id": "2"}]
        ca = [{"symbol": "AAA", "event_date": "2025-01-02",
               "verdict": "OFFICIAL_NEWS_CORROBORATED"}]
        rows, summary = diagnose(records, [], [], gates() + [
            {"symbol": "AAA", "security_id": "2", "trade_date": "2025-01-02",
             "gate": g, "status": "PASS", "blocker_code": "NONE"}
            for g in ("CORPORATE_ACTION", "PIT", "ADJUSTED_SERIES")
        ], ca_evidence=ca)
        self.assertEqual(summary["ca_evidence_ambiguous_records"][0]["candidate_security_ids"], "1|2")
        self.assertEqual(summary["ca_evidence_ambiguous_records"][0]["match_status"],
                         "MULTIPLE_LEDGER_SECURITY_IDS_FOR_SYMBOL_DATE")

    def test_existing_p0ca_mapping_is_accepted_as_gate_register(self):
        source = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                   "ca_clearance": "UNVERIFIED", "point_in_time": "UNVERIFIED",
                   "adjusted_series_eligible": "UNVERIFIED"}]
        rows, _ = diagnose(ledger(), [], [], normalize_blockers(source))
        for gate in ("CORPORATE_ACTION:UNVERIFIED", "PIT:UNVERIFIED",
                     "ADJUSTED_SERIES:UNVERIFIED"):
            self.assertIn(gate, rows[0]["blockers"])

    def test_clear_record_is_not_admitted(self):
        row = ledger()[0]
        row.update(ca_clearance="VERIFIED", point_in_time="VERIFIED",
                   adjusted_series_eligible="NOT_APPLICABLE")
        side = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02", "turnover": "100"}]
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "CORROBORATED_OFFICIAL", "turnover_value": "100", "sidecar_sha256": "abc"}]
        rows, summary = diagnose([row], side, overlay, gates(), "abc")
        self.assertEqual(rows[0]["recovery_cohort"], "CANONICAL_TURNOVER_CORROBORATED")
        self.assertEqual(rows[0]["eligibility_result"], "DIAGNOSTIC_CLEAR_REQUIRES_INDEPENDENT_REVIEW")
        self.assertEqual(rows[0]["admission_status_before"], "BLOCKED")
        self.assertEqual(rows[0]["admission_status_after"], "BLOCKED")
        self.assertFalse(summary["admission_status_mutated"])
        self.assertEqual(summary["admitted_records"], 0)
        self.assertEqual(summary["diagnostic_clear_candidates"], 1)
        self.assertEqual(summary["blocked_records"], 0)
        self.assertEqual(summary["admission_status_before_counts"], {"BLOCKED": 1})
        self.assertEqual(summary["admission_status_after_counts"], {"BLOCKED": 1})

    def test_missing_external_gate_rows_are_blockers(self):
        rows, _ = diagnose(ledger(), [], [], [], "unused")
        for gate in ("CORPORATE_ACTION", "PIT", "ADJUSTED_SERIES"):
            self.assertIn(gate + ":REGISTER_ROW_MISSING", rows[0]["blockers"])

    def test_explicit_corporate_action_blocker_is_retained(self):
        b = gates()
        b[0].update(status="BLOCKED", blocker_code="CA_TERMS_UNVERIFIED")
        rows, _ = diagnose(ledger(), [], [], b)
        self.assertIn("CORPORATE_ACTION:CA_TERMS_UNVERIFIED", rows[0]["blockers"])

    def test_overlay_sidecar_hash_mismatch_blocks(self):
        side = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02", "turnover": "100"}]
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "CORROBORATED_OFFICIAL", "turnover_value": "100", "sidecar_sha256": "wrong"}]
        rows, _ = diagnose(ledger(), side, overlay, gates(), "expected")
        self.assertIn("TURNOVER:SIDECAR_HASH_MISMATCH", rows[0]["blockers"])

    def test_unverified_overlay_does_not_pass(self):
        side = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02", "turnover": "100"}]
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "UNVERIFIED", "sidecar_sha256": "abc"}]
        rows, _ = diagnose(ledger(), side, overlay, gates(), "abc")
        self.assertIn("TURNOVER:UNVERIFIED", rows[0]["blockers"])

    def test_missing_multi_source_candidate_is_not_admitted(self):
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "MISSING", "floorsheet_sources": "chukul;hf",
                    "floorsheet_candidate": "100", "floorsheet_detail": "chukul=100;hf=100",
                    "sidecar_sha256": "abc"}]
        rows, _ = diagnose(ledger(), [], overlay, gates())
        self.assertEqual(rows[0]["turnover_recovery_cohort"], "MULTI_SOURCE_EXACT_CANDIDATE_NOT_IMPORTED")
        self.assertIn("TURNOVER:MULTI_SOURCE_CANDIDATE_NOT_IMPORTED", rows[0]["blockers"])

    def test_missing_conflicting_sources_beat_candidate_cohort(self):
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "MISSING", "floorsheet_sources": "chukul;hf",
                    "floorsheet_candidate": "100", "floorsheet_detail": "chukul=100;hf=101",
                    "sidecar_sha256": "abc"}]
        rows, _ = diagnose(ledger(), [], overlay, gates())
        self.assertEqual(rows[0]["turnover_recovery_cohort"], "MULTI_SOURCE_CONFLICT_REVIEW")
        self.assertIn("TURNOVER:MULTI_SOURCE_CONFLICT", rows[0]["blockers"])

    def test_missing_conflicting_sources_are_separated(self):
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "MISSING", "floorsheet_sources": "chukul;hf",
                    "floorsheet_candidate": "", "floorsheet_detail": "chukul=100;hf=200",
                    "sidecar_sha256": "abc"}]
        rows, _ = diagnose(ledger(), [], overlay, gates())
        self.assertEqual(rows[0]["turnover_recovery_cohort"], "MULTI_SOURCE_CONFLICT_REVIEW")

    def test_missing_single_source_is_separated(self):
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "MISSING", "floorsheet_sources": "kaggle",
                    "floorsheet_candidate": "", "floorsheet_detail": "kaggle=100",
                    "sidecar_sha256": "abc"}]
        rows, _ = diagnose(ledger(), [], overlay, gates())
        self.assertEqual(rows[0]["turnover_recovery_cohort"], "SINGLE_SOURCE_ONLY")

    def test_missing_no_source_is_separated(self):
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "MISSING", "floorsheet_sources": "",
                    "floorsheet_candidate": "", "floorsheet_detail": "",
                    "sidecar_sha256": "abc"}]
        rows, _ = diagnose(ledger(), [], overlay, gates())
        self.assertEqual(rows[0]["turnover_recovery_cohort"], "NO_SOURCE_COVERAGE")

    def test_rounding_variance_is_review_only(self):
        overlay = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02",
                    "turnover_status": "ROUNDING_VARIANCE", "sidecar_sha256": "abc"}]
        rows, _ = diagnose(ledger(), [], overlay, gates())
        self.assertEqual(rows[0]["turnover_recovery_cohort"], "ROUNDING_VARIANCE_REVIEW")
        self.assertIn("TURNOVER:ROUNDING_VARIANCE_REVIEW", rows[0]["blockers"])

    def test_report_targets_reject_input_path_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "ledger.csv"
            source.write_text("evidence")
            with self.assertRaisesRegex(ValueError, "aliases ledger input"):
                validate_report_targets({"ledger": source}, source, root / "reports" / "summary.json")

    def test_manifest_named_source_cannot_be_overwritten_by_cli_output(self):
        import json
        from tools.historical_gap_audit import turnover_candidates as tc
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.csv"
            original = b"symbol,security_id,trade_date,amount,low,high,volume\nAAA,1,2025-01-02,100,9,11,10\n"
            source.write_bytes(original)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"schema": "nepse-turnover-input/v1", "sources": [{
                "id": "manifest", "path": source.name,
                "sha256": hashlib.sha256(original).hexdigest(), "rows": 1,
                "columns": {name: name for name in tc.FIELDS},
                "lineage": "fixture", "basis": "RAW_UNADJUSTED", "coverage": "partial",
                "kind": "direct", "cohort": "primary", "revision": "none",
            }]}))
            argv = ["diagnostic"]
            for name in ("ledger", "turnover", "overlay", "blockers", "ca-evidence"):
                argv.extend(["--" + name, str(root / (name + ".csv")), "--" + name + "-sha256", "0" * 64])
            argv.extend(["--candidate-manifest", str(manifest),
                         "--candidate-manifest-sha256", hashlib.sha256(manifest.read_bytes()).hexdigest(),
                         "--candidate-output-dir", str(root / "candidate-report"),
                         "--output", str(source), "--summary", str(root / "summary.json")])
            with patch("sys.argv", argv), patch.object(diagnostic, "load_verified_input") as load:
                with self.assertRaisesRegex(ValueError, "aliases candidate_source_0 input"):
                    diagnostic.main()
                load.assert_not_called()
            self.assertEqual(source.read_bytes(), original)
            self.assertFalse((root / "candidate-report").exists())

    def test_report_targets_reject_symlink_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "ledger.csv"
            alias = root / "alias.csv"
            source.write_text("evidence")
            alias.symlink_to(source)
            with self.assertRaisesRegex(ValueError, "aliases ledger input"):
                validate_report_targets({"ledger": source}, alias, root / "reports" / "summary.json")

    def test_report_targets_reject_hard_link_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "ledger.csv"
            alias = root / "alias.csv"
            source.write_text("evidence")
            os.link(source, alias)
            with self.assertRaisesRegex(ValueError, "aliases ledger input"):
                validate_report_targets({"ledger": source}, alias, root / "reports" / "summary.json")

    def test_report_targets_reject_duplicate_report_destinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            summary = root / "reports" / "summary.json"
            ca_report = summary.parent / "ca_event_reconciliation.csv"
            with self.assertRaisesRegex(ValueError, "must be distinct"):
                validate_report_targets({}, ca_report, summary)

    def test_report_targets_reject_hard_linked_report_destinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reports = root / "reports"
            reports.mkdir()
            summary = reports / "summary.json"
            ca_report = reports / "ca_event_reconciliation.csv"
            output = root / "records.csv"
            ca_report.write_text("existing report")
            os.link(ca_report, output)
            with self.assertRaisesRegex(ValueError, "report paths alias the same file"):
                validate_report_targets({}, output, summary)

    def test_report_targets_allow_distinct_destinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "ledger.csv"
            source.write_text("evidence")
            ca_report = validate_report_targets(
                {"ledger": source}, root / "reports" / "records.csv",
                root / "reports" / "summary.json")
            self.assertEqual(ca_report, root / "reports" / "ca_event_reconciliation.csv")

    def test_verified_input_parses_the_same_bytes_that_were_hashed(self):
        data = b"symbol,security_id,trade_date" + bytes([10]) + b"AAA,1,2025-01-02" + bytes([10])
        digest = hashlib.sha256(data).hexdigest()
        blob = git_blob_sha1_bytes(data)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.csv"
            path.write_bytes(data)
            with patch.dict(diagnostic.SOURCE_PINS, {"ledger": {"git_blob_sha1": blob}}):
                with patch.object(Path, "read_bytes", autospec=True, return_value=data) as read_bytes:
                    rows, actual_digest = load_verified_input("ledger", path, digest)
            self.assertEqual(read_bytes.call_count, 1)
        self.assertEqual(actual_digest, digest)
        self.assertEqual(rows, [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02"}])

    def test_verified_input_rejects_modified_snapshot(self):
        data = b"symbol,security_id,trade_date" + bytes([10]) + b"AAA,1,2025-01-02" + bytes([10])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.csv"
            path.write_bytes(data)
            with patch.dict(diagnostic.SOURCE_PINS, {"ledger": {"git_blob_sha1": git_blob_sha1_bytes(data)}}):
                with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                    load_verified_input("ledger", path, "0" * 64)

    def test_csv_temp_is_removed_when_fsync_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "records.csv"
            with patch.object(diagnostic.os, "fsync", side_effect=OSError("disk sync failed")):
                with self.assertRaisesRegex(OSError, "disk sync failed"):
                    _write_csv_temp(target, [{"a": "1"}], ["a"])
            self.assertEqual(list(root.iterdir()), [])

    def test_text_temp_is_removed_when_fsync_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "summary.json"
            with patch.object(diagnostic.os, "fsync", side_effect=OSError("disk sync failed")):
                with self.assertRaisesRegex(OSError, "disk sync failed"):
                    _write_text_temp(target, "{}")
            self.assertEqual(list(root.iterdir()), [])

    def test_git_blob_sha1_uses_git_object_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.csv"
            data = b"header\\nvalue\\n"
            path.write_bytes(data)
            expected = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            self.assertEqual(git_blob_sha1(path), expected)

    def test_duplicate_ledger_identity_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate canonical ledger identity"):
            diagnose(ledger() * 2, [], [], gates())

    def test_duplicate_turnover_identity_rejected(self):
        side = [{"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02"},
                {"symbol": "AAA", "security_id": "1", "trade_date": "2025-01-02"}]
        with self.assertRaisesRegex(ValueError, "duplicate turnover sidecar key"):
            diagnose(ledger(), side, [], gates())

    def test_orphan_blocker_identity_rejected(self):
        orphan = [{"symbol": "BBB", "security_id": "2", "trade_date": "2025-01-03",
                   "gate": "PIT", "status": "BLOCKED", "blocker_code": "PIT_MISSING"}]
        with self.assertRaisesRegex(ValueError, "keys absent from canonical ledger"):
            diagnose(ledger(), [], [], orphan)

    def test_incomplete_record_identity_rejected(self):
        row = ledger()[0]
        row["security_id"] = ""
        with self.assertRaisesRegex(ValueError, "incomplete record identity"):
            diagnose([row], [], [], [])

    def test_missing_one_gate_is_reported(self):
        rows, summary = diagnose(ledger(), [], [], gates()[:2])
        self.assertIn("ADJUSTED_SERIES:REGISTER_ROW_MISSING", rows[0]["blockers"])
        self.assertEqual(summary["turnover_overlap_counts"]["missing_external_gate_rows"], 1)


if __name__ == "__main__":
    unittest.main()
