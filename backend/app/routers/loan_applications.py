import logging
import uuid
from datetime import date, datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session, joinedload

from .. import (
    audit_service,
    cashbook,
    loan_lifecycle,
    models,
    notification_service,
    schemas,
)
from ..database import get_db
from ..deps import (
    get_current_user,
    require_admin,
    require_password_already_changed,
    require_permission,
    require_module_enabled,
    user_has_permission,
)
from ..idempotency import IdempotencyContext, idempotency_check
from ..self_conflict import (
    get_conflicted_member_ids,
    log_conflicted_view,
    mark_conflicted_reads,
    require_no_member_conflict,
)
from ..loan_calc import (
    compute_expected_end_date,
    compute_loan_terms,
    get_effective_terms,
    resolve_loan_terms,
)
from ..loan_rules import (
    assert_member_may_borrow,
    assert_no_other_active_loan_of_type,
    commit_or_conflict,
    flush_or_conflict,
)
from ..cooperative_branding import current_brand
from ..email_utils import (
    send_email,
    loan_disbursed_email_html,
    loan_rejected_email_html,
    payment_rejected_email_html,
)
from .settings import _get_or_create_settings

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/loan-applications",
    tags=["loan-applications"],
    dependencies=[Depends(require_module_enabled("loans"))],
)


def _to_detail_schema(app: models.LoanApplication) -> schemas.LoanApplicationOutWithDetails:
    return schemas.LoanApplicationOutWithDetails(
        **{
            field: getattr(app, field)
            for field in schemas.LoanApplicationOut.model_fields
            # Request-scoped, not a column: mark_conflicted_reads() fills
            # this in for whoever is doing the reading.
            if field != "conflicted"
        },
        member_name=app.member.name,
        member_psn=app.member.psn,
        loan_type_name=app.loan_type.name,
    )


def _to_receipt_schema(app: models.LoanApplication) -> schemas.LoanApplicationOutWithReceipt:
    return schemas.LoanApplicationOutWithReceipt(
        **_to_detail_schema(app).model_dump(),
        receipt_image_base64=app.receipt_image_base64,
    )


def _assert_can_view(app: models.LoanApplication, current_user: models.User, db: Session):
    if current_user.role == models.UserRole.ADMIN:
        if not user_has_permission(db, current_user, "loan.view"):
            raise HTTPException(status_code=403, detail="You do not have the 'loan.view' permission")
        return
    if current_user.member_id != app.member_id:
        raise HTTPException(status_code=403, detail="You can only view your own applications")


@router.post("", response_model=schemas.LoanApplicationOutWithDetails, status_code=201)
def submit_application(
    payload: schemas.LoanApplicationCreate,
    current_user: models.User = Depends(require_password_already_changed),
    db: Session = Depends(get_db),
):
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members can submit loan applications")

    member = db.query(models.Member).filter(models.Member.id == current_user.member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member record not found")

    assert_member_may_borrow(db, member)

    loan_type = (
        db.query(models.LoanType).filter(models.LoanType.id == payload.loan_type_id).first()
    )
    if not loan_type:
        raise HTTPException(status_code=404, detail="Loan type not found")
    if not loan_type.is_active:
        raise HTTPException(status_code=400, detail="This loan type is no longer active")
    if not loan_type.open_for_application:
        raise HTTPException(
            status_code=400, detail="This loan type isn't open for self-service application"
        )

    settings = _get_or_create_settings(db)

    was_restricted = False
    restriction_snapshot = None
    if member.loan_restricted:
        if settings.loan_restriction_behavior == models.LoanRestrictionBehavior.BLOCK:
            raise HTTPException(
                status_code=403,
                detail=(
                    "You currently can't apply for new loans. "
                    "Please contact the cooperative office."
                ),
            )
        # WARN: allow, but flag it for the admin reviewing this application
        was_restricted = True
        restriction_snapshot = member.restriction_reason

    # Tenure request: must not exceed the loan type's default tenure as
    # of today (equal is allowed -- effectively "no change requested").
    if payload.requested_tenure_months is not None:
        _, default_tenure_months, _ = get_effective_terms(db, loan_type, date.today())
        if payload.requested_tenure_months > default_tenure_months:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Requested tenure ({payload.requested_tenure_months} months) can't "
                    f"exceed this loan type's default tenure ({default_tenure_months} months)."
                ),
            )
        if payload.requested_tenure_months <= 0:
            raise HTTPException(status_code=400, detail="Requested tenure must be a positive number of months")

    if not payload.use_default_account and not payload.alternate_account_number:
        raise HTTPException(
            status_code=400,
            detail="Alternate account details are required when not using the default account",
        )

    application = models.LoanApplication(
        member_id=member.id,
        loan_type_id=loan_type.id,
        requested_amount=payload.requested_amount,
        requested_tenure_months=payload.requested_tenure_months,
        preferred_disbursement_date=payload.preferred_disbursement_date,
        use_default_account=payload.use_default_account,
        alternate_bank_name=payload.alternate_bank_name if not payload.use_default_account else None,
        alternate_account_name=payload.alternate_account_name if not payload.use_default_account else None,
        alternate_account_number=payload.alternate_account_number if not payload.use_default_account else None,
        member_notes=payload.member_notes,
        was_restricted_at_submission=was_restricted,
        restriction_reason_snapshot=restriction_snapshot,
        form_fee_amount=settings.loan_form_fee,
        payment_reference=payload.payment_reference,
        receipt_image_base64=payload.receipt_image_base64,
        receipt_content_type=payload.receipt_content_type,
        reapplied_from_id=payload.reapplied_from_id,
    )
    db.add(application)
    notification_service.notify_staff(
        db,
        permission_code="loan.review",
        category=models.NotificationCategory.LOAN,
        title="New loan application",
        body=(
            f"{member.name} applied for {payload.requested_amount} under "
            f"{loan_type.name}. Verify the form payment to start the review."
        ),
        link_path="/admin/loan-applications",
    )
    db.commit()
    db.refresh(application)

    application = (
        db.query(models.LoanApplication)
        .options(joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type))
        .filter(models.LoanApplication.id == application.id)
        .first()
    )
    return _to_detail_schema(application)


