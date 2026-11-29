import csv
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import lifecycle_baseline

COMMIT = "01ce8e7f35d9af2f5632d26836de881aadae02de"
REPO = "jaljala044/nepse-elite-ai-scanner-pro"
REAL_MANIFEST = Path(__file__).with_name("evidence") / "pr469_baseline_manifest.json"
ROOT = Path(__file__).parent


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def csv_bytes(rows, fields):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields)
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def json_bytes(value):
    return json.dumps(value, separators=(",", ":")).encode()


class Fixture:
    def __init__(self, root):
        self.root = Path(root)
        self.artifacts = {}

    def put(self, name, data):
        if isinstance(data, str):
            data = data.encode()
        rel = Path("baseline") / name
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.artifacts[name] = {
            "local_path": rel.as_posix(),
            "source_path": rel.as_posix(),
            "sha256": sha256(data),
            "commit": COMMIT,
            "repository": REPO,
        }
        return data

    def manifest(self, expected):
        artifact_names = {
            "lifecycle": "lifecycle.csv",
            "sessions": "sessions.csv",
            "events": "events.csv",
            "classification_parsed": "classification.json",
            "classification_sha256sums": "classification.SHA256SUMS",
            "classification_capture_report": "classification-report.json",
            "chukul_sha256sums": "chukul.SHA256SUMS",
            "chukul_capture_report": "chukul-report.json",
            "price_volume_sha256sums": "price.SHA256SUMS",
            "price_volume_capture_report": "price-report.json",
            "holiday_api_audit": "holiday.json",
        }
        return {
            "schema_version": 1,
            "baseline_id": "fixture",
            "integrated_at_utc": "2026-11-29T00:00:00Z",
            "upstream": {"repository": REPO, "pull_request": 469, "head_commit": COMMIT},
            "artifacts": {key: self.artifacts[filename] for key, filename in artifact_names.items()},
            "expected": expected,
        }


def minimal_fixture(root):
    f = Fixture(root)
    price_hash = sha256(b"price-body-2024-01-02")
    price_day = {
        "business_date": "2024-01-02",
        "filename": "2024-01-02-response-body.bin",
        "http_status": 200,
        "origin_verified": True,
        "response_sha256": price_hash,
        "response_bytes": 10,
        "retrieved_at_utc": "2026-11-29T00:00:00Z",
        "row_count": 5,
    }
    price_report = {
        "source_id": "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY",
        "retrieved_at_utc": "2026-11-29T00:00:00Z",
        "day_reports": [price_day],
        "days_captured": 1,
        "request_errors": [],
        "calendar_claims_promoted": False,
        "canonical_promotion_allowed": False,
    }
    f.put("price-report.json", json_bytes(price_report))
    f.put("price.SHA256SUMS", f"{price_hash}  2024-01-02-response-body.bin\n")

    lifecycle = [{
        "security_id": "1", "symbol": "AAA", "instrument_type": "equity",
        "valid_from": "2024-01-02", "valid_to": "", "target_in_scope": "true",
        "valid_from_evidence_status": "verified_primary_notice",
        "valid_from_evidence_uri": "https://example.com/notice",
        "valid_from_evidence_note": "fixture notice",
    }]
    f.put("lifecycle.csv", csv_bytes(lifecycle, sorted(lifecycle_baseline.LIFECYCLE_FIELDS)))

    sessions = [{
        "date": "2024-01-02", "status": "verified_open",
        "source_id": "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY",
        "evidence_uri": "https://nepalstock.com.np/api/nots/price-volume-history",
        "raw_evidence_sha256": price_hash,
        "published_at": "", "retrieved_at_utc": "2026-11-29T00:00:00Z",
        "verified_at_utc": "2026-11-29T00:00:00Z", "scope": "all_securities",
        "notes": "fixture verified open",
    }]
    f.put("sessions.csv", csv_bytes(sessions, sorted(lifecycle_baseline.SESSION_FIELDS)))
    f.put("events.csv", csv_bytes([], sorted(lifecycle_baseline.EVENT_FIELDS)))

    classification = [{
        "id": 1, "symbol": "AAA", "permittedToTrade": "Y", "activeStatus": "A",
        "instrumentType": {"code": "EQ"}, "tradingStartDate": "2024-01-02",
    }]
    f.put("classification.json", json_bytes(classification))
    cls_hash = sha256(b"classification-page")
    f.put("classification.SHA256SUMS", f"{cls_hash}  page-000-response-body.bin\n")
    classification_report = {
        "source_id": "NEPSE_OFFICIAL_SECURITY_CLASSIFICATION",
        "retrieved_at_utc": "2026-11-29T00:00:00Z",
        "pages_captured": 1,
        "row_count": 1,
        "unique_symbol_count": 1,
        "duplicate_symbol_count": 0,
        "request_errors": [],
        "calendar_claims_promoted": False,
        "canonical_promotion_allowed": False,
        "page_reports": [{
            "filename": "page-000-response-body.bin",
            "http_status": 200,
            "origin_verified": True,
            "response_sha256": cls_hash,
            "response_bytes": 10,
        }],
    }
    f.put("classification-report.json", json_bytes(classification_report))

    chukul_hash = sha256(b"chukul-AAA")
    f.put("chukul.SHA256SUMS", f"{chukul_hash}  symbols/AAA.json\n")
    chukul_report = {
        "source_id": "CHUKUL_HISTORYDATA_UNADJUSTED",
        "retrieved_at_utc": "2026-11-29T00:00:00Z",
        "symbol_count": 1,
        "symbols_with_bars": 1,
        "request_errors": [],
        "calendar_claims_promoted": False,
        "canonical_promotion_allowed": False,
        "page_reports": [{
            "symbol": "AAA", "filename": "symbols/AAA.json", "http_status": 200,
            "origin_verified": True, "response_sha256": chukul_hash,
            "response_bytes": 10, "first_bar_date": "2024-01-02",
            "last_bar_date": "2024-01-02", "retrieved_at_utc": "2026-11-29T00:00:00Z",
        }],
    }
    f.put("chukul-report.json", json_bytes(chukul_report))

    holiday = {
        "source_id": "NEPSE_OFFICIAL_HOLIDAY_API",
        "summary": {
            "years_captured": 0, "failed_years": 0, "all_http_200": True,
            "canonical_promotion_allowed": False,
        },
        "years": [],
    }
    f.put("holiday.json", json_bytes(holiday))

    expected = {
        "lifecycle_rows": 1,
        "lifecycle_status_counts": {"verified_primary_notice": 1},
        "classification_rows": 1,
        "calendar_rows": 1,
        "calendar_status_counts": {"verified_open": 1},
        "event_rows": 0,
        "first_executed_trade_events": 0,
        "chukul_symbol_payloads": 1,
        "price_volume_day_reports": 1,
        "holiday_api_years": 0,
        "admitted_records": 0,
    }
    return f, f.manifest(expected)


