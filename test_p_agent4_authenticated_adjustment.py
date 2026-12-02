import unittest
from datetime import date

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from p_agent4_authenticated_adjustment import (  # noqa: E402
    authenticated_adjust, authenticate_event, validate_as_of)

SHA = "a" * 64
TODAY = date(2026, 12, 2)


def good_event(**kw):
    e = {
        "symbol": "TEST", "event_type": "BONUS",
        "event_date": "2024-01-15",
        "quantity_ratio": "0.5",
        "factor": 1 / 1.5,
        "verification_status": "VERIFIED",
        "unit_verified": True,
        "source_sha256": SHA,
        "available_at": "2024-01-10T00:00:00",
    }
    e.update(kw)
    return e


def rows():
    return [
        {"symbol": "TEST", "trade_date": "2024-01-10",
         "open": "100", "high": "110", "low": "90", "close": "105"},
        {"symbol": "TEST", "trade_date": "2024-01-20",
         "open": "70", "high": "75", "low": "65", "close": "72"},
        {"symbol": "TEST", "trade_date": "2024-02-01",
         "open": "70", "high": "75", "low": "65", "close": "72"},
    ]


class TestAuthenticateEvent(unittest.TestCase):
    def test_fully_authenticated_passes(self):
        ok, reasons = authenticate_event(good_event())
        self.assertTrue(ok, reasons)

    def test_declared_unattested_rejected_c16(self):
        ok, reasons = authenticate_event(
            good_event(verification_status="DECLARED_UNATTESTED"))
        self.assertFalse(ok)
        self.assertTrue(any(r.startswith("C16") for r in reasons))

    def test_missing_status_rejected(self):
        ok, _ = authenticate_event(good_event(verification_status=None))
        self.assertFalse(ok)

    def test_units_unverified_rejected_c17(self):
        ok, reasons = authenticate_event(good_event(unit_verified=False))
        self.assertFalse(ok)
        self.assertTrue(any(r.startswith("C17") for r in reasons))

    def test_missing_effective_date_rejected_c18(self):
        ok, reasons = authenticate_event(good_event(event_date=None))
        self.assertFalse(ok)
        self.assertTrue(any(r.startswith("C18") for r in reasons))

    def test_bad_effective_date_rejected(self):
        ok, _ = authenticate_event(good_event(event_date="not-a-date"))
        self.assertFalse(ok)

    def test_book_close_is_not_ex_date(self):
        # event carrying only book_close_date must fail C18
        ok, reasons = authenticate_event(good_event(
            event_date=None, book_close_date="2024-01-15"))
        self.assertFalse(ok)
        self.assertTrue(any(r.startswith("C18") for r in reasons))

    def test_missing_sha_rejected_c19(self):
        ok, reasons = authenticate_event(good_event(source_sha256=None))
        self.assertFalse(ok)
        self.assertTrue(any(r.startswith("C19") for r in reasons))

    def test_short_sha_rejected(self):
        ok, _ = authenticate_event(good_event(source_sha256="abc123"))
        self.assertFalse(ok)

    def test_missing_availability_rejected(self):
        ok, reasons = authenticate_event(
            good_event(available_at=None, published_at=None))
        self.assertFalse(ok)
        self.assertTrue(any("availability_timestamp" in r for r in reasons))

    def test_availability_after_asof_rejected(self):
        ok, reasons = authenticate_event(
            good_event(available_at="2024-02-01T00:00:00"),
            as_of="2024-01-20")
        self.assertFalse(ok)
        self.assertTrue(any("availability_after_as_of" in r
                            for r in reasons))

    def test_availability_before_asof_ok(self):
        ok, _ = authenticate_event(
            good_event(available_at="2024-01-10T00:00:00"),
            as_of="2024-01-20")
        self.assertTrue(ok)


class TestAsOfValidation(unittest.TestCase):
    def test_valid_past_date(self):
        d, err = validate_as_of("2024-01-01", today=TODAY)
        self.assertEqual(d.isoformat(), "2024-01-01")
        self.assertIsNone(err)

    def test_future_rejected(self):
        d, err = validate_as_of("2027-01-01", today=TODAY)
        self.assertIsNone(d)
        self.assertEqual(err, "as_of_in_future")

    def test_garbage_rejected(self):
        d, err = validate_as_of("next tuesday", today=TODAY)
        self.assertIsNone(d)
        self.assertEqual(err, "invalid_as_of")

    def test_none_ok(self):
        d, err = validate_as_of(None, today=TODAY)
        self.assertIsNone(d)
        self.assertIsNone(err)


class TestAuthenticatedAdjust(unittest.TestCase):
    def test_authenticated_event_adjusts_pre_ex_bars(self):
        out, rep = authenticated_adjust(
            rows(), [good_event()], today=TODAY)
        self.assertEqual(rep["authentication"]["events_authenticated"], 1)
        pre = [r for r in out if r["trade_date"] == "2024-01-10"][0]
        self.assertAlmostEqual(float(pre["close"]), 105 * (1 / 1.5), 3)
        self.assertIn("close_raw", pre)
        post = [r for r in out if r["trade_date"] == "2024-01-20"][0]
        self.assertEqual(post["close"], "72")
        self.assertNotIn("close_raw", post)

    def test_unverified_event_never_applied(self):
        out, rep = authenticated_adjust(
            rows(), [good_event(verification_status="DECLARED_UNATTESTED")],
            today=TODAY)
        self.assertEqual(rep["authentication"]["events_rejected"], 1)
        self.assertEqual(rep["rows_adjusted"], 0)
        for r in out:
            self.assertNotIn("close_raw", r)

    def test_future_asof_rejected(self):
        out, rep = authenticated_adjust(
            rows(), [good_event()], as_of="2030-01-01", today=TODAY)
        self.assertEqual(rep["error"], "as_of_in_future")
        self.assertEqual(out, [])

    def test_strict_pit_drops_future_rows(self):
        out, rep = authenticated_adjust(
            rows(), [good_event()], as_of="2024-01-15", today=TODAY,
            strict_pit=True)
        dates = {r["trade_date"] for r in out}
        self.assertNotIn("2024-02-01", dates)
        self.assertIn("pit_rows_dropped", rep)

    def test_non_strict_pit_keeps_future_rows_unadjusted_by_future_events(self):
        # event available after as_of must not leak even with strict_pit off
        ev = good_event(available_at="2024-03-01T00:00:00")
        out, rep = authenticated_adjust(
            rows(), [ev], as_of="2024-01-20", today=TODAY,
            strict_pit=False)
        self.assertEqual(rep["authentication"]["events_rejected"], 1)
        self.assertEqual(rep["rows_adjusted"], 0)

    def test_raw_inputs_not_mutated(self):
        rs = rows()
        snapshot = [dict(r) for r in rs]
        authenticated_adjust(rs, [good_event()], today=TODAY)
        self.assertEqual(rs, snapshot)


if __name__ == "__main__":
    unittest.main()
