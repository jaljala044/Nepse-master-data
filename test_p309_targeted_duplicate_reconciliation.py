import unittest
from tools.p309_targeted_duplicate_reconciliation import reconcile, TARGETS

def trade(date, symbol, cid, quantity, rate=10):
    return dict(date=date, symbol=symbol, contract_id=str(cid), buyer="1",
                seller="2", quantity=str(quantity), rate=str(rate),
                amount=str(quantity * rate))

def fixtures():
    rows = []
    for (date, symbol), (raw, unique, count, distinct) in TARGETS.items():
        extra = count - distinct
        delta = raw - unique
        quantities = [delta // extra] * extra
        quantities[-1] += delta % extra
        quantities += [1] * (distinct - extra)
        quantities[-1] += unique - sum(quantities)
        group = [trade(date, symbol, i, q) for i, q in enumerate(quantities)]
        rows.extend(group + [dict(r) for r in group[:extra]])
    return rows

class TestTargetedReconciliation(unittest.TestCase):
    def test_exact_duplicate_deltas(self):
        result = reconcile(fixtures())
        self.assertEqual([r["status"] for r in result], ["DUPLICATE_DELTA_RECONCILED"] * 4)
        self.assertEqual([sum(x["quantity"] for x in r["repeated_rows"]) for r in result], [20,18,500,56])
        self.assertTrue(all(r["admitted_records"] == 0 for r in result))

    def test_empty_is_hold(self):
        self.assertTrue(all(r["status"] == "HOLD" for r in reconcile([])))

    def test_conflicting_duplicate_rejected(self):
        rows = fixtures()
        rows[78] = dict(rows[78], seller="3")
        with self.assertRaisesRegex(ValueError, "Conflicting repeated contract"):
            reconcile(rows)

    def test_arithmetic_rejected(self):
        rows = fixtures()
        rows[0]["amount"] = "1"
        with self.assertRaisesRegex(ValueError, "Invalid transaction"):
            reconcile(rows)

    def test_non_target_ignored(self):
        rows = fixtures()
        rows.append(trade("2026-07-24", "NABIL", "x", 1))
        self.assertEqual(reconcile(rows), reconcile(fixtures()))

    def test_incomplete_target_held(self):
        rows = fixtures()
        del rows[0]
        self.assertEqual(reconcile(rows)[0]["status"], "HOLD")

if __name__ == "__main__":
    unittest.main()
