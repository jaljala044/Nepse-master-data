import unittest
from datetime import datetime, timezone

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from p_agent4_authenticated_adjustment import (  # noqa: E402
    APPROVAL_KIND, ATTEST_VERSION, authenticated_adjust,
    authenticate_event, make_test_approval, validate_decision_cutoff)

KEY = b"test-key-material-0123456789abcdef"
KID_KEY = {"k_test": KEY}
import hashlib
KID = "k_" + hashlib.sha256(KEY).hexdigest()[:16]
KEYRING = {KID: KEY}

CUTOFF = "2025-01-01T00:00:00+00:00"
SRC = "evidence/p_agent4_t07_nmb_discrepancy_decision_2026-12-02.json"
import os
ROOT = Path(__file__).resolve().parent
SRC_SHA = hashlib.sha256((ROOT / SRC).read_bytes()).hexdigest()


def payload(**kw):
    p = {
        "security_id": "1", "symbol": "TEST", "event_type": "BONUS",
        "effective_date": "2024-06-16",
        "announcement_date": "2024-05-01T00:00:00+00:00",
        "publication_date": "2024-05-02T00:00:00+00:00",
        "book_close_date": None, "acquired_at": "2024-12-01T00:00:00+00:00",
        "quantity_ratio": "1.0", "unit": "ratio",
        "factor": 0.5, "factor_authority": "THEORETICAL",
        "subscription_price": None, "reference_price": None,
        "source_hashes": {"decl": {"path": SRC, "sha256": SRC_SHA}},
        "status": "APPROVED", "methodology": "test",
    }
    p.update(kw)
    return p


def signed_event(**kw):
    pl = payload(**{k: v for k, v in kw.items() if k != "tamper"})
    appr = make_test_approval(pl, KEY)
    ev = {"symbol": pl["symbol"], "event_type": pl["event_type"],
          "effective_date": pl["effective_date"],
          "event_date": pl["effective_date"],
          "quantity_ratio": pl["quantity_ratio"],
          "factor": pl["factor"], "approval": appr,
          "verification_status": "VERIFIED"}
    if kw.get("tamper"):
        ev[kw["tamper"]] = "TAMPERED"
    return ev


def rows():
    base = {"security_id": "1",
            "available_at": "2024-06-01T00:00:00+00:00"}
    return [
        dict(base, symbol="TEST", trade_date="2024-06-01",
             open="1000", high="1000", low="1000", close="1000",
             provenance_ref="test-fixture"),
        dict(base, symbol="TEST", trade_date="2024-06-20",
             open="500", high="500", low="500", close="500",
             provenance_ref="test-fixture"),
        dict(base, symbol="TEST", trade_date="2024-07-01",
             open="500", high="500", low="500", close="500",
             provenance_ref="test-fixture"),
        {"symbol": "TEST", "trade_date": "not-a-date",
         "open": "1", "high": "1", "low": "1", "close": "1"},
    ]


