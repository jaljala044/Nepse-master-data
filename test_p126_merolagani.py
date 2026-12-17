"""Regression tests for the public Merolagani recovery adapter."""
import json
import sqlite3
import tempfile
import urllib.error
import urllib.request
import unittest
from decimal import Decimal
from pathlib import Path

from tools.p126_merolagani import (
    DATE_FIELD, PAGER, URL, NoRedirect, Page, ValidationError, capture_target,
    exact_product, exact_sum, gather, install, collect,
)

DAY = "2017-03-06"
CONTRACT = "2017030601000001"


def page(first, last, total, pages, row, date="2017/03/06"):
    cells = "".join(f"<td>{v}</td>" for v in row)
    header = "".join(f"<th>{v}</th>" for v in
                     ("#", "Transact. No.", "Symbol", "Buyer", "Seller", "Quantity", "Rate", "Amount"))
    return (f'<input name="{DATE_FIELD}" type="text" value="{date}">'
            '<input name="__VIEWSTATE" type="hidden" value="fixture">'
            f'<span>Showing {first} - {last} of {total} records. [Total pages: {pages}]</span>'
            f'<table><tr>{header}</tr><tr>{cells}</tr></table>').encode()


def row(serial=1, contract=CONTRACT, amount="21.00",
        quantity=2, rate="10.50"):
    return (serial, contract, "NABIL", "58", "42", quantity, rate, amount)


