from datetime import date, datetime
from typing import Optional

from fastapi import Request
from sqlalchemy.orm import Session

from . import audit_service, models, notification_service
from .dividends import fiscal_year_bounds


def fee_expiry_for_payment(settings: models.Settings, verified_at: datetime) -> date:
    paid_on = verified_at.date()
    start_month = int(settings.fiscal_year_start_month or 1)
    fiscal_year = paid_on.year if paid_on.month >= start_month else paid_on.year - 1
    _, year_end = fiscal_year_bounds(settings, fiscal_year)
    return year_end


def _expire(db: Session, application: models.LoanApplication, request: Optional[Request]) -> bool:
    previous_status = application.status.value
    application.status = models.LoanApplicationStatus.EXPIRED
    application.fee_forfeited_at = datetime.utcnow()
    application.can_reapply = True
    application.suspended_at = None
    application.suspended_until = None
    application.resume_status = None
    notification_service.notify_member(
        db,
        application.member,
        category=models.NotificationCategory.LOAN,
        title="Loan application fee expired",
        body=(
            "The financial year for this application's loan fee has closed. "
            "The fee is forfeited and cannot be reused. Submit a new application "
            "with a new fee payment if you still need the loan."
        ),
        link_path="/dashboard",
    )
    audit_service.stage_event(
        db,
        actor=None,
        actor_username_override="system",
        event_type="loan_application.fee_expired",
        action="expire",
        entity_type="loan_application",
        entity_id=str(application.id),
        previous_values={"application_status": previous_status},
        new_values={
            "application_status": application.status.value,
            "fee_expires_on": application.fee_expires_on.isoformat()
            if application.fee_expires_on
            else None,
            "fee_forfeited_at": application.fee_forfeited_at.isoformat(),
        },
        request=request,
    )
    return True


def _resume(db: Session, application: models.LoanApplication, request: Optional[Request]) -> bool:
    previous_status = application.status.value
    resume_status = models.LoanApplicationStatus(application.resume_status)
    application.status = resume_status
    application.suspended_at = None
    application.suspended_until = None
    application.resume_status = None
    notification_service.notify_member(
        db,
        application.member,
        category=models.NotificationCategory.LOAN,
        title="Loan application resumed",
        body=(
            f"Your {application.loan_type.name} application has resumed and is now "
            f"{resume_status.value}. No new fee payment is required."
        ),
        link_path="/dashboard",
    )
    audit_service.stage_event(
        db,
        actor=None,
        actor_username_override="system",
        event_type="loan_application.resumed",
        action="resume",
        entity_type="loan_application",
        entity_id=str(application.id),
        previous_values={"application_status": previous_status},
        new_values={"application_status": application.status.value},
        request=request,
    )
    return True


def apply_due_lifecycle(
    db: Session,
    application: models.LoanApplication,
    *,
    today: Optional[date] = None,
    request: Optional[Request] = None,
) -> bool:
    today = today or date.today()
    if (
        application.resulting_loan_id
        or application.payment_status != models.PaymentVerificationStatus.VERIFIED
        or application.fee_expires_on is None
        or application.status
        not in (
            models.LoanApplicationStatus.PENDING,
            models.LoanApplicationStatus.APPROVED,
            models.LoanApplicationStatus.SUSPENDED,
        )
    ):
        return False
    if today > application.fee_expires_on:
        return _expire(db, application, request)
    if (
        application.status == models.LoanApplicationStatus.SUSPENDED
        and application.suspended_until is not None
        and today >= application.suspended_until
    ):
        return _resume(db, application, request)
    return False


def process_due_applications(
    db: Session,
    *,
    member_id=None,
    today: Optional[date] = None,
    request: Optional[Request] = None,
) -> int:
    today = today or date.today()
    query = db.query(models.LoanApplication).filter(
        models.LoanApplication.payment_status == models.PaymentVerificationStatus.VERIFIED,
        models.LoanApplication.resulting_loan_id.is_(None),
        models.LoanApplication.fee_expires_on.isnot(None),
        models.LoanApplication.status.in_(
            (
                models.LoanApplicationStatus.PENDING,
                models.LoanApplicationStatus.APPROVED,
                models.LoanApplicationStatus.SUSPENDED,
            )
        ),
        (models.LoanApplication.fee_expires_on < today)
        | (
            (models.LoanApplication.status == models.LoanApplicationStatus.SUSPENDED)
            & (models.LoanApplication.suspended_until <= today)
        ),
    )
    if member_id is not None:
        query = query.filter(models.LoanApplication.member_id == member_id)
    applications = query.with_for_update(of=models.LoanApplication).all()
    changed = 0
    for application in applications:
        changed += int(
            apply_due_lifecycle(db, application, today=today, request=request)
        )
    return changed