@router.get("", response_model=List[schemas.LoanApplicationOutWithDetails])
def list_applications(
    request: Request,
    status: Optional[models.LoanApplicationStatus] = None,
    payment_status: Optional[models.PaymentVerificationStatus] = None,
    undisbursed_only: bool = False,
    loan_type_id: Optional[uuid.UUID] = None,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(models.LoanApplication).options(
        joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type)
    )

    conflicted_member_ids = set()
    if current_user.role == models.UserRole.MEMBER:
        query = query.filter(models.LoanApplication.member_id == current_user.member_id)
    elif not user_has_permission(db, current_user, "loan.view"):
        raise HTTPException(status_code=403, detail="You do not have the 'loan.view' permission")
    else:
        # Conflicted applications stay in the queue and in every count --
        # flagged so the review/disbursal actions are the only things
        # that go quiet (see self_conflict.py's read policy).
        conflicted_member_ids = get_conflicted_member_ids(db, current_user)

    changed = loan_lifecycle.process_due_applications(
        db,
        member_id=current_user.member_id if current_user.role == models.UserRole.MEMBER else None,
        request=request,
    )
    if changed:
        db.commit()

    if status:
        query = query.filter(models.LoanApplication.status == status)
    if payment_status:
        query = query.filter(models.LoanApplication.payment_status == payment_status)
    if undisbursed_only:
        # Convenience filter for the admin "disbursement list" view --
        # approved but not yet turned into an actual Loan.
        query = query.filter(
            models.LoanApplication.status == models.LoanApplicationStatus.APPROVED,
            models.LoanApplication.resulting_loan_id.is_(None),
        )
    if loan_type_id:
        query = query.filter(models.LoanApplication.loan_type_id == loan_type_id)

    applications = query.order_by(models.LoanApplication.created_at.desc()).all()
    items = [_to_detail_schema(a) for a in applications]
    flagged = mark_conflicted_reads(items, conflicted_member_ids)
    log_conflicted_view(
        db,
        current_user,
        conflicted_count=flagged,
        action_description="browsed the loan applications",
        entity_type="loan_application",
        request=request,
    )
    return items


@router.get("/{application_id}", response_model=schemas.LoanApplicationOutWithReceipt)
def get_application(
    application_id: uuid.UUID,
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    application = (
        db.query(models.LoanApplication)
        .options(joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type))
        .filter(models.LoanApplication.id == application_id)
        .with_for_update(of=models.LoanApplication)
        .first()
    )
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    _assert_can_view(application, current_user, db)
    if loan_lifecycle.apply_due_lifecycle(db, application, request=request):
        db.commit()
        db.refresh(application)
    conflicted = application.member_id in get_conflicted_member_ids(db, current_user)
    if conflicted:
        log_conflicted_view(
            db,
            current_user,
            conflicted_count=1,
            action_description="viewed a loan application",
            entity_type="loan_application",
            entity_id=str(application.id),
            request=request,
        )
    item = _to_receipt_schema(application)
    item.conflicted = conflicted
    return item