class TestForgedAndTampered(unittest.TestCase):
    def test_A_fabricated_verified_fake_sha_rejected(self):
        # caller-supplied VERIFIED + well-formed fake sha, NO approval
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "event_date": "2024-06-16", "factor": 0.5,
              "verification_status": "VERIFIED",
              "unit_verified": True, "source_sha256": "a" * 64,
              "available_at": "2024-05-01T00:00:00+00:00"}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("approval" in r for r in reasons))

    def test_B_changed_ratio_invalidates(self):
        ev = signed_event()
        ev["quantity_ratio"] = "2.0"  # tamper event view
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        # also: payload ratio changed -> signature invalid
        pl = payload(quantity_ratio="2.0", factor=1 / 3)
        ev2 = {"symbol": "TEST", "event_type": "BONUS",
               "effective_date": "2024-06-16",
               "approval": make_test_approval(pl, b"other-key-0123456789ab")}
        ok2, reasons2, _ = authenticate_event(
            ev2, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                  tzinfo=timezone.utc))
        self.assertFalse(ok2)

    def test_payload_tamper_breaks_signature(self):
        ev = signed_event()
        ev["approval"]["attestation"]["payload"]["factor"] = 0.1
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("INVALID_ATTESTATION" in r for r in reasons))

    def test_source_hash_mismatch_rejected(self):
        pl = payload(source_hashes={"decl": {"path": SRC,
                                              "sha256": "0" * 64}})
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("hash_mismatch" in r for r in reasons))

    def test_path_escape_rejected(self):
        pl = payload(source_hashes={"x": {"path": "../etc/passwd",
                                          "sha256": "0" * 64}})
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)

    def test_cancelled_rejected(self):
        ev = signed_event(status="CANCELLED")
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("not_approved" in r or "CANCELLED" in r for r in reasons))

    def test_unknown_signer_rejected(self):
        pl = payload()
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ev["approval"]["attestation"]["signer_key_id"] = "k_unknown"
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("UNKNOWN_SIGNER" in r for r in reasons))

    def test_no_keyring_fails_closed(self):
        ev = signed_event()
        ok, reasons, _ = authenticate_event(ev, keyring={},
                                            cutoff=datetime(
                                                2025, 1, 1,
                                                tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("KEY_UNAVAILABLE" in r for r in reasons))


class TestCutoffAndDates(unittest.TestCase):
    def test_C_event_published_after_cutoff_blocked(self):
        pl = payload(publication_date="2025-06-01T00:00:00+00:00")
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("publication_after_cutoff" in r
                            for r in reasons))

    def test_D_missing_cutoff_blocks_certification(self):
        out, rep = authenticated_adjust(rows(), [signed_event()],
                                        decision_cutoff=None,
                                        keyring=KEYRING)
        self.assertEqual(rep["error"], "missing_decision_cutoff")
        self.assertEqual(out, [])

    def test_D_malformed_cutoff_blocks(self):
        for bad in ("next week", "2025-13-99T99:99", ""):
            d, err = validate_decision_cutoff(bad)
            self.assertIsNone(d)
            self.assertTrue(err)

    def test_E_naive_cutoff_rejected_not_exception(self):
        d, err = validate_decision_cutoff("2025-01-01T00:00:00")
        self.assertIsNone(d)
        self.assertIn("naive", err)

    def test_E_naive_event_timestamp_rejected(self):
        pl = payload(publication_date="2024-05-02T00:00:00")  # naive
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("naive" in r for r in reasons))

    def test_book_close_not_effective(self):
        # effective_date missing -> _d fails inside recompute -> reject
        pl = payload(effective_date=None, book_close_date=
                     "2024-06-16T00:00:00+00:00")
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": None,
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)


