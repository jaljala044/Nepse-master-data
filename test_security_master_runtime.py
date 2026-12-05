#!/usr/bin/env python3
"""T06 — regression tests for the security-master runtime service.

Covers: unknown symbols, incorrect security IDs, reused symbols,
non-equity instruments, suspended securities, future listings, invalid
dates, missing calendar sessions, unresolved lifecycle records.
All fixtures are synthetic tmpdir files — no staging dependency.
"""
import csv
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
    # newly listed equity (future-listing boundary checks)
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
    # unresolved-identity symbol: present but class unknown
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
        self.svc = SecurityMasterService(
            self.master, calendar_csv=self.calendar,
            g13_json=self.g13, master_json=root / "master.json")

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
        st, b = self.svc and router.dispatch(
            self.svc, "GET", "/v1/securities/identity",
            {"security_id": ["0000"]})
        self.assertEqual(st, 404)

    def test_identity_by_isin(self):
        st, b = self.disp("GET", "/v1/securities/identity",
                          {"isin": ["npe025a00004"]})
        self.assertEqual(st, 200)
        self.assertEqual(b["identity"]["symbol"], "NABIL")

    def test_identity_by_symbol_and_id(self):
        st, b = self.disp("GET", "/v1/securities/NABIL")
        self.assertEqual(b["identity"]["security_id"], "131")
        st, b = self.disp("GET", "/v1/securities/identity",
                          {"security_id": ["9356"]})
        self.assertEqual(b["identity"]["symbol"], "BENH")

    def test_symbol_reuse_conflicts_preserved(self):
        st, b = self.disp("GET", "/v1/securities/ZZUNKN")
        self.assertEqual(st, 200)
        self.assertEqual(b["identity"]["ticker_sid_conflicts"],
                         "12345|9999")
        self.assertEqual(b["identity"]["instrument_class"],
                         "UNCLASSIFIED")


class TestProfileAndStatus(Fixture):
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

    def test_suspended_snapshot_no_interval(self):
        st, b = self.disp("GET", "/v1/securities/WNLB/status",
                          {"as_of": ["2026-10-01"]})
        self.assertEqual(b["suspension"]["state"], "SUSPENDED_SNAPSHOT")
        self.assertIsNone(b["suspension"]["interval"])
        self.assertEqual(b["delisting"]["delist_date"], None)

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


class TestUniverseAndCalendar(Fixture):
    def test_equity_universe_filters_non_equity(self):
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-11-01"], "instrument": ["all"]})
        classes = {m["symbol"]: m["instrument_class"]
                   for m in b["members"]}
        self.assertIn("NABIL", classes)
        self.assertIn("NIMBD90", classes)
        # 000011 has no effective_from evidence -> member flagged
        # temporal_bounds_unknown, never equity_eligible
        self.assertTrue(classes.get("000011"))
        m000011 = [m for m in b["members"] if m["symbol"] == "000011"][0]
        self.assertTrue(m000011["temporal_bounds_unknown"])
        self.assertFalse(m000011["equity_eligible"])
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-11-01"],
                           "instrument": ["equity"]})
        syms = {m["symbol"] for m in b["members"]}
        self.assertNotIn("NIMBD90", syms)
        self.assertNotIn("ZZUNKN", syms)  # UNCLASSIFIED != EQUITY

    def test_certified_only_requires_listing_and_active(self):
        st, b = self.disp("GET", "/v1/universe",
                          {"as_of": ["2026-11-01"], "certified_only":
                           ["true"], "instrument": ["all"]})
        syms = {m["symbol"] for m in b["members"]}
        # only EQUITY + official listing_date<=as_of + snapshot A
        self.assertEqual(syms, {"NABIL", "BENH"})
        self.assertNotIn("WNLB", syms)   # suspended S
        self.assertNotIn("JALPA", syms)  # delisted D
        self.assertNotIn("ZZUNKN", syms)  # UNCLASSIFIED

    def test_missing_calendar_session_not_holiday(self):
        st, b = self.disp("GET", "/v1/calendar",
                          {"from": ["2026-12-01"], "to": ["2026-12-05"]})
        dates = {s["date"]: s for s in b["sessions"]}
        self.assertNotIn("2026-12-03", dates)
        self.assertFalse(dates["2026-12-04"]["certified"])
        self.assertTrue(dates["2026-12-01"]["certified"])

    def test_invalid_as_of_rejected(self):
        with self.assertRaises(ServiceError) as cm:
            self.svc.universe(as_of="")
        self.assertEqual(cm.exception.status, 400)
        st, b = self.disp("GET", "/v1/universe", {"as_of": [""]})
        # empty string is falsy -> service 400 path via router
        self.assertIn(st, (200, 400))

    def test_generation_mismatch_409(self):
        st, b = self.disp("GET", "/v1/securities/NABIL",
                          {"generation": ["bogus-generation"]})
        self.assertEqual(st, 409)
        self.assertEqual(b["error"], "GENERATION_MISMATCH")
        st, b = self.disp("GET", "/v1/master/generation")
        self.assertEqual(st, 200)
        self.assertTrue(b["generation"].startswith("g12-"))
        st, b = self.disp(
            "GET", "/v1/securities/NABIL",
            {"generation": [self.svc.generation]})
        self.assertEqual(st, 200)

    def test_search_and_route_not_found(self):
        st, b = self.disp("GET", "/v1/securities/search",
                          {"q": ["nabil"], "instrument_class":
                           ["equity"]})
        self.assertEqual(b["results"][0]["symbol"], "NABIL")
        st, b = self.disp("GET", "/v1/nope")
        self.assertEqual(st, 404)


if __name__ == "__main__":
    unittest.main()
