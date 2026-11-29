from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import loan_lifecycle, models
from tests.conftest import (
    auth_headers,
    make_admin_user,
    make_loan_type,
    make_member,
    make_member_user,
    make_settings,
)


def _fixture(db_session, suffix):
    member = make_member(
        db_session,
        psn=f"PSN-SUSPEND-{suffix}",
        email=f"suspend-{suffix}@example.com",
    )
    user = make_member_user(db_session, member)
    loan_type = make_loan_type(db_session, f"Suspension Loan {suffix}")
    admin = make_admin_user(
        db_session,
        username=f"suspend_{suffix}",
        super_admin=True,
    )
    return member, user, loan_type, admin


def _application(
    db_session,
    member,
    loan_type,
    *,
    status=models.LoanApplicationStatus.PENDING,
    payment_status=models.PaymentVerificationStatus.VERIFIED,
    fee_expires_on=None,
):
    application = models.LoanApplication(
        member_id=member.id,
        loan_type_id=loan_type.id,
        requested_amount=Decimal("500.00"),
        approved_amount=Decimal("500.00") if status == models.LoanApplicationStatus.APPROVED else None,
        approved_tenure_months=6 if status == models.LoanApplicationStatus.APPROVED else None,
        form_fee_amount=Decimal("0.00"),
        preferred_disbursement_date=date.today() + timedelta(days=30),
        payment_reference="TRF-SUSPENSION",
        receipt_image_base64="aGVsbG8=",
        receipt_content_type="image/png",
        payment_status=payment_status,
        payment_verified_at=datetime.utcnow()
        if payment_status == models.PaymentVerificationStatus.VERIFIED
        else None,
        fee_expires_on=fee_expires_on,
        status=status,
    )
    db_session.add(application)
    db_session.commit()
    db_session.refresh(application)
    return application


@pytest.mark.parametrize(
    "start_month, paid_on, expected",
    [
        (1, date(2026, 11, 29), date(2026, 12, 31)),
        (7, date(2026, 6, 30), date(2026, 6, 30)),
        (7, date(2026, 7, 1), date(2027, 6, 30)),
        (4, date(2026, 3, 31), date(2026, 3, 31)),
        (4, date(2026, 4, 1), date(2027, 3, 31)),
    ],
)
def test_fee_expiry_uses_the_payment_financial_year(start_month, paid_on, expected):
    settings = models.Settings(fiscal_year_start_month=start_month)
    verified_at = datetime.combine(paid_on, datetime.min.time())
    assert loan_lifecycle.fee_expiry_for_payment(settings, verified_at) == expected


def test_payment_verification_snapshots_the_fee_deadline(client, db_session):
    member, user, loan_type, admin = _fixture(db_session, uuid4().hex[:8])
    make_settings(db_session, fiscal_year_start_month=7)
    application = _application(
        db_session,
        member,
        loan_type,
        payment_status=models.PaymentVerificationStatus.AWAITING_VERIFICATION,
    )

    response = client.post(
        f"/api/loan-applications/{application.id}/verify-payment",
        json={"approved": True},
        headers=auth_headers(admin),
    )

    assert response.status_code == 200, response.text
    paid_on = response.json()["payment_verified_at"][:10]
    paid_year, paid_month, _ = map(int, paid_on.split("-"))
    fiscal_year = paid_year if paid_month >= 7 else paid_year - 1
    assert response.json()["fee_expires_on"] == f"{fiscal_year + 1}-06-30"
    db_session.refresh(application)
    assert application.fee_expires_on == date(fiscal_year + 1, 6, 30)


def test_suspension_replay_creates_one_audit_event(client, db_session):
    member, user, loan_type, _ = _fixture(db_session, uuid4().hex[:8])
    today = date.today()
    application = _application(
        db_session,
        member,
        loan_type,
        fee_expires_on=today + timedelta(days=90),
    )
    headers = {**auth_headers(user), "Idempotency-Key": f"suspend-{application.id}"}
    url = f"/api/loan-applications/{application.id}/suspend"
    payload = {"resume_on": (today + timedelta(days=14)).isoformat()}

    first = client.post(url, json=payload, headers=headers)
    replay = client.post(url, json=payload, headers=headers)

    assert first.status_code == 200, first.text
    assert replay.status_code == 200, replay.text
    assert replay.json() == first.json()
    assert first.json()["status"] == "suspended"
    assert first.json()["resume_status"] == "pending"
    assert (
        db_session.query(models.AuditEvent)
        .filter(
            models.AuditEvent.entity_id == str(application.id),
            models.AuditEvent.event_type == "loan_application.suspended",
        )
        .count()
        == 1
    )


def test_suspension_cannot_extend_beyond_the_fee_year(client, db_session):
    member, user, loan_type, _ = _fixture(db_session, uuid4().hex[:8])
    today = date.today()
    expiry = today + timedelta(days=30)
    application = _application(db_session, member, loan_type, fee_expires_on=expiry)

    response = client.post(
        f"/api/loan-applications/{application.id}/suspend",
        json={"resume_on": (expiry + timedelta(days=1)).isoformat()},
        headers=auth_headers(user),
    )

    assert response.status_code == 400
    assert "financial year" in response.json()["detail"]
    db_session.refresh(application)
    assert application.status == models.LoanApplicationStatus.PENDING