class MerolaganiRecoveryTests(unittest.TestCase):
    def test_redirect_handler_refuses_external_destination(self):
        request = urllib.request.Request(URL)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            NoRedirect().redirect_request(
                request, None, 302, "Found", {}, "https://example.invalid/")
        self.assertEqual(caught.exception.code, 302)
        self.assertEqual(caught.exception.url, URL)

    def test_source_empty_is_distinct_from_a_tape(self):
        content = (f'<input name="{DATE_FIELD}" type="text" value="2017/03/06">'
                   "<div>Could not find floorsheet matching the search criteria</div>").encode()
        self.assertEqual(Page(content).trades(DAY), (None, []))

    def test_rejects_echoed_date_with_wrong_contract_date(self):
        with self.assertRaisesRegex(ValidationError, "wrong date"):
            Page(page(1, 1, 1, 1, row(contract="2017030701000001"))).trades(DAY)

    def test_rejects_invalid_amount(self):
        with self.assertRaisesRegex(ValidationError, "differs from amount"):
            Page(page(1, 1, 1, 1, row(amount="20.99"))).trades(DAY)

    def test_rejects_huge_advertised_range_before_serial_allocation(self):
        content = page(1, 100000000, 100000000, 1, row())
        with self.assertRaisesRegex(ValidationError, "row count differs"):
            Page(content).trades(DAY)

    def test_large_decimal_product_and_sum_are_exact(self):
        rate = "1234567890123456789012345678.1"
        amount = "3703703670370370367037037034.3"
        content = page(1, 1, 1, 1, row(quantity=3, rate=rate, amount=amount))
        limits, rows = Page(content).trades(DAY)
        self.assertEqual(limits, (1, 1, 1, 1))
        self.assertEqual(rows[0][5], 3)
        self.assertEqual(
            exact_product(Decimal("3"), Decimal(rate)), Decimal(amount))
        self.assertEqual(
            exact_sum([Decimal(amount), Decimal(amount)]),
            Decimal("7407407340740740734074074068.6"))
        with self.assertRaisesRegex(ValidationError, "Quantity × rate"):
            Page(page(1, 1, 1, 1, row(
                quantity=3, rate=rate,
                amount="3703703670370370367037037034"))).trades(DAY)

    def test_quantity_is_bounded_by_sqlite_signed_integer_range(self):
        maximum = 2**63 - 1
        valid = Page(page(
            1, 1, 1, 1,
            row(quantity=maximum, rate="1", amount=str(maximum)),
        )).trades(DAY)[1]
        self.assertEqual(valid[0][5], maximum)

        too_large = maximum + 1
        with self.assertRaisesRegex(ValidationError, "SQLite signed integer range"):
            Page(page(
                1, 1, 1, 1,
                row(quantity=too_large, rate="1", amount=str(too_large)),
            )).trades(DAY)

    def test_collect_separates_database_commit_from_package_completion(self):
        from unittest.mock import patch

        tape = [(CONTRACT, "NABIL", "58", "42", 2, "10.50", "21.00")]
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp)
            original_open = Path.open

            def fail_totals(path, *args, **kwargs):
                if path.name == "symbol_totals.csv":
                    raise OSError("simulated evidence-package disk failure")
                return original_open(path, *args, **kwargs)

            with (
                patch("tools.p126_merolagani.gather", return_value=tape),
                patch("tools.p126_merolagani.install",
                      return_value="STAGED_SOURCE_CANDIDATE"),
                patch.object(Path, "open", new=fail_totals),
            ):
                result = collect(DAY, destination, 2)

            self.assertEqual(
                result["status"], "DATABASE_STAGED_EVIDENCE_PACKAGE_INCOMPLETE")
            self.assertEqual(result["database_status"], "STAGED_SOURCE_CANDIDATE")
            self.assertEqual(result["evidence_package_status"], "INCOMPLETE")
            self.assertIn("simulated evidence-package disk failure", result["error"])
            persisted = json.loads(
                (destination / DAY / "receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(persisted["database_status"], "STAGED_SOURCE_CANDIDATE")
            self.assertEqual(
                persisted["status"], "DATABASE_STAGED_EVIDENCE_PACKAGE_INCOMPLETE")

    def test_persisted_readback_failure_keeps_committed_database_status_in_receipt(self):
        from unittest.mock import patch

        tape = [(CONTRACT, "NABIL", "58", "42", 2, "10.50", "21.00")]
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp)
            with (
                patch("tools.p126_merolagani.gather", return_value=tape),
                patch("tools.p126_merolagani.verify_persisted_readback",
                      side_effect=sqlite3.DatabaseError("simulated read-only reopen failure")),
            ):
                result = collect(DAY, destination, 2)

            self.assertEqual(
                result["status"], "DATABASE_STAGED_EVIDENCE_PACKAGE_INCOMPLETE")
            self.assertEqual(result["database_status"], "STAGED_SOURCE_CANDIDATE")
            self.assertEqual(result["evidence_package_status"], "INCOMPLETE")
            self.assertIn("Persisted read-back failed", result["error"])
            database = destination / "p126-merolagani-restricted.sqlite"
            self.assertTrue(database.is_file())
            with sqlite3.connect(database) as connection:
                self.assertEqual(
                    connection.execute(
                        "SELECT COUNT(*) FROM merolagani_candidates WHERE trade_date=?",
                        (DAY,),
                    ).fetchone(),
                    (1,),
                )
            receipt = json.loads(
                (destination / DAY / "receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["database_status"], "STAGED_SOURCE_CANDIDATE")
            self.assertEqual(
                receipt["status"], "DATABASE_STAGED_EVIDENCE_PACKAGE_INCOMPLETE")

    def test_capture_target_retries_incomplete_attempt_without_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp)
            first, prior = capture_target(destination, DAY)
            self.assertIsNone(prior)
            (first / "partial.html").write_text("partial")
            second, prior = capture_target(destination, DAY)
            self.assertIsNone(prior)
            self.assertNotEqual(first, second)
            self.assertTrue((first / "partial.html").exists())
            self.assertEqual(second.name, "attempt-0001")
            receipt = {
                "status": "STAGED_SOURCE_CANDIDATE",
                "database_status": "STAGED_SOURCE_CANDIDATE",
                "evidence_package_status": "COMPLETE",
            }
            (second / "symbol_totals.csv").write_text("symbol,contracts,quantity,turnover\n")
            (second / "receipt.json").write_text(json.dumps(receipt))
            third, prior = capture_target(destination, DAY)
            self.assertIsNone(third)
            self.assertEqual(prior, receipt)

    def test_rejects_rows_beyond_pager_and_conflicting_empty_message(self):
        response = page(1, 1, 1, 1, row())
        repeated = response.replace(b"</table>", response.split(b"</th></tr>")[1])
        with self.assertRaisesRegex(ValidationError, "more transactions"):
            Page(repeated).trades(DAY)
        with self.assertRaisesRegex(ValidationError, "conflicts with transaction data"):
            Page(response + b"Could not find floorsheet matching the search criteria").trades(DAY)

    def test_two_pages_and_repeated_contract_rejection(self):
        for contract in ("2017030601000002", CONTRACT):
            with self.subTest(contract=contract):
                responses = {
                    None: page(1, 1, 2, 2, row()),
                    1: page(1, 1, 2, 2, row()),
                    2: page(2, 2, 2, 2, row(2, contract)),
                }
                def request(form, number):
                    if number == 2:
                        self.assertEqual(form[PAGER + "hdnCurrentPage"], "2")
                        self.assertEqual(form[DATE_FIELD], "2017/03/06")
                    return responses[number]
                if contract == CONTRACT:
                    with self.assertRaisesRegex(ValidationError, "Repeated or conflicting"):
                        gather(DAY, request)
                else:
                    self.assertEqual([item[0] for item in gather(DAY, request)], [CONTRACT, contract])

    def test_rejects_repeated_page(self):
        repeated = page(1, 1, 2, 2, row())
        with self.assertRaisesRegex(ValidationError, "Page repeated"):
            gather(DAY, lambda form, number: repeated)

    def test_refuses_empty_tape_and_database_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "p126-merolagani-restricted.sqlite"
            with self.assertRaisesRegex(ValidationError, "empty provider tape"):
                install(path, DAY, [])
            self.assertFalse(path.exists())
            target = Path(temp) / "original.sqlite"
            target.write_bytes(b"keep")
            path.symlink_to(target)
            with self.assertRaisesRegex(ValidationError, "database symlink"):
                install(path, DAY, [row()[1:]])
            self.assertEqual(target.read_bytes(), b"keep")

    def test_database_read_back_replay_and_conflict_rollback(self):
        trades = [row()[1:]]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "p126-merolagani-restricted.sqlite"
            self.assertEqual(install(path, DAY, trades), "STAGED_SOURCE_CANDIDATE")
            before = path.read_bytes()
            self.assertEqual(install(path, DAY, trades), "VERIFIED_REPLAY")
            with self.assertRaises(ValidationError):
                install(path, DAY, [row(amount="22.00")[1:]])
            self.assertEqual(path.read_bytes(), before)
            # A conflict in a new session rolls back its preceding successful insert.
            other_rows = [row(contract="2017030501000001")[1:], row()[1:]]
            with self.assertRaises(sqlite3.IntegrityError):
                install(path, "2017-03-05", other_rows)
            with sqlite3.connect(path) as connection:
                actual = connection.execute("SELECT trade_date, contract FROM merolagani_candidates").fetchall()
                self.assertEqual(actual, [(DAY, CONTRACT)])


if __name__ == "__main__":
    unittest.main()
