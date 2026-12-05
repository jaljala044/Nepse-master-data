#!/usr/bin/env python3
"""T06/T09-T12 — regression + adversarial tests for the security-master
runtime service.

Covers: unknown symbols, incorrect/conflicting security IDs, reused
symbols, non-equity instruments, suspended securities, future listings,
invalid/impossible dates, reversed ranges, unsupported instrument
categories, missing calendar sessions, unresolved lifecycle records,
generation pinning, artifact hash verification, ambiguous identities,
BENH certified-filter exclusion, and controlled (non-500) errors.
All fixtures are synthetic tmpdir files — no staging dependency.
"""
import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from security_master_runtime.service import (
    SecurityMasterService, ServiceError)
from security_master_runtime import router

MASTER_HEADER = ["security_id", "symbol", "instrument_class", "isin",
                 "listing_date", "effective_from", "effective_to",
                 "snapshot_active_status", "first_observed_trade",
                 "last_observed_trade", "lifecycle_class",
                 "ticker_sid_conflicts", "evidence"]

ROWS = [
    # ordinary active equity
    ["131", "NABIL", "EQUITY", "NPE025A00004", "1985-11-24",
     "1985-11-24", "", "A", "2024-03-04", "2026-12-03",
     "LISTED_ACTIVE_EVIDENCED", "", "ev"],
    # newly listed equity, g13-unverified (BENH analogue)
    ["9356", "BENH", "EQUITY", "NPE520A00004", "2026-10-13",
     "2026-10-13", "", "A", "2026-10-15", "2026-12-03",
     "LISTED_ACTIVE_EVIDENCED", "", "ev"],
    # delisted equity — delist date unknown, stays PIT member
    ["8038", "JALPA", "EQUITY", "", "", "", "", "D", "", "",
     "DELISTED_SNAPSHOT", "", "ev"],
    # suspended equity
    ["1", "WNLB", "EQUITY", "", "2010-01-01", "2010-01-01", "", "S",
     "2024-01-01", "2026-09-03", "SUSPENDED_SNAPSHOT", "", "ev"],
    # promoter share (non-equity scope)
    ["297", "000011", "PROMOTER_SHARE", "", "", "", "", "I", "", "",
     "INACTIVE_SNAPSHOT", "", "ev"],
    # debenture
    ["9243", "NIMBD90", "DEBENTURE", "", "", "", "", "A", "", "",
     "NON_EQUITY_INSTRUMENT", "", "ev"],
    # unresolved-identity symbol: present but class unknown,
    # ticker_sid_conflicts evidence preserved
    ["9999", "ZZUNKN", "UNCLASSIFIED", "", "", "", "", "",
     "", "", "CLASS_UNRESOLVED", "12345|9999",
     "p349_security_list_all_statuses"],
]

