"""Refund source resolution and capacity rules.

This module deliberately does not infer a source from member names, dates,
or amounts. A source must be addressed by its exact primary key and type.
"""
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import func
from sqlalchemy.orm import Session

from . import models
from . import refund_models as rm
from .refund_financials import RefundArithmeticError, available_source_capacity

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class RefundDomainError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def money(value):
    return Decimal(value or 0).quantize(CENT, rounding=ROUND_HALF_UP)


def active_generation(db: Session, member_id):
    # Serialize generation creation on the owning member row. Locking only
    # an existing generation cannot protect the first-generation race.
    member = db.query(models.Member).filter(models.Member.id == member_id).with_for_update().first()
    if member is None:
        raise RefundDomainError(404, "Member not found")
    generation = (
        db.query(rm.RefundMembershipGeneration)
        .filter(
            rm.RefundMembershipGeneration.member_id == member_id,
            rm.RefundMembershipGeneration.is_active.is_(True),
        )
        .with_for_update()
        .first()
    )
    if generation is None:
        generation = rm.RefundMembershipGeneration(
            member_id=member_id, generation=1, is_active=True
        )
        db.add(generation)
        db.flush()
    return generation


def resolve_source(db: Session, source_kind: str, source_id):
    if source_kind == rm.RefundSourceKind.PAYROLL_LINE.value:
        row = (
            db.query(models.PayrollDeductionLine, models.PayrollDeduction)
            .join(models.PayrollDeduction, models.PayrollDeduction.id == models.PayrollDeductionLine.deduction_id)
            .filter(models.PayrollDeductionLine.id == source_id)
            .with_for_update(of=models.PayrollDeductionLine)
            .first()
        )
        if row is None:
            raise RefundDomainError(404, "Payroll deduction line not found")
        line, deduction = row
        if deduction.status != models.PayrollDeductionStatus.CONFIRMED:
            raise RefundDomainError(409, "Only confirmed payroll deduction lines can be reconciled")
        return {
            "kind": source_kind, "id": line.id, "member_id": deduction.member_id,
            "amount": money(line.amount), "loan_id": line.loan_id,
            "category": line.category.value, "period": deduction.deduction_month.isoformat(),
            "row": line,
        }
    if source_kind == rm.RefundSourceKind.LOAN_REPAYMENT.value:
        repayment = (
            db.query(models.LoanRepayment)
            .filter(models.LoanRepayment.id == source_id)
            .with_for_update()
            .first()
        )
        if repayment is None:
            raise RefundDomainError(404, "Loan repayment not found")
        if repayment.status != models.RepaymentVerificationStatus.VERIFIED:
            raise RefundDomainError(409, "Only verified loan repayments can be reconciled")
        return {
            "kind": source_kind, "id": repayment.id, "member_id": repayment.member_id,
            "amount": money(repayment.amount_claimed), "loan_id": repayment.loan_id,
            "category": "loan_repayment", "period": repayment.payment_month.isoformat() if repayment.payment_month else None,
            "row": repayment,
        }
    raise RefundDomainError(422, "Unsupported refund source kind")


def get_or_create_capacity(db: Session, facts):
    query = db.query(rm.RefundSourceCapacity).filter(
        rm.RefundSourceCapacity.source_kind == facts["kind"]
    )
    if facts["kind"] == rm.RefundSourceKind.PAYROLL_LINE.value:
        query = query.filter(rm.RefundSourceCapacity.payroll_line_id == facts["id"])
    else:
        query = query.filter(rm.RefundSourceCapacity.loan_repayment_id == facts["id"])
    capacity = query.with_for_update().first()
    if capacity is None:
        capacity = rm.RefundSourceCapacity(
            source_kind=facts["kind"],
            payroll_line_id=facts["id"] if facts["kind"] == rm.RefundSourceKind.PAYROLL_LINE.value else None,
            loan_repayment_id=facts["id"] if facts["kind"] == rm.RefundSourceKind.LOAN_REPAYMENT.value else None,
            member_id=facts["member_id"], source_amount=facts["amount"],
            verified_excess=ZERO, successful_exposure=ZERO, protected_hold=ZERO,
            blocked=True, block_reason="Awaiting source reconciliation",
        )
        db.add(capacity)
        db.flush()
    elif capacity.member_id != facts["member_id"] or money(capacity.source_amount) != facts["amount"]:
        capacity.blocked = True
        capacity.block_reason = "Source ownership or amount changed; manual review required"
        capacity.version += 1
        db.flush()
        raise RefundDomainError(409, capacity.block_reason)
    return capacity


def available_capacity(capacity):
    e = money(capacity.verified_excess)
    s = money(capacity.successful_exposure)
    h = money(capacity.protected_hold)
    # protected_hold is the aggregate of active and suspended reservations.
    # It is subtracted once here; do not subtract reservation rows again.
    try:
        return available_source_capacity(e, s, h, capacity.blocked)
    except RefundArithmeticError as exc:
        capacity.blocked = True
        capacity.block_reason = str(exc)
        raise RefundDomainError(409, capacity.block_reason) from exc


def append_event(db, entity_type, entity_id, event_type, actor_id, reason=None, payload=None):
    db.add(rm.RefundEvent(
        entity_type=entity_type, entity_id=entity_id, event_type=event_type,
        actor_user_id=actor_id, reason=reason, payload=payload,
    ))