@router.post("/{application_id}/verify-payment", response_model=schemas.LoanApplicationOutWithDetails)
def verify_payment(
    application_id: uuid.UUID,
    payload: schemas.PaymentVerificationRequest,
    request: Request,
    current_user: models.User = Depends(require_permission("loan.review")),
    db: Session = Depends(get_db),
):
    # Row lock (Section 18: concurrency foundation) -- prevents two admins
    # racing to verify/reject the same payment simultaneously, which
    # would otherwise both pass the AWAITING_VERIFICATION check before
    # either commits.
    application = (
        db.query(models.LoanApplication)
        .options(joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type))
        .filter(models.LoanApplication.id == application_id)
        # of=...: a bare FOR UPDATE with the joinedload outer joins above
        # is rejected by Postgres ("FOR UPDATE cannot be applied to the
        # nullable side of an outer join"); this locks only the
        # loan_applications row, which is the row the race is about.
        .with_for_update(of=models.LoanApplication)
        .first()
    )
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    require_no_member_conflict(
        db,
        current_user,
        application,
        action_description="review the loan-form payment for this application",
        permission_code="loan.review",
        entity_type="loan_application",
        entity_id=str(application.id),
        request=request,
    )

    if application.payment_status != models.PaymentVerificationStatus.AWAITING_VERIFICATION:
        raise HTTPException(status_code=400, detail="This payment has already been reviewed")

    previous_payment_status = application.payment_status.value
    previous_application_status = application.status
    terminal_application_status = previous_application_status in (
        models.LoanApplicationStatus.CANCELLED,
        models.LoanApplicationStatus.REJECTED,
        models.LoanApplicationStatus.SUSPENDED,
        models.LoanApplicationStatus.EXPIRED,
    )
    verified_at = datetime.utcnow()
    application.payment_verified_by_user_id = current_user.id
    application.payment_verified_at = verified_at

    if payload.approved:
        application.payment_status = models.PaymentVerificationStatus.VERIFIED
        application.fee_expires_on = loan_lifecycle.fee_expiry_for_payment(
            _get_or_create_settings(db), verified_at
        )
        if previous_application_status == models.LoanApplicationStatus.CANCELLED:
            application.fee_forfeited_at = verified_at
        try:
            cashbook.post_application_fee(db, application, actor_id=current_user.id)
        except cashbook.CashbookError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)
        if terminal_application_status:
            payment_notice_body = (
                f"Your payment for the {application.loan_type.name} application has been "
                f"verified. The application remains {previous_application_status.value}."
            )
        else:
            payment_notice_body = (
                f"Your payment for the {application.loan_type.name} application has been "
                "verified. The application now awaits a decision."
            )
        notification_service.notify_member(
            db,
            application.member,
            category=models.NotificationCategory.LOAN,
            title="Loan form payment verified",
            body=payment_notice_body,
            link_path="/dashboard",
        )
    else:
        if not payload.rejection_reason:
            raise HTTPException(status_code=400, detail="rejection_reason is required when rejecting a payment")
        application.payment_status = models.PaymentVerificationStatus.REJECTED
        application.fee_expires_on = None
        application.payment_rejection_reason = payload.rejection_reason
        if not terminal_application_status:
            # An invalid payment means a non-terminal application can't proceed.
            application.status = models.LoanApplicationStatus.REJECTED
            application.admin_notes = f"Payment not verified: {payload.rejection_reason}"
        if terminal_application_status:
            payment_notice_body = (
                f"Your payment for the {application.loan_type.name} application was not "
                f"verified: {payload.rejection_reason}. The application remains "
                f"{previous_application_status.value}."
            )
        else:
            payment_notice_body = (
                f"Your payment for the {application.loan_type.name} application was not "
                f"verified: {payload.rejection_reason}"
            )
        notification_service.notify_member(
            db,
            application.member,
            category=models.NotificationCategory.LOAN,
            title="Loan form payment could not be verified",
            body=payment_notice_body,
            link_path="/dashboard",
        )

    db.commit()
    db.refresh(application)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="loan_application.payment_verified" if payload.approved else "loan_application.payment_rejected",
        action="approve" if payload.approved else "reject",
        entity_type="loan_application",
        entity_id=str(application.id),
        previous_values={
            "payment_status": previous_payment_status,
            "application_status": previous_application_status.value,
        },
        new_values={
            "payment_status": application.payment_status.value,
            "application_status": application.status.value,
            "fee_expires_on": application.fee_expires_on.isoformat()
            if application.fee_expires_on
            else None,
        },
        reason=payload.rejection_reason,
        request=request,
    )

    # After the commit: a mail outage must never undo a reviewed payment.
    if not payload.approved and notification_service.member_allows_email(
        db, application.member, models.NotificationCategory.LOAN
    ):
        brand = current_brand(db)
        result = send_email(
            to=application.member.email,
            subject="Your loan form payment could not be verified",
            html=payment_rejected_email_html(
                member_name=application.member.name,
                loan_type_name=application.loan_type.name,
                reason=payload.rejection_reason,
                brand=brand,
            ),
            sender_name=brand.name,
            idempotency_key=f"loan-payment-rejected:{application.id}",
        )
        if not result.ok:
            logger.warning(
                "Loan form payment rejection email not delivered (status=%s)", result.status
            )
    return _to_detail_schema(application)