CAL_ROWS = [
    ["2026-12-01", "verified_open", "SRC", "uri", "aa" * 32,
     "", "2026-12-02T00:00:00Z", "2026-12-03T00:00:00Z",
     "all_securities", "n"],
    ["2026-12-02", "verified_open", "SRC", "uri", "bb" * 32,
     "", "2026-12-03T00:00:00Z", "2026-12-03T00:00:00Z",
     "all_securities", "n"],
    # 2026-12-03 intentionally absent — missing session, not a holiday
    ["2026-12-04", "project_accepted_open", "SRC", "uri", "cc" * 32,
     "", "", "", "all_securities", "projected"],
]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.master = root / "master.csv"
        with open(self.master, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(MASTER_HEADER)
            w.writerows(ROWS)
        (root / "master.json").write_text(json.dumps(
            {"generated": "2026-12-04", "admitted_records": 0}))
        self.calendar = root / "cal.csv"
        with open(self.calendar, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["date", "status", "source_id", "evidence_uri",
                        "raw_evidence_sha256", "published_at",
                        "retrieved_at_utc", "verified_at_utc", "scope",
                        "notes"])
            w.writerows(CAL_ROWS)
        self.g13 = root / "g13.json"
        self.g13.write_text(json.dumps(
            {"symbols_still_unverified": ["BENH"],
             "admitted_records": 0}))
        self.expected = {
            "master_csv": sha(self.master),
            "master_json": sha(root / "master.json"),
            "calendar_csv": sha(self.calendar),
            "g13_json": sha(self.g13)}
        self.svc = SecurityMasterService(
            self.master, calendar_csv=self.calendar,
            g13_json=self.g13, master_json=root / "master.json",
            expected_sha256=self.expected)

    def tearDown(self):
        self.td.cleanup()

    def disp(self, method, path, query=None):
        return router.dispatch(self.svc, method, path, query or {})


class TestIdentity(Fixture):
    def test_unknown_symbol_404(self):
        st, b = self.disp("GET", "/v1/securities/NOPE")
        self.assertEqual(st, 404)
        self.assertEqual(b["error"], "UNKNOWN_IDENTITY")

    def test_wrong_security_id_404(self):
        st, b = router.dispatch(
            self.svc, "GET", "/v1/securities/identity",
            {"security_id": ["0000"]})
        self.assertEqual(st, 404)

    def test_conflicting_keys_rejected(self):
        # symbol=NABIL + security_id=9356 -> different rows -> 409
        st, b = router.dispatch(
            self.svc, "GET", "/v1/securities/identity",
            {"symbol": ["NABIL"], "security_id": ["9356"]})
        self.assertEqual(st, 409)
        self.assertEqual(b["error"], "IDENTITY_CONFLICT")

    def test_consistent_keys_accepted(self):
        st, b = router.dispatch(
            self.svc, "GET", "/v1/securities/identity",
            {"symbol": ["NABIL"], "security_id": ["131"],
             "isin": ["NPE025A00004"]})
        self.assertEqual(st, 200)
        self.assertEqual(b["identity"]["symbol"], "NABIL")

    def test_identity_by_isin_case_insensitive(self):
        st, b = self.disp("GET", "/v1/securities/identity",
                          {"isin": ["npe025a00004"]})
        self.assertEqual(st, 200)
        self.assertEqual(b["identity"]["symbol"], "NABIL")

    def test_symbol_reuse_conflicts_preserved(self):
        st, b = self.disp("GET", "/v1/securities/ZZUNKN")
        self.assertEqual(st, 200)
        self.assertEqual(b["identity"]["ticker_sid_conflicts"],
                         "12345|9999")
        self.assertEqual(b["identity"]["instrument_class"],
                         "UNCLASSIFIED")

    def test_ambiguous_duplicate_identity_rejected(self):
        # build a master with a duplicated symbol -> lookups 409
        root = Path(self.td.name)
        dup = root / "dup.csv"
        with open(dup, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(MASTER_HEADER)
            w.writerows(ROWS + [["5555", "NABIL", "EQUITY", "",
                                 "2000-01-01", "2000-01-01", "", "A",
                                 "", "", "LISTED_ACTIVE_EVIDENCED",
                                 "", "ev"]])
        svc = SecurityMasterService(dup)
        self.assertTrue(svc.identity_anomalies)
        with self.assertRaises(ServiceError) as cm:
            svc.identity(symbol="NABIL")
        self.assertEqual(cm.exception.status, 409)
        self.assertEqual(cm.exception.code, "AMBIGUOUS_IDENTITY")


class TestArtifactIntegrity(Fixture):
    def test_hash_mismatch_rejected_at_load(self):
        root = Path(self.td.name)
        bad = dict(self.expected)
        bad["master_csv"] = "0" * 64
        with self.assertRaises(ServiceError) as cm:
            SecurityMasterService(
                self.master, calendar_csv=self.calendar,
                g13_json=self.g13,
                master_json=root / "master.json",
                expected_sha256=bad)
        self.assertEqual(cm.exception.code, "ARTIFACT_HASH_MISMATCH")

    def test_tampered_calendar_rejected(self):
        root = Path(self.td.name)
        cal2 = root / "cal2.csv"
        cal2.write_text(self.calendar.read_text() + "tamper\n")
        with self.assertRaises(ServiceError) as cm:
            SecurityMasterService(
                self.master, calendar_csv=cal2,
                expected_sha256=self.expected)
        self.assertEqual(cm.exception.code, "ARTIFACT_HASH_MISMATCH")

    def test_missing_g13_marks_restrictions_incomplete(self):
        svc = SecurityMasterService(
            self.master, calendar_csv=self.calendar,
            g13_json=None,
            master_json=Path(self.td.name) / "master.json")
        self.assertFalse(svc.restriction_evidence_complete)
        st, b = router.dispatch(svc, "GET", "/v1/securities/NABIL/profile")
        codes = b["profile"]["certification"]["restriction_codes"]
        self.assertTrue(any("RESTRICTION_EVIDENCE_INCOMPLETE" in c
                            for c in codes))
        # and BENH is NOT treated as verified either
        st, b = router.dispatch(svc, "GET", "/v1/securities/BENH/profile")
        self.assertFalse(b["profile"]["certification"]
                         ["g13_lifecycle_unverified"])

    def test_artifact_set_binds_all_hashes(self):
        st, b = self.disp("GET", "/v1/master/generation")
        self.assertEqual(b["master_csv_sha256"], self.expected["master_csv"])
        self.assertEqual(b["calendar_sha256"],
                         self.expected["calendar_csv"])
        self.assertEqual(b["g13_sha256"], self.expected["g13_json"])
        self.assertTrue(b["artifact_set_sha256"])
        self.assertTrue(b["restriction_evidence_complete"])


class TestUniverseIntegrity(Fixture):
    def test_dimensions_separated(self):
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-11-01"], "instrument": ["all"]})
        for m in b["members"]:
            d = m["dimensions"]
            self.assertIn("pit_member", d)
            self.assertIn("current_snapshot_status", d)
            self.assertIn("factual_eligibility", d)
            self.assertEqual(d["admission"], "BLOCKED_NOT_AUTHORIZED")

    def test_benh_cannot_pass_certified_filter(self):
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-11-01"],
                           "certified_only": ["true"],
                           "instrument": ["all"]})
        syms = {m["symbol"] for m in b["members"]}
        self.assertNotIn("BENH", syms)   # g13-restricted
        self.assertIn("NABIL", syms)
        # BENH still present as RESEARCH_ONLY in unfiltered view
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-11-01"],
                           "instrument": ["all"]})
        benh = [m for m in b["members"] if m["symbol"] == "BENH"]
        self.assertEqual(len(benh), 1)
        self.assertEqual(benh[0]["tier"], "RESEARCH_ONLY")
        self.assertTrue(benh[0]["dimensions"]["g13_restricted"])
        self.assertFalse(benh[0]["dimensions"]["factual_eligibility"])

    def test_suspended_and_delisted_not_certified(self):
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-11-01"],
                           "certified_only": ["true"],
                           "instrument": ["all"]})
        syms = {m["symbol"] for m in b["members"]}
        self.assertNotIn("WNLB", syms)   # suspended S
        self.assertNotIn("JALPA", syms)  # delisted D
        # but they remain PIT members flagged in plain view
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-11-01"],
                           "instrument": ["all"]})
        syms = {m["symbol"] for m in b["members"]}
        self.assertIn("JALPA", syms)
        self.assertIn("WNLB", syms)

    def test_unsupported_instrument_category_400(self):
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-11-01"],
                           "instrument": ["crypto"]})
        self.assertEqual(st, 400)
        self.assertEqual(b["error"], "VALIDATION")