def test_suspension_requires_a_verified_fee(client, db_session):
    member, user, loan_type, _ = _fixture(db_session, uuid4().hex[:8])
    application = _application(
        db_session,
        member,
        loan_type,
        payment_status=models.PaymentVerificationStatus.AWAITING_VERIFICATION,
    )

    response = client.post(
        f"/api/loan-applications/{application.id}/suspend",
        json={"resume_on": (date.today() + timedelta(days=14)).isoformat()},
        headers=auth_headers(user),
    )

    assert response.status_code == 400
    assert "must be verified" in response.json()["detail"]


def test_suspension_resumes_on_its_end_date_without_a_new_fee_entry(
    client, db_session, monkeypatch
):
    member, user, loan_type, _ = _fixture(db_session, uuid4().hex[:8])
    today = date.today()
    resume_on = today + timedelta(days=14)
    expiry = today + timedelta(days=90)
    application = _application(db_session, member, loan_type, fee_expires_on=expiry)

    suspended = client.post(
        f"/api/loan-applications/{application.id}/suspend",
        json={"resume_on": resume_on.isoformat()},
        headers=auth_headers(user),
    )
    assert suspended.status_code == 200, suspended.text

    class FrozenDate(date):
        @classmethod
        def today(cls):
            return resume_on

    monkeypatch.setattr("app.loan_lifecycle.date", FrozenDate)
    resumed = client.post(
        f"/api/loan-applications/{application.id}/resume",
        headers=auth_headers(user),
    )

    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["status"] == "pending"
    assert resumed.json()["fee_expires_on"] == expiry.isoformat()
    db_session.refresh(application)
    assert application.suspended_at is None
    assert application.suspended_until is None
    assert application.resume_status is None
    assert (
        db_session.query(models.CashbookEntry)
        .filter(
            models.CashbookEntry.source == models.CashbookEntrySource.LOAN_FEE,
            models.CashbookEntry.source_id == application.id,
        )
        .count()
        == 0
    )
    assert (
        db_session.query(models.AuditEvent)
        .filter(
            models.AuditEvent.entity_id == str(application.id),
            models.AuditEvent.event_type == "loan_application.resumed",
        )
        .count()
        == 1
    )


def test_expired_fee_forfeits_the_application_and_blocks_disbursement(
    client, db_session
):
    member, user, loan_type, admin = _fixture(db_session, uuid4().hex[:8])
    application = _application(
        db_session,
        member,
        loan_type,
        status=models.LoanApplicationStatus.APPROVED,
        fee_expires_on=date.today() - timedelta(days=1),
    )

    detail = client.get(
        f"/api/loan-applications/{application.id}", headers=auth_headers(user)
    )

    assert detail.status_code == 200, detail.text
    assert detail.json()["status"] == "expired"
    assert detail.json()["fee_forfeited_at"] is not None
    assert detail.json()["can_reapply"] is True
    db_session.refresh(application)
    assert application.status == models.LoanApplicationStatus.EXPIRED
    assert application.fee_forfeited_at is not None
    assert (
        db_session.query(models.Notification)
        .filter(
            models.Notification.user_id == user.id,
            models.Notification.title == "Loan application fee expired",
        )
        .count()
        == 1
    )
    assert (
        db_session.query(models.AuditEvent)
        .filter(
            models.AuditEvent.entity_id == str(application.id),
            models.AuditEvent.event_type == "loan_application.fee_expired",
        )
        .count()
        == 1
    )

    blocked = client.post(
        f"/api/loan-applications/{application.id}/disburse",
        headers=auth_headers(admin),
    )
    assert blocked.status_code == 400
    assert "fee expired" in blocked.json()["detail"]


def test_suspended_application_cannot_be_rescheduled_or_decided(client, db_session):
    member, user, loan_type, admin = _fixture(db_session, uuid4().hex[:8])
    today = date.today()
    application = _application(
        db_session,
        member,
        loan_type,
        fee_expires_on=today + timedelta(days=90),
    )
    suspended = client.post(
        f"/api/loan-applications/{application.id}/suspend",
        json={"resume_on": (today + timedelta(days=14)).isoformat()},
        headers=auth_headers(user),
    )
    assert suspended.status_code == 200, suspended.text

    rescheduled = client.post(
        f"/api/loan-applications/{application.id}/reschedule",
        json={"preferred_disbursement_date": (today + timedelta(days=60)).isoformat()},
        headers=auth_headers(user),
    )
    decided = client.post(
        f"/api/loan-applications/{application.id}/decide",
        json={"approved": True, "approved_amount": "500.00", "approved_tenure_months": 6},
        headers=auth_headers(admin),
    )

    assert rescheduled.status_code == 400
    assert decided.status_code == 400
    db_session.refresh(application)
    assert application.status == models.LoanApplicationStatus.SUSPENDED


def test_cancelling_a_verified_application_marks_the_fee_forfeited(
    client, db_session
):
    member, user, loan_type, _ = _fixture(db_session, uuid4().hex[:8])
    application = _application(
        db_session,
        member,
        loan_type,
        fee_expires_on=date.today() + timedelta(days=90),
    )

    response = client.post(
        f"/api/loan-applications/{application.id}/cancel",
        headers=auth_headers(user),
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"
    assert response.json()["fee_forfeited_at"] is not None
    db_session.refresh(application)
    assert application.fee_forfeited_at == application.cancelled_at