@router.post("/{application_id}/decide", response_model=schemas.LoanApplicationOutWithDetails)
def decide_application(
    application_id: uuid.UUID,
    payload: schemas.LoanDecisionRequest,
    request: Request,
    current_user: models.User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Records the approve/reject decision only -- does NOT create a Loan
    or send any email. Approving just makes the application eligible for
    a separate, explicit disbursement step (see /disburse below), so a
    member never sees a loan as "active" before money has actually moved.
    Rejection still emails the member, since that's a terminal outcome
    they need to know about; approval doesn't email because the member
    already sees the approved status on their dashboard, and the
    meaningful notification happens at actual disbursement."""
    # Segregation of duties (Section 12): approving and rejecting are
    # gated on separate permission codes from the catalogue, so a
    # cooperative can configure a role that may reject but not approve
    # (or vice versa) even though both flow through this one endpoint.
    required_permission = "loan.approve" if payload.approved else "loan.reject"
    if not user_has_permission(db, current_user, required_permission):
        raise HTTPException(
            status_code=403,
            detail=f"You do not have the '{required_permission}' permission for this action.",
        )

    application = (
        db.query(models.LoanApplication)
        .options(joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type))
        .filter(models.LoanApplication.id == application_id)
        # of=...: a bare FOR UPDATE with the joinedload outer joins above
        # is rejected by Postgres ("FOR UPDATE cannot be applied to the
        # nullable side of an outer join"); this locks only the
        # loan_applications row, which is the row the race is about.
        .with_for_update(of=models.LoanApplication)
        .first()
    )
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    require_no_member_conflict(
        db,
        current_user,
        application,
        action_description="approve or reject this loan application",
        permission_code=required_permission,
        entity_type="loan_application",
        entity_id=str(application.id),
        request=request,
    )

    loan_lifecycle.apply_due_lifecycle(db, application, request=request)
    if application.payment_status != models.PaymentVerificationStatus.VERIFIED:
        raise HTTPException(
            status_code=400,
            detail="This application's loan-form payment must be verified before a decision can be made",
        )
    if application.status == models.LoanApplicationStatus.EXPIRED:
        raise HTTPException(
            status_code=400,
            detail="This application's fee expired after its financial year closed. A new application and fee are required.",
        )
    if application.status == models.LoanApplicationStatus.SUSPENDED:
        raise HTTPException(
            status_code=400,
            detail="This application is suspended and cannot be decided until it resumes.",
        )
    if application.status != models.LoanApplicationStatus.PENDING:
        raise HTTPException(status_code=400, detail="This application has already been decided")

    application.reviewed_by_user_id = current_user.id
    application.reviewed_at = datetime.utcnow()
    application.admin_notes = payload.admin_notes

    if payload.approved:
        if not payload.approved_amount or payload.approved_amount <= 0:
            raise HTTPException(status_code=400, detail="approved_amount is required when approving")
        if not payload.approved_tenure_months or payload.approved_tenure_months <= 0:
            raise HTTPException(status_code=400, detail="approved_tenure_months is required when approving")

        approval_date = date.today()
        resolved = resolve_loan_terms(
            db, application.loan_type, approval_date, lock_configuration=True
        )
        interest_rate = resolved.interest_rate
        interest_mode = resolved.interest_mode
        interest_spread_months = resolved.interest_spread_months
        try:
            compute_loan_terms(
                payload.approved_amount,
                interest_rate,
                payload.approved_tenure_months,
                interest_mode,
                interest_spread_months,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Loan terms are misconfigured: {exc}")

        # Flag if the admin didn't simply grant what was requested, so the
        # reason is expected (not strictly enforced -- an admin might have
        # an obvious reason that doesn't need restating).
        application.approved_amount = payload.approved_amount
        application.approved_tenure_months = payload.approved_tenure_months
        application.tenure_decision_reason = payload.tenure_decision_reason
        application.approved_interest_rate = interest_rate
        application.approved_interest_mode = interest_mode
        application.approved_interest_spread_months = (
            interest_spread_months
            if interest_mode == models.InterestDeductionMode.SPREAD_FIRST_MONTHS
            else None
        )
        application.status = models.LoanApplicationStatus.APPROVED
        # resulting_loan_id stays null -- set only by /disburse below

        notification_service.notify_member(
            db,
            application.member,
            category=models.NotificationCategory.LOAN,
            title="Loan application approved",
            body=(
                f"Your {application.loan_type.name} application for "
                f"{application.approved_amount} was approved for "
                f"{application.approved_tenure_months} months. Disbursement is a "
                "separate step and will be confirmed when it happens."
            ),
            link_path="/dashboard",
        )

        db.commit()
        db.refresh(application)

        audit_service.log_event(
            db,
            actor=current_user,
            event_type="loan_application.approved",
            action="approve",
            entity_type="loan_application",
            entity_id=str(application.id),
            new_values={
                "approved_amount": application.approved_amount,
                "approved_tenure_months": application.approved_tenure_months,
                "approved_interest_rate": application.approved_interest_rate,
                "approved_interest_mode": application.approved_interest_mode,
                "approved_interest_spread_months": application.approved_interest_spread_months,
                "fee_amount": application.form_fee_amount,
            },
            reason=payload.admin_notes,
            request=request,
        )
    else:
        application.status = models.LoanApplicationStatus.REJECTED
        application.can_reapply = payload.can_reapply
        notification_service.notify_member(
            db,
            application.member,
            category=models.NotificationCategory.LOAN,
            title="Loan application not approved",
            body=(
                f"Your {application.loan_type.name} application for "
                f"{application.requested_amount} was not approved."
                + (f" Reason: {payload.admin_notes}" if payload.admin_notes else "")
            ),
            link_path="/dashboard",
        )
        db.commit()
        db.refresh(application)

        audit_service.log_event(
            db,
            actor=current_user,
            event_type="loan_application.rejected",
            action="reject",
            entity_type="loan_application",
            entity_id=str(application.id),
            new_values={"can_reapply": application.can_reapply},
            reason=payload.admin_notes,
            request=request,
        )

        brand = current_brand(db)
        if notification_service.member_allows_email(
            db, application.member, models.NotificationCategory.LOAN
        ):
            result = send_email(
                to=application.member.email,
                subject="Update on your loan application",
                html=loan_rejected_email_html(
                    member_name=application.member.name,
                    loan_type_name=application.loan_type.name,
                    requested_amount=application.requested_amount,
                    admin_notes=payload.admin_notes or "",
                    brand=brand,
                ),
                sender_name=brand.name,
                idempotency_key=f"loan-rejected:{application.id}",
            )
            if not result.ok:
                logger.warning(
                    "Loan rejection email not delivered (status=%s)", result.status
                )

    return _to_detail_schema(application)


@router.post("/{application_id}/disburse", response_model=schemas.LoanApplicationOutWithDetails)
def disburse_application(
    application_id: uuid.UUID,
    payload: schemas.DisburseRequest = schemas.DisburseRequest(),
    request: Request = None,
    current_user: models.User = Depends(require_permission("disbursement.submit")),
    db: Session = Depends(get_db),
    idem: IdempotencyContext = Depends(idempotency_check),
):
    """Actually creates the Loan and moves it to ACTIVE. This is the
    moment a loan really "starts" -- disbursement_date is always
    normalized to the 1st of the current month, regardless of the
    member's preferred_disbursement_date (which is only ever a
    preference). New approvals use the interest terms frozen at decision
    time; legacy approvals without snapshots fall back to the terms effective
    on the disbursement date. The universal fee is the application's paid
    snapshot. Sends the one detailed email covering everything the member needs.

    Balance deduction: if the admin selects existing active loan(s) of
    this member (via deduct_loan_ids or deduct_all_active), those loans
    are FULLY closed out (amount_repaid = total_repayable, status ->
    COMPLETED -- no partial deduction) and their combined outstanding
    balance is subtracted from what the member actually receives on this
    new loan. The new loan's own principal/interest/total_repayable are
    unaffected by this -- only net_disbursed (the payout) shrinks. If the
    deducted total would make net_disbursed negative, the disbursement is
    rejected with a clear error rather than silently going negative --
    an admin should resolve that manually (e.g. deduct fewer loans, or
    handle the shortfall outside the system) rather than have the app
    guess what to do.
    """
    if idem.cached_response is not None:
        return idem.cached_response

    # Row lock (Section 18/19): this is the highest-stakes concurrency
    # spot in the app -- two concurrent disburse calls for the same
    # application must not both create a Loan. Locking the application
    # row means the second concurrent request blocks until the first
    # commits, then sees resulting_loan_id already set and 400s cleanly.
    application = (
        db.query(models.LoanApplication)
        .options(joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type))
        .filter(models.LoanApplication.id == application_id)
        # of=...: a bare FOR UPDATE with the joinedload outer joins above
        # is rejected by Postgres ("FOR UPDATE cannot be applied to the
        # nullable side of an outer join"); this locks only the
        # loan_applications row, which is the row the race is about.
        .with_for_update(of=models.LoanApplication)
        .first()
    )
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    require_no_member_conflict(
        db,
        current_user,
        application,
        action_description="disburse this loan",
        permission_code="disbursement.submit",
        entity_type="loan_application",
        entity_id=str(application.id),
        request=request,
    )

    loan_lifecycle.apply_due_lifecycle(db, application, request=request)
    if application.status == models.LoanApplicationStatus.EXPIRED:
        raise HTTPException(
            status_code=400,
            detail="This application's fee expired after its financial year closed. A new application and fee are required.",
        )
    if application.status == models.LoanApplicationStatus.SUSPENDED:
        raise HTTPException(
            status_code=400,
            detail="This application is suspended and cannot be disbursed until it resumes.",
        )
    if application.status != models.LoanApplicationStatus.APPROVED:
        raise HTTPException(status_code=400, detail="Only approved applications can be disbursed")
    if application.resulting_loan_id:
        raise HTTPException(status_code=400, detail="This application has already been disbursed")

    # Re-checked here, not only at submission: approval and payout can be
    # weeks apart, and a member who went non-financial in between (e.g.
    # applied to withdraw) must not receive new credit.
    assert_member_may_borrow(db, application.member)

    loan_type = application.loan_type
    disbursement_date = date.today().replace(day=1)

    if application.approved_interest_rate is not None:
        interest_rate = application.approved_interest_rate
        interest_mode = application.approved_interest_mode
        interest_spread_months = application.approved_interest_spread_months
    else:
        resolved = resolve_loan_terms(
            db, loan_type, disbursement_date, lock_configuration=True
        )
        interest_rate = resolved.interest_rate
        interest_mode = resolved.interest_mode
        interest_spread_months = resolved.interest_spread_months
    try:
        terms = compute_loan_terms(
            application.approved_amount,
            interest_rate,
            application.approved_tenure_months,
            interest_mode,
            interest_spread_months,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Loan terms are misconfigured: {exc}")
    interest_amount = terms.interest_amount
    net_disbursed = terms.net_disbursed
    total_repayable = terms.total_repayable
    monthly_installment = terms.monthly_installment
    expected_end_date = compute_expected_end_date(disbursement_date, application.approved_tenure_months)

    if application.use_default_account:
        disbursement_bank_name = application.member.bank_name
        disbursement_account_name = application.member.name
        disbursement_account_number = application.member.account_number
    else:
        disbursement_bank_name = application.alternate_bank_name
        disbursement_account_name = application.alternate_account_name
        disbursement_account_number = application.alternate_account_number

    # --- Balance deduction (Round 2 feature) ---
    # Also locked: an old loan being closed out here must not be
    # concurrently modified by, e.g., a repayment being verified against
    # it at the same moment.
    active_loans_query = (
        db.query(models.Loan)
        .filter(
            models.Loan.member_id == application.member_id,
            models.Loan.status == models.LoanStatus.ACTIVE,
        )
        .with_for_update()
    )
    loans_to_deduct = []
    if payload.deduct_all_active:
        loans_to_deduct = active_loans_query.all()
    elif payload.deduct_loan_ids:
        loans_to_deduct = active_loans_query.filter(models.Loan.id.in_(payload.deduct_loan_ids)).all()
        found_ids = {loan.id for loan in loans_to_deduct}
        missing = set(payload.deduct_loan_ids) - found_ids
        if missing:
            raise HTTPException(
                status_code=400,
                detail=f"These loan IDs are not this member's active loans: {missing}",
            )

    total_deducted = sum((loan.total_repayable - loan.amount_repaid) for loan in loans_to_deduct)
    if total_deducted > net_disbursed:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Selected loans total {total_deducted} outstanding, which exceeds this loan's "
                f"net disbursed amount of {net_disbursed}. Deduct fewer loans, or handle the "
                f"shortfall outside the system."
            ),
        )

    assert_no_other_active_loan_of_type(
        db,
        application.member_id,
        loan_type.id,
        exclude_loan_ids=[old_loan.id for old_loan in loans_to_deduct],
    )

    # What the offset is made of, computed while the old balances are
    # still intact: the cashbook settles those loans' principal and
    # recognises the interest they had accrued.
    offset_principal = cashbook.ZERO
    offset_interest = cashbook.ZERO
    for old_loan in loans_to_deduct:
        outstanding = cashbook.money(old_loan.total_repayable - old_loan.amount_repaid)
        portion = cashbook.loan_interest_for_payment(
            old_loan, outstanding, repaid_before=old_loan.amount_repaid
        )
        offset_interest += portion
        offset_principal += outstanding - portion

    # Close out offset loans before inserting the new row: the partial
    # unique index on (member_id, loan_type_id) WHERE status='active'
    # would otherwise see the old same-type loan still ACTIVE and reject
    # the disbursement that is replacing it.
    for old_loan in loans_to_deduct:
        old_loan.amount_repaid = old_loan.total_repayable
        old_loan.status = models.LoanStatus.COMPLETED

    loan = models.Loan(
        member_id=application.member_id,
        loan_type_id=loan_type.id,
        principal=application.approved_amount,
        interest_amount=interest_amount,
        net_disbursed=net_disbursed - total_deducted,
        total_repayable=total_repayable,
        monthly_installment=monthly_installment,
        interest_mode=interest_mode,
        interest_spread_months=(
            interest_spread_months
            if interest_mode == models.InterestDeductionMode.SPREAD_FIRST_MONTHS
            else None
        ),
        interest_installment=terms.interest_installment,
        fee_amount=application.form_fee_amount,
        fee_paid_via_application=True,
        disbursement_date=disbursement_date,
        expected_end_date=expected_end_date,
        disbursement_bank_name=disbursement_bank_name,
        disbursement_account_name=disbursement_account_name,
        disbursement_account_number=disbursement_account_number,
        amount_repaid=0,
        status=models.LoanStatus.ACTIVE,
        notes=f"Disbursed from application {application.id}",
    )
    db.add(loan)
    flush_or_conflict(db)  # get loan.id without a full commit yet

    for old_loan in loans_to_deduct:
        old_loan.notes = (
            (old_loan.notes + " " if old_loan.notes else "")
            + f"Closed out via offset against new loan {loan.id} disbursed {disbursement_date}."
        )

    try:
        cashbook.post_loan_disbursement(
            db,
            loan,
            offset_principal=offset_principal,
            offset_interest=offset_interest,
            actor_id=current_user.id,
        )
    except cashbook.CashbookError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    application.resulting_loan_id = loan.id

    notification_service.notify_member(
        db,
        application.member,
        category=models.NotificationCategory.LOAN,
        title="Loan disbursed",
        body=(
            f"Your {loan_type.name} has been disbursed. Net amount received: "
            f"{net_disbursed - total_deducted}. Monthly installment: {monthly_installment}."
        ),
        link_path="/dashboard",
    )

    commit_or_conflict(db)
    db.refresh(application)

    if notification_service.member_allows_email(
        db, application.member, models.NotificationCategory.LOAN
    ):
        brand = current_brand(db)
        result = send_email(
            to=application.member.email,
            subject="Your loan has been disbursed",
            html=loan_disbursed_email_html(
                member_name=application.member.name,
                loan_type_name=loan_type.name,
                approved_amount=application.approved_amount,
                interest_amount=interest_amount,
                net_disbursed=net_disbursed - total_deducted,
                total_repayable=total_repayable,
                monthly_installment=monthly_installment,
                tenure_months=application.approved_tenure_months,
                disbursement_date=disbursement_date,
                expected_end_date=expected_end_date,
                disbursement_bank_name=disbursement_bank_name,
                disbursement_account_name=disbursement_account_name,
                disbursement_account_number=disbursement_account_number,
                deducted_amount=total_deducted if total_deducted else None,
                brand=brand,
            ),
            sender_name=brand.name,
            idempotency_key=f"loan-disbursed:{loan.id}",
        )
        if not result.ok:
            logger.warning("Loan disbursement email not delivered (status=%s)", result.status)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="loan_application.disbursed",
        action="disburse",
        entity_type="loan_application",
        entity_id=str(application.id),
        new_values={
            "resulting_loan_id": str(loan.id),
            "net_disbursed": str(net_disbursed - total_deducted),
            "deducted_loan_ids": [str(l.id) for l in loans_to_deduct],
        },
        request=request,
    )

    result = _to_detail_schema(application)
    idem.store(result.model_dump() if hasattr(result, "model_dump") else result)
    return result


@router.post("/{application_id}/cancel", response_model=schemas.LoanApplicationOutWithDetails)
def cancel_application(
    application_id: uuid.UUID,
    request: Request,
    current_user: models.User = Depends(require_password_already_changed),
    db: Session = Depends(get_db),
    idem: IdempotencyContext = Depends(idempotency_check),
):
    """Member cancels their own application before it's disbursed. The
    loan-form fee is NOT refunded -- cancelling is a deliberate choice
    with that tradeoff; the frontend should warn about this and suggest
    /reschedule instead if the member just wants a different date."""
    if idem.cached_response is not None:
        return idem.cached_response
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members can cancel their own applications")

    application = (
        db.query(models.LoanApplication)
        .options(joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type))
        .filter(models.LoanApplication.id == application_id)
        .with_for_update(of=models.LoanApplication)
        .first()
    )
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")
    if application.member_id != current_user.member_id:
        raise HTTPException(status_code=403, detail="You can only cancel your own applications")

    loan_lifecycle.apply_due_lifecycle(db, application, request=request)
    cancellable = application.status in (
        models.LoanApplicationStatus.PENDING,
        models.LoanApplicationStatus.APPROVED,
        models.LoanApplicationStatus.SUSPENDED,
    ) and not application.resulting_loan_id
    if not cancellable:
        raise HTTPException(
            status_code=400,
            detail="This application can no longer be cancelled (already disbursed, rejected, expired, or cancelled).",
        )

    previous_application_status = application.status.value
    application.status = models.LoanApplicationStatus.CANCELLED
    application.cancelled_at = datetime.utcnow()
    if (
        application.payment_status == models.PaymentVerificationStatus.VERIFIED
        and application.fee_forfeited_at is None
    ):
        application.fee_forfeited_at = application.cancelled_at
    application.suspended_at = None
    application.suspended_until = None
    application.resume_status = None
    # Approved-but-undisbursed applications still owed staff a payout, so
    # the queue must not silently lose them.
    notification_service.notify_staff(
        db,
        permission_code="loan.review",
        category=models.NotificationCategory.LOAN,
        title="Loan application cancelled",
        body=(
            f"{application.member.name} cancelled their "
            f"{application.loan_type.name} application for "
            f"{application.approved_amount or application.requested_amount}. "
            "Any verified loan fee is forfeited and will not be refunded or reused."
        ),
        link_path="/admin/loan-applications",
    )
    cancellation_values = {"application_status": application.status.value}
    if application.fee_forfeited_at:
        cancellation_values["fee_forfeited_at"] = application.fee_forfeited_at.isoformat()
    audit_service.stage_event(
        db,
        actor=current_user,
        event_type="loan_application.cancelled",
        action="cancel",
        entity_type="loan_application",
        entity_id=str(application.id),
        previous_values={"application_status": previous_application_status},
        new_values=cancellation_values,
        request=request,
    )
    result = _to_detail_schema(application)
    if idem.key:
        idem.store(result.model_dump(mode="json"), status_code=200)
    else:
        db.commit()
    db.refresh(application)
    return result


@router.post("/{application_id}/suspend", response_model=schemas.LoanApplicationOutWithDetails)
def suspend_application(
    application_id: uuid.UUID,
    payload: schemas.SuspendLoanApplicationRequest,
    request: Request,
    current_user: models.User = Depends(require_password_already_changed),
    db: Session = Depends(get_db),
    idem: IdempotencyContext = Depends(idempotency_check),
):
    if idem.cached_response is not None:
        return idem.cached_response
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members can suspend their own applications")

    application = (
        db.query(models.LoanApplication)
        .options(joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type))
        .filter(models.LoanApplication.id == application_id)
        .with_for_update(of=models.LoanApplication)
        .first()
    )
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")
    if application.member_id != current_user.member_id:
        raise HTTPException(status_code=403, detail="You can only suspend your own applications")

    loan_lifecycle.apply_due_lifecycle(db, application, request=request)
    if application.status not in (
        models.LoanApplicationStatus.PENDING,
        models.LoanApplicationStatus.APPROVED,
    ) or application.resulting_loan_id:
        raise HTTPException(
            status_code=400,
            detail="Only pending or approved, undisbursed applications can be suspended.",
        )
    if application.payment_status != models.PaymentVerificationStatus.VERIFIED:
        raise HTTPException(
            status_code=400,
            detail="The loan fee must be verified before the application can be suspended.",
        )
    if application.fee_expires_on is None:
        if application.payment_verified_at is None:
            raise HTTPException(
                status_code=400,
                detail="This application has no recorded fee-payment year. Contact the cooperative office.",
            )
        settings = db.query(models.Settings).first()
        if settings is None:
            raise HTTPException(
                status_code=400,
                detail="The cooperative's financial-year settings are missing. Contact the office.",
            )
        application.fee_expires_on = loan_lifecycle.fee_expiry_for_payment(
            settings, application.payment_verified_at
        )

    today = date.today()
    if payload.resume_on <= today:
        raise HTTPException(status_code=400, detail="The suspension end date must be in the future.")
    if payload.resume_on > application.fee_expires_on:
        raise HTTPException(
            status_code=400,
            detail=(
                "The suspension cannot extend beyond the fee's financial year, which ends "
                f"on {application.fee_expires_on.isoformat()}."
            ),
        )

    previous_status = application.status.value
    application.status = models.LoanApplicationStatus.SUSPENDED
    application.suspended_at = datetime.utcnow()
    application.suspended_until = payload.resume_on
    application.resume_status = previous_status

    notification_service.notify_member(
        db,
        application.member,
        category=models.NotificationCategory.LOAN,
        title="Loan application suspended",
        body=(
            f"Your {application.loan_type.name} application is suspended until "
            f"{payload.resume_on.isoformat()}. The verified fee remains available only through "
            f"{application.fee_expires_on.isoformat()}."
        ),
        link_path="/dashboard",
    )
    notification_service.notify_staff(
        db,
        permission_code="loan.review",
        category=models.NotificationCategory.LOAN,
        title="Loan application suspended",
        body=(
            f"{application.member.name} suspended their {application.loan_type.name} "
            f"application until {payload.resume_on.isoformat()}."
        ),
        link_path="/admin/loan-applications?queue=suspended",
    )
    audit_service.stage_event(
        db,
        actor=current_user,
        event_type="loan_application.suspended",
        action="suspend",
        entity_type="loan_application",
        entity_id=str(application.id),
        previous_values={"application_status": previous_status},
        new_values={
            "application_status": application.status.value,
            "suspended_until": payload.resume_on.isoformat(),
            "resume_status": previous_status,
            "fee_expires_on": application.fee_expires_on.isoformat(),
        },
        request=request,
    )
    result = _to_detail_schema(application)
    if idem.key:
        idem.store(result.model_dump(mode="json"), status_code=200)
    else:
        db.commit()
    db.refresh(application)
    return result


@router.post("/{application_id}/resume", response_model=schemas.LoanApplicationOutWithDetails)
def resume_application(
    application_id: uuid.UUID,
    request: Request,
    current_user: models.User = Depends(require_password_already_changed),
    db: Session = Depends(get_db),
    idem: IdempotencyContext = Depends(idempotency_check),
):
    if idem.cached_response is not None:
        return idem.cached_response
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members can resume their own applications")

    application = (
        db.query(models.LoanApplication)
        .options(joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type))
        .filter(models.LoanApplication.id == application_id)
        .with_for_update(of=models.LoanApplication)
        .first()
    )
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")
    if application.member_id != current_user.member_id:
        raise HTTPException(status_code=403, detail="You can only resume your own applications")

    changed = loan_lifecycle.apply_due_lifecycle(db, application, request=request)
    if application.status != models.LoanApplicationStatus.SUSPENDED:
        if not changed:
            raise HTTPException(status_code=400, detail="This application is not suspended")
        result = _to_detail_schema(application)
        if idem.key:
            idem.store(result.model_dump(mode="json"), status_code=200)
        else:
            db.commit()
        db.refresh(application)
        return result

    raise HTTPException(
        status_code=400,
        detail=(
            "This application remains suspended until "
            f"{application.suspended_until.isoformat()} and will resume automatically then."
        ),
    )


@router.post("/{application_id}/reschedule", response_model=schemas.LoanApplicationOutWithDetails)
def reschedule_application(
    application_id: uuid.UUID,
    payload: schemas.RescheduleRequest,
    request: Request,
    current_user: models.User = Depends(require_password_already_changed),
    db: Session = Depends(get_db),
    idem: IdempotencyContext = Depends(idempotency_check),
):
    """Member updates their preferred disbursement date WITHOUT
    cancelling -- no fee impact at all, since the application itself
    isn't ending. Same eligibility window as /cancel."""
    if idem.cached_response is not None:
        return idem.cached_response
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members can reschedule their own applications")

    application = (
        db.query(models.LoanApplication)
        .options(joinedload(models.LoanApplication.member), joinedload(models.LoanApplication.loan_type))
        .filter(models.LoanApplication.id == application_id)
        .with_for_update(of=models.LoanApplication)
        .first()
    )
    if not application:
        raise HTTPException(status_code=404, detail="Application not found")
    if application.member_id != current_user.member_id:
        raise HTTPException(status_code=403, detail="You can only reschedule your own applications")

    loan_lifecycle.apply_due_lifecycle(db, application, request=request)
    reschedulable = application.status in (
        models.LoanApplicationStatus.PENDING,
        models.LoanApplicationStatus.APPROVED,
    ) and not application.resulting_loan_id
    if not reschedulable:
        raise HTTPException(
            status_code=400,
            detail=(
                "This application can no longer be rescheduled (already disbursed, rejected, "
                "suspended, expired, or cancelled)."
            ),
        )

    previous_disbursement_date = application.preferred_disbursement_date
    application.preferred_disbursement_date = payload.preferred_disbursement_date
    audit_service.stage_event(
        db,
        actor=current_user,
        event_type="loan_application.rescheduled",
        action="reschedule",
        entity_type="loan_application",
        entity_id=str(application.id),
        previous_values={
            "preferred_disbursement_date": (
                previous_disbursement_date.isoformat() if previous_disbursement_date else None
            )
        },
        new_values={"preferred_disbursement_date": payload.preferred_disbursement_date.isoformat()},
        request=request,
    )
    result = _to_detail_schema(application)
    if idem.key:
        idem.store(result.model_dump(mode="json"), status_code=200)
    else:
        db.commit()
    db.refresh(application)
    return result