class TestAdjustmentMath(unittest.TestCase):
    def test_G_100pct_bonus_factor_0_5(self):
        # 100% bonus: ratio 1.0 -> factor 0.5; pre 1000->500, post 500
        out, rep = authenticated_adjust(
            rows(), [signed_event()], decision_cutoff=CUTOFF,
            keyring=KEYRING)
        self.assertEqual(rep["authentication"]["events_authenticated"], 1)
        pre = [r for r in out if r["trade_date"] == "2024-06-01"][0]
        post = [r for r in out if r["trade_date"] == "2024-06-20"][0]
        self.assertAlmostEqual(float(pre["close"]), 500.0, 3)
        self.assertAlmostEqual(float(post["close"]), 500.0, 3)
        self.assertEqual(pre["close_raw"], "1000")
        self.assertNotIn("close_raw", post)

    def test_H_50pct_rights_theoretical_factor(self):
        pl = payload(event_type="RIGHTS", quantity_ratio="0.5",
                     subscription_price="100", reference_price="600",
                     factor=round((600 + 0.5 * 100) / (600 * 1.5), 10))
        ev = {"symbol": "TEST", "event_type": "RIGHTS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, norm = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertTrue(ok, reasons)
        self.assertAlmostEqual(float(norm["factor"]), 0.7222222222, 6)
        self.assertEqual(norm["factor_authority"], "THEORETICAL")

    def test_factor_authority_exchange_flagged(self):
        pl = payload(factor_authority="EXCHANGE_VERIFIED",
                     exchange_evidence={"source_hashes": {
                         "exch": {"path": SRC, "sha256": SRC_SHA}}})
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, _, norm = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertTrue(ok)
        self.assertEqual(norm["factor_authority"], "EXCHANGE_VERIFIED")

    def test_F_bad_trade_date_rejected(self):
        out, rep = authenticated_adjust(
            rows(), [signed_event()], decision_cutoff=CUTOFF,
            keyring=KEYRING)
        self.assertEqual(rep["rows_rejected"]["bad_dates_or_availability"], 1)
        self.assertTrue(all(r["trade_date"] != "not-a-date" for r in out))

    def test_unresolved_boundary_blocks_eligibility(self):
        good = signed_event()
        bad = signed_event()  # same symbol, will fail auth
        bad["approval"]["attestation"]["payload"]["factor"] = 0.9
        out, rep = authenticated_adjust(
            rows(), [good, bad], decision_cutoff=CUTOFF, keyring=KEYRING)
        self.assertTrue(rep["unresolved_boundaries"])
        self.assertEqual(rep["unresolved_boundaries"][0]["symbol"],
                         "TEST")
        self.assertTrue(all(
            r.get("adjusted_eligibility") ==
            "BLOCKED_UNRESOLVED_EVENTS" for r in out
            if "close_raw" in r))

    def test_raw_inputs_not_mutated(self):
        rs = rows()
        snap = [dict(r) for r in rs]
        authenticated_adjust(rs, [signed_event()], decision_cutoff=CUTOFF,
                             keyring=KEYRING)
        self.assertEqual(rs, snap)


if __name__ == "__main__":
    unittest.main()


class TestRound5Acceptance(unittest.TestCase):
    """C36-C47 / acceptance A-K."""

    def _ev(self, **kw):
        return signed_event(**kw)

    def test_r5_A_hash_only_no_bytes_rejected(self):
        pl = payload(source_hashes={"decl": "a" * 64})  # string only
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("bytes_inaccessible" in r for r in reasons))

    def test_r5_B_missing_publication_rejected(self):
        pl = payload(publication_date=None)
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("publication_timestamp" in r for r in reasons))

    def test_r5_C_acquired_after_cutoff_rejected(self):
        pl = payload(acquired_at="2025-06-01T00:00:00+00:00")
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("acquired_after_cutoff" in r for r in reasons))

    def test_r5_D_future_effective_no_premature_adjust(self):
        pl = payload(effective_date="2025-03-01",
                     publication_date="2024-12-01T00:00:00+00:00")
        # 2025-03-01 is a Saturday -> also weekday check; use Sunday
        pl["effective_date"] = "2025-03-02"
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2025-03-02",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("future_effective" in r for r in reasons))

    def test_r5_D2_friday_effective_rejected(self):
        pl = payload(effective_date="2024-06-14")  # Friday
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-14",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("weekday" in r for r in reasons))

    def test_r5_E_security_A_approval_for_B_rejected(self):
        # event claims symbol TEST/sid 1 but payload binds OTHER/2
        pl = payload(symbol="OTHER", security_id="2")
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("mismatch" in r for r in reasons))

    def test_r5_F_only_unresolved_blocks_eligibility(self):
        # one bad event only -> symbol blocked even with no applied event
        bad = signed_event()
        bad["approval"]["attestation"]["payload"]["factor"] = 0.9
        out, rep = authenticated_adjust(rows(), [bad],
                                        decision_cutoff=CUTOFF,
                                        keyring=KEYRING)
        self.assertEqual(rep["authentication"]["events_authenticated"], 0)
        self.assertTrue(rep["unresolved_boundaries"])
        self.assertTrue(all(r.get("adjusted_eligibility") ==
                            "BLOCKED_UNRESOLVED_EVENTS" for r in out))

    def test_r5_G_negative_ratio_and_sub_price_rejected(self):
        for kw in ({"quantity_ratio": "-0.5"},
                   {"event_type": "RIGHTS", "quantity_ratio": "0.5",
                    "subscription_price": "-100",
                    "reference_price": "600",
                    "factor": 0.9}):
            pl = payload(**kw)
            ev = {"symbol": "TEST", "event_type": pl["event_type"],
                  "effective_date": "2024-06-16",
                  "approval": make_test_approval(pl, KEY)}
            ok, reasons, _ = authenticate_event(
                ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                     tzinfo=timezone.utc))
            self.assertFalse(ok, kw)

    def test_r5_H_duplicate_event_applied_once(self):
        ev = signed_event()
        out, rep = authenticated_adjust(
            rows(), [ev, dict(ev)], decision_cutoff=CUTOFF,
            keyring=KEYRING)
        self.assertEqual(rep["authentication"]["events_authenticated"], 1)
        self.assertEqual(rep.get("events_deduplicated"), 1)
        pre = [r for r in out if r["trade_date"] == "2024-06-01"][0]
        self.assertAlmostEqual(float(pre["close"]), 500.0, 3)  # not 333

    def test_r5_I_revoked_and_expired_rejected(self):
        for kw in ({"revoked": True},
                   {"expires_at": "2024-06-01T00:00:00+00:00"}):
            pl = payload(**kw)
            ev = {"symbol": "TEST", "event_type": "BONUS",
                  "effective_date": "2024-06-16",
                  "approval": make_test_approval(pl, KEY)}
            ok, reasons, _ = authenticate_event(
                ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                     tzinfo=timezone.utc))
            self.assertFalse(ok, kw)

    def test_r5_J_row_available_after_cutoff_rejected(self):
        rs = rows()
        rs[0]["available_at"] = "2025-06-01T00:00:00+00:00"
        out, rep = authenticated_adjust(rs, [signed_event()],
                                        decision_cutoff=CUTOFF,
                                        keyring=KEYRING)
        dates = [r["trade_date"] for r in out]
        # the 2024-06-01 row (only pre-event dated row w/ avail) dropped
        self.assertNotIn("2024-06-01", dates)

    def test_r5_K_math_references_preserved(self):
        # 100% bonus factor 0.5; 50% rights theoretical 0.722222
        pl = payload(quantity_ratio="1.0", factor=0.5)
        ev = {"symbol": "TEST", "event_type": "BONUS",
              "effective_date": "2024-06-16",
              "approval": make_test_approval(pl, KEY)}
        ok, _, norm = authenticate_event(
            ev, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                 tzinfo=timezone.utc))
        self.assertTrue(ok)
        self.assertAlmostEqual(float(norm["factor"]), 0.5, 9)
        pl2 = payload(event_type="RIGHTS", quantity_ratio="0.5",
                      subscription_price="100", reference_price="600",
                      factor=round(650 / 900, 10))
        ev2 = {"symbol": "TEST", "event_type": "RIGHTS",
               "effective_date": "2024-06-16",
               "approval": make_test_approval(pl2, KEY)}
        ok2, _, norm2 = authenticate_event(
            ev2, keyring=KEYRING, cutoff=datetime(2025, 1, 1,
                                                  tzinfo=timezone.utc))
        self.assertTrue(ok2)
        self.assertAlmostEqual(float(norm2["factor"]), 0.7222222222, 6)
        self.assertEqual(norm2["factor_authority"], "THEORETICAL")