class TestStrictValidation(Fixture):
    def test_impossible_date_rejected(self):
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-02-30"]})
        self.assertEqual(st, 400)
        self.assertEqual(b["error"], "VALIDATION")

    def test_malformed_date_rejected(self):
        for bad in ["11/01/2026", "2026-1-1", "not-a-date", "2026-13-01"]:
            st, b = self.disp("GET", "/v1/universe",
                              {"as_of": [bad]})
            self.assertEqual(st, 400, bad)

    def test_reversed_calendar_range_rejected(self):
        st, b = self.disp("GET", "/v1/calendar",
                          {"from": ["2026-12-05"], "to": ["2026-12-01"]})
        self.assertEqual(st, 400)

    def test_status_as_of_invalid_date_400(self):
        st, b = self.disp("GET", "/v1/securities/NABIL/status",
                          {"as_of": ["2026-02-30"]})
        self.assertEqual(st, 400)

    def test_suspension_unknown_for_non_active(self):
        st, b = self.disp("GET", "/v1/securities/JALPA/status")
        self.assertEqual(b["suspension"]["state"], "UNKNOWN")
        self.assertIsNone(b["suspension"]["interval"])
        st, b = self.disp("GET", "/v1/securities/WNLB/status")
        self.assertEqual(b["suspension"]["state"],
                         "SUSPENDED_SNAPSHOT")
        st, b = self.disp("GET", "/v1/securities/NABIL/status")
        self.assertEqual(b["suspension"]["state"], "NOT_SUSPENDED")

    def test_unsupported_search_class_400(self):
        st, b = self.disp("GET", "/v1/securities/search",
                          {"instrument_class": ["warrant"]})
        self.assertEqual(st, 400)


