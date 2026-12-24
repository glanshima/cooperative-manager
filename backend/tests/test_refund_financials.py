"""Financial arithmetic tests for the refund specification."""
import unittest
from decimal import Decimal

from app.refund_financials import (
    RefundArithmeticError,
    available_source_capacity,
    recovery_remaining,
    reservation_remaining,
)

D = Decimal


class RefundFinancialArithmeticTests(unittest.TestCase):
    def test_initial_and_partial_reservation(self):
        self.assertEqual(reservation_remaining("700", "0", "0"), D("700"))
        self.assertEqual(reservation_remaining("700", "250", "0"), D("450"))
        self.assertEqual(available_source_capacity("1000", "250", "450", False), D("300"))

    def test_success_moves_from_unposted_to_posted_without_changing_hold(self):
        before = reservation_remaining("700", "0", "100")
        after = reservation_remaining("700", "100", "0")
        self.assertEqual(before, D("600"))
        self.assertEqual(before, after)
        self.assertEqual(available_source_capacity("1000", "100", before, True), D("0"))

    def test_successor_uses_lifetime_total(self):
        self.assertEqual(reservation_remaining("750", "250", "0"), D("500"))
        self.assertEqual(reservation_remaining("500", "250", "0"), D("250"))
        with self.assertRaises(RefundArithmeticError):
            reservation_remaining("200", "250", "0")

    def test_full_settlement_and_new_claim(self):
        self.assertEqual(reservation_remaining("700", "700", "0"), D("0"))
        self.assertEqual(available_source_capacity("1000", "700", "100", False), D("200"))

    def test_negative_capacity_is_invalid_even_when_blocked(self):
        for blocked in (False, True):
            with self.subTest(blocked=blocked), self.assertRaises(RefundArithmeticError):
                available_source_capacity("500", "300", "250", blocked)

    def test_zero_capacity_and_independent_block(self):
        self.assertEqual(available_source_capacity("500", "300", "200", False), D("0"))
        self.assertEqual(available_source_capacity("1000", "300", "200", True), D("0"))
        self.assertEqual(available_source_capacity("1000", "300", "200", False), D("500"))

    def test_recovery_only_uses_posted_allocations(self):
        self.assertEqual(recovery_remaining("300", "0"), D("300"))
        self.assertEqual(recovery_remaining("300", "100"), D("200"))
        self.assertEqual(recovery_remaining("300", "300"), D("0"))
        with self.assertRaises(RefundArithmeticError):
            recovery_remaining("300", "301")
        self.assertEqual(available_source_capacity("1000", "300", "200", True), D("0"))

    def test_invalid_amounts_are_rejected(self):
        for amount in ("-1", "NaN", "Infinity", None, 0.1, True):
            with self.subTest(amount=amount), self.assertRaises(RefundArithmeticError):
                available_source_capacity(amount, "0", "0", False)


if __name__ == "__main__":
    unittest.main()