class TestRound6Acceptance(unittest.TestCase):
    """C48-C57 acceptance cases."""

    def _adj(self, evs, rs=None, **kw):
        return authenticated_adjust(rs if rs is not None else rows(),
                                    evs, decision_cutoff=CUTOFF,
                                    keyring=KEYRING, **kw)

    def test_r6_C_row_without_availability_blocked(self):
        rs = rows()
        del rs[0]["available_at"]
        del rs[0]["security_id"]
        rs[0]["research_use"] = True  # isolate availability gate
        out, rep = self._adj([signed_event()], rs)
        dates = {r["trade_date"] for r in out}
        self.assertNotIn("2024-06-01", dates)
        self.assertEqual(
            rep["rows_rejected"]["missing_availability_timestamp"], 1)

    def test_r6_D_symbol_only_without_security_id_blocked(self):
        rs = rows()
        for r in rs[:3]:
            r.pop("security_id", None)
        out, rep = self._adj([signed_event()], rs)
        self.assertEqual(rep["rows_adjusted"], 0)
        self.assertEqual(
            rep["rows_rejected"]["missing_security_identity"], 3)

    def test_r6_D2_symbol_only_research_label_allowed(self):
        rs = rows()
        for r in rs[:3]:
            r.pop("security_id", None)
            r["research_use"] = True
        out, rep = self._adj([signed_event()], rs)
        self.assertEqual(rep["rows_adjusted"], 1)
        adj = [r for r in out if "close_raw" in r]
        self.assertEqual(adj[0]["identity_binding"],
                         "symbol_only_research")

    def test_r6_E_source_id_without_bytes_blocked(self):
        rs = rows()
        rs[0]["source_id"] = "src-1"  # no source_bytes -> blocked
        out, rep = self._adj([signed_event()], rs)
        self.assertEqual(
            rep["rows_rejected"]["source_id_without_verified_bytes"], 1)

    def test_r6_F_unsupported_attestation_version_rejected(self):
        ev = signed_event()
        ev["approval"]["attestation"]["attestation_version"] =             "p999ca.v9"
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING,
            cutoff=datetime(2025, 1, 1, tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("unsupported_attestation_version" in r
                            for r in reasons))

    def test_r6_G_registry_revoked_signer_rejected(self):
        reg = {"revoked_key_ids": [KID]}
        ok, reasons, _ = authenticate_event(
            signed_event(), keyring=KEYRING,
            cutoff=datetime(2025, 1, 1, tzinfo=timezone.utc),
            signer_registry=reg)
        self.assertFalse(ok)
        self.assertTrue(any("signer_revoked_by_registry" in r
                            for r in reasons))

    def test_r6_G2_registry_scope_excludes_symbol(self):
        reg = {"scopes": {KID: {"symbols": ["OTHER"]}}}
        ok, reasons, _ = authenticate_event(
            signed_event(), keyring=KEYRING,
            cutoff=datetime(2025, 1, 1, tzinfo=timezone.utc),
            signer_registry=reg)
        self.assertFalse(ok)

    def test_r6_H_conflicting_approvals_quarantined(self):
        ev1 = signed_event()
        ev2 = signed_event()
        # second approval: same CA identity, different factor (0.6)
        pl2 = payload(quantity_ratio="1.5", factor=0.4)
        ev2["approval"] = make_test_approval(pl2, KEY)
        ev2["quantity_ratio"] = "1.5"
        ev2["factor"] = 0.4
        out, rep = self._adj([ev1, ev2])
        self.assertEqual(rep["rows_adjusted"], 0)
        self.assertEqual(rep["events_quarantined_conflicting"], 2)
        self.assertTrue(any(
            any("conflicting_approvals_quarantined" in x
                for x in r["reasons"])
            for r in rep["authentication"]["rejected"]))

    def test_r6_I_exchange_verified_without_evidence_downgraded(self):
        ev = signed_event(factor_authority="EXCHANGE_VERIFIED")
        ok, _, norm = authenticate_event(
            ev, keyring=KEYRING,
            cutoff=datetime(2025, 1, 1, tzinfo=timezone.utc))
        self.assertTrue(ok)
        self.assertEqual(norm["factor_authority"], "THEORETICAL")
        self.assertIn("downgraded", norm["authority_note"])

    def test_r6_C51_missing_acquired_at_rejected(self):
        ev = signed_event()
        ev["approval"]["attestation"]["payload"]["acquired_at"] = None
        # re-sign since payload changed
        pl = dict(ev["approval"]["attestation"]["payload"])
        pl["acquired_at"] = None
        ev["approval"] = make_test_approval(pl, KEY)
        ok, reasons, _ = authenticate_event(
            ev, keyring=KEYRING,
            cutoff=datetime(2025, 1, 1, tzinfo=timezone.utc))
        self.assertFalse(ok)
        self.assertTrue(any("missing_acquisition_timestamp" in r
                            for r in reasons))

    def test_r6_C56_bad_ohlc_geometry_blocked(self):
        rs = rows()
        rs[0]["high"] = "500"  # high < open/close -> invalid geometry
        out, rep = self._adj([signed_event()], rs)
        self.assertEqual(rep["rows_rejected"]["invalid_ohlc_geometry"],
                         1)


if __name__ == "__main__":
    unittest.main()