@router.post("/{application_id}/reapply", response_model=schemas.LoanApplicationOutWithDetails, status_code=201)
def reapply(
    application_id: uuid.UUID,
    payload: schemas.ReapplyRequest,
    current_user: models.User = Depends(require_password_already_changed),
    db: Session = Depends(get_db),
):
    """Creates a new application from a rejected or fee-expired one.
    Always requires fresh payment proof: rejected applications consumed
    their fee, and an expired fee is forfeited and cannot be reused."""
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members can reapply")

    original = (
        db.query(models.LoanApplication)
        .options(
            joinedload(models.LoanApplication.member),
            joinedload(models.LoanApplication.loan_type),
        )
        .filter(models.LoanApplication.id == application_id)
        .with_for_update(of=models.LoanApplication)
        .first()
    )
    if not original:
        raise HTTPException(status_code=404, detail="Original application not found")
    if original.member_id != current_user.member_id:
        raise HTTPException(status_code=403, detail="You can only reapply from your own applications")
    loan_lifecycle.apply_due_lifecycle(db, original, request=request)
    if original.status not in (
        models.LoanApplicationStatus.REJECTED,
        models.LoanApplicationStatus.EXPIRED,
    ):
        raise HTTPException(
            status_code=400,
            detail="Only rejected or fee-expired applications can be reapplied from",
        )
    if not original.can_reapply:
        raise HTTPException(
            status_code=403,
            detail="This application isn't eligible for reapplication. Please contact the cooperative office.",
        )

    create_payload = schemas.LoanApplicationCreate(
        loan_type_id=original.loan_type_id,
        requested_amount=payload.requested_amount or original.requested_amount,
        requested_tenure_months=payload.requested_tenure_months
        if payload.requested_tenure_months is not None
        else original.requested_tenure_months,
        preferred_disbursement_date=payload.preferred_disbursement_date,
        use_default_account=payload.use_default_account,
        alternate_bank_name=payload.alternate_bank_name,
        alternate_account_name=payload.alternate_account_name,
        alternate_account_number=payload.alternate_account_number,
        member_notes=payload.member_notes,
        payment_reference=payload.payment_reference,
        receipt_image_base64=payload.receipt_image_base64,
        receipt_content_type=payload.receipt_content_type,
        reapplied_from_id=original.id,
    )
    return submit_application(create_payload, current_user, db)
