"""Exact decimal arithmetic for refund financial positions.

Callers supply authoritative, transactionally consistent amounts. These helpers
do not establish source eligibility or authorize any financial operation.
"""
from decimal import Decimal, InvalidOperation

ZERO = Decimal("0.00")


class RefundArithmeticError(ValueError):
    """The supplied amounts cannot form a valid financial position."""


def _amount(value):
    if isinstance(value, (float, bool)):
        raise RefundArithmeticError("Amounts must use exact decimal values")
    try:
        amount = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise RefundArithmeticError("Invalid financial amount") from exc
    if not amount.is_finite() or amount < ZERO:
        raise RefundArithmeticError("Amounts must be finite and nonnegative")
    return amount


def available_source_capacity(verified_excess, successful_exposure, protected_hold, blocked):
    """Evaluate E-S-H before applying B. S includes posted and unposted success."""
    e = _amount(verified_excess)
    s = _amount(successful_exposure)
    h = _amount(protected_hold)
    remaining = e - s - h
    if remaining < ZERO:
        raise RefundArithmeticError("Negative refund capacity integrity violation")
    return ZERO if blocked else remaining


def reservation_remaining(lifetime_basis, posted, successful_unposted):
    """Calculate H for a current protected lineage using its lifetime basis."""
    basis = _amount(lifetime_basis)
    p = _amount(posted)
    u = _amount(successful_unposted)
    remaining = basis - p - u
    if remaining < ZERO:
        raise RefundArithmeticError("Reservation basis is below successful exposure")
    return remaining


def recovery_remaining(authorized_recovery, posted_receipt_allocations):
    """Only successfully posted net receipt allocations reduce recovery."""
    authorized = _amount(authorized_recovery)
    posted = _amount(posted_receipt_allocations)
    remaining = authorized - posted
    if remaining < ZERO:
        raise RefundArithmeticError("Posted recovery exceeds authorized recovery")
    return remaining