class TestProfileStatusCalendar(Fixture):
    def test_profile_restrictions_never_cleared(self):
        st, b = self.disp("GET", "/v1/securities/NABIL/profile")
        cert = b["profile"]["certification"]
        self.assertEqual(cert["suspension_clearance"], "UNVERIFIED")
        self.assertEqual(cert["ca_clearance"], "UNATTESTED")
        self.assertEqual(cert["owner_authorization"], "NOT_GRANTED")
        self.assertEqual(cert["production_admission"], "BLOCKED")
        self.assertEqual(b["admitted_records"], 0)

    def test_benh_quarantine_flagged(self):
        st, b = self.disp("GET", "/v1/securities/BENH/profile")
        self.assertTrue(b["profile"]["certification"]
                        ["g13_lifecycle_unverified"])

    def test_delisted_snapshot_no_fabricated_date(self):
        st, b = self.disp("GET", "/v1/securities/JALPA/status")
        self.assertEqual(b["delisting"]["state"],
                         "DELISTED_SNAPSHOT_DATE_UNKNOWN")
        self.assertIsNone(b["delisting"]["delist_date"])

    def test_future_listing_not_member(self):
        st, b = self.disp("GET", "/v1/securities/BENH/status",
                          {"as_of": ["2026-10-01"]})
        self.assertFalse(b["listed_at_as_of"])
        self.assertFalse(b["point_in_time_member"])

    def test_missing_calendar_session_not_holiday(self):
        st, b = self.disp("GET", "/v1/calendar",
                          {"from": ["2026-12-01"], "to": ["2026-12-05"]})
        dates = {s["date"]: s for s in b["sessions"]}
        self.assertNotIn("2026-12-03", dates)
        self.assertFalse(dates["2026-12-04"]["certified"])
        self.assertTrue(dates["2026-12-01"]["certified"])

    def test_generation_mismatch_409(self):
        st, b = self.disp("GET", "/v1/securities/NABIL",
                          {"generation": ["bogus-generation"]})
        self.assertEqual(st, 409)
        self.assertEqual(b["error"], "GENERATION_MISMATCH")
        st, b = self.disp(
            "GET", "/v1/securities/NABIL",
            {"generation": [self.svc.artifact_set_sha256]})
        self.assertEqual(st, 200)

    def test_search_and_route_not_found(self):
        st, b = self.disp("GET", "/v1/securities/search",
                          {"q": ["nabil"], "instrument_class":
                           ["equity"]})
        self.assertEqual(b["results"][0]["symbol"], "NABIL")
        st, b = self.disp("GET", "/v1/nope")
        self.assertEqual(st, 404)

    def test_controlled_500_never_bare_crash(self):
        # force an internal error -> controlled JSON 500
        class Boom:
            def search(self, **kw):
                raise RuntimeError("boom")
        st, b = router.dispatch(Boom(), "GET", "/v1/securities/search")
        self.assertEqual(st, 500)
        self.assertEqual(b["error"], "INTERNAL_ERROR")


if __name__ == "__main__":
    unittest.main()