class LifecycleBaselineTests(unittest.TestCase):
    def test_real_pr469_baseline_validates_after_kmcdb_correction(self):
        report = lifecycle_baseline.validate(REAL_MANIFEST, ROOT)
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["counts"]["lifecycle_verified"], 202)
        self.assertEqual(report["counts"]["lifecycle_unverified"], 79)
        self.assertEqual(report["counts"]["calendar_rows"], 4120)
        self.assertEqual(report["admission"]["admitted_records"], 0)
        self.assertEqual(report["admission"]["status"], "BLOCKED_PENDING_INDEPENDENT_REVIEW")

    def test_lifecycle_start_missing_calendar_session_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture, manifest = minimal_fixture(tmp)
            sessions = [{
                "date": "2024-01-03", "status": "verified_open",
                "source_id": "NEPSE_OFFICIAL_PRICE_VOLUME_HISTORY",
                "evidence_uri": "https://nepalstock.com.np/api/nots/price-volume-history",
                "raw_evidence_sha256": sha256(b"price-body-2024-01-02"),
                "published_at": "", "retrieved_at_utc": "2026-11-29T00:00:00Z",
                "verified_at_utc": "2026-11-29T00:00:00Z", "scope": "all_securities",
                "notes": "fixture verified open",
            }]
            fixture.put("sessions.csv", csv_bytes(sessions, sorted(lifecycle_baseline.SESSION_FIELDS)))
            manifest = fixture.manifest(manifest["expected"])
            manifest_path = Path(tmp) / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            report = lifecycle_baseline.validate(manifest_path, tmp)
        self.assertFalse(report["valid"])
        self.assertIn("lifecycle_start_missing_calendar_session_AAA", report["errors"])
        self.assertEqual(report["admission"]["admitted_records"], 0)

    def test_minimal_valid_baseline_never_admits_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture, manifest = minimal_fixture(tmp)
            manifest_path = Path(tmp) / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            report = lifecycle_baseline.validate(manifest_path, tmp)
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["admission"]["admitted_records"], 0)
        self.assertEqual(report["admission"]["status"], "BLOCKED_PENDING_INDEPENDENT_REVIEW")

    def test_tampered_artifact_hash_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture, manifest = minimal_fixture(tmp)
            lifecycle_path = Path(tmp) / "baseline" / "lifecycle.csv"
            lifecycle_path.write_bytes(lifecycle_path.read_bytes() + b"\n")
            manifest_path = Path(tmp) / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                lifecycle_baseline.validate(manifest_path, tmp)

    def test_unverified_lifecycle_cannot_claim_verified_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture, manifest = minimal_fixture(tmp)
            lifecycle_path = Path(tmp) / "baseline" / "lifecycle.csv"
            rows = list(csv.DictReader(io.StringIO(lifecycle_path.read_text())))
            rows[0]["valid_from_evidence_status"] = "unverified"
            out = io.StringIO()
            writer = csv.DictWriter(out, fieldnames=sorted(lifecycle_baseline.LIFECYCLE_FIELDS))
            writer.writeheader()
            writer.writerows(rows)
            lifecycle_path.write_text(out.getvalue())
            manifest["artifacts"]["lifecycle"]["sha256"] = sha256(lifecycle_path.read_bytes())
            manifest_path = Path(tmp) / "manifest.json"
            manifest_path.write_text(json.dumps(manifest))
            report = lifecycle_baseline.validate(manifest_path, tmp)
        self.assertFalse(report["valid"])
        self.assertIn("lifecycle_row_0_AAA_invalid", report["errors"])
        self.assertEqual(report["admission"]["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
