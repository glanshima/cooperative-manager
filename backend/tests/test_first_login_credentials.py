import hashlib
import re
from datetime import datetime, timedelta

import jwt
import pytest

from app import models
from app.auth import SECRET_KEY, decode_access_token, verify_password
from app.email_utils import EmailResult, PROVIDER_ERROR, SENT
from tests.conftest import (
    auth_headers,
    make_admin_user,
    make_member,
    make_member_user,
)


def _issue_login(client, db_session, admin, member):
    return client.post(
        "/api/auth/create-member-login",
        json={"member_id": str(member.id)},
        headers=auth_headers(admin),
    )


def _member_user(db_session, member):
    return (
        db_session.query(models.User)
        .filter(models.User.member_id == member.id, models.User.role == models.UserRole.MEMBER)
        .one()
    )


def _setup_token_from_email(sent):
    match = re.search(r"token=([A-Za-z0-9_-]+)", sent[0]["html"])
    assert match is not None
    return match.group(1)


@pytest.mark.parametrize("browser_session", ["stale", "other_account"])
def test_email_setup_link_activates_pending_account_once(
    client, db_session, monkeypatch, browser_session
):
    admin = make_admin_user(
        db_session,
        username=f"first_login_email_admin_{browser_session}",
        super_admin=True,
    )
    member = make_member(db_session, psn="PSN-FIRST-EMAIL", email="first-email@example.com")
    sent = []

    def fake_send(**kwargs):
        sent.append(kwargs)
        return EmailResult(True, SENT, message_id="msg_first_login")

    monkeypatch.setattr("app.credential_service.send_email", fake_send)

    response = _issue_login(client, db_session, admin, member)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["delivery_method"] == "email"
    assert body["delivery_status"] == "sent"
    assert body["temporary_password"] is None
    assert body["account_status"] == "pending"
    assert len(sent) == 1
    assert sent[0]["to"] == member.email
    assert sent[0]["idempotency_key"].startswith("first-login:")

    user = _member_user(db_session, member)
    record = db_session.query(models.PasswordResetToken).filter_by(user_id=user.id).one()
    raw_token = _setup_token_from_email(sent)
    assert user.account_status == models.AccountStatus.PENDING
    assert user.is_active is False
    assert user.must_change_password is True
    assert record.purpose == models.PasswordTokenPurpose.FIRST_LOGIN
    assert record.delivery_method == models.CredentialDeliveryMethod.EMAIL
    assert record.delivery_status == models.CredentialDeliveryStatus.SENT
    assert record.token_hash == hashlib.sha256(raw_token.encode()).hexdigest()
    assert record.token_hash != raw_token
    assert 29 <= (record.expires_at - record.created_at).total_seconds() / 60 <= 31

    assert client.post("/api/auth/verify-setup-token", json={"token": raw_token}).status_code == 200
    blocked_login = client.post(
        "/api/auth/login",
        json={"username": member.psn, "password": "Anything123!"},
    )
    assert blocked_login.status_code == 401

    headers = (
        {"Authorization": "Bearer stale-local-session"}
        if browser_session == "stale"
        else auth_headers(admin)
    )
    changed = client.post(
        "/api/auth/change-password",
        json={"setup_token": raw_token, "new_password": "ChosenPassword123!"},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["account_status"] == "active"
    assert changed.json()["must_change_password"] is False

    db_session.refresh(user)
    db_session.refresh(record)
    assert user.account_status == models.AccountStatus.ACTIVE
    assert user.is_active is True
    assert verify_password("ChosenPassword123!", user.password_hash)
    assert record.used_at is not None

    replay = client.post(
        "/api/auth/change-password",
        json={"setup_token": raw_token, "new_password": "AnotherPassword123!"},
    )
    assert replay.status_code == 400

    login = client.post(
        "/api/auth/login",
        json={"username": member.psn, "password": "ChosenPassword123!"},
    )
    assert login.status_code == 200

    audit_rows = (
        db_session.query(models.AuditEvent)
        .filter(models.AuditEvent.entity_id == str(user.id))
        .all()
    )
    audit_text = " ".join(
        f"{row.reason or ''} {row.new_values or ''} {row.previous_values or ''}"
        for row in audit_rows
    )
    assert raw_token not in audit_text
    assert "ChosenPassword123!" not in audit_text


def test_email_failure_keeps_account_pending_without_password_fallback(
    client, db_session, monkeypatch
):
    admin = make_admin_user(db_session, username="first_login_fail_admin", super_admin=True)
    member = make_member(db_session, psn="PSN-FIRST-FAIL", email="fail@example.com")

    def fake_send(**kwargs):
        return EmailResult(False, PROVIDER_ERROR, detail="HTTP 503")

    monkeypatch.setattr("app.credential_service.send_email", fake_send)

    response = _issue_login(client, db_session, admin, member)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["delivery_status"] == "failed"
    assert body["temporary_password"] is None
    assert "remains pending" in body["message"]

    user = _member_user(db_session, member)
    record = db_session.query(models.PasswordResetToken).filter_by(user_id=user.id).one()
    assert user.account_status == models.AccountStatus.PENDING
    assert record.delivery_attempts == 1
    assert record.delivery_detail == "HTTP 503"
    assert (
        db_session.query(models.AuditEvent)
        .filter(
            models.AuditEvent.entity_id == str(user.id),
            models.AuditEvent.event_type == "auth.credential_delivery_failed",
        )
        .count()
        == 1
    )

    member.email = None
    db_session.commit()
    replacement = client.post(
        "/api/auth/reset-member-password",
        json={"member_id": str(member.id)},
        headers=auth_headers(admin),
    )
    assert replacement.status_code == 200, replacement.text
    assert replacement.json()["delivery_method"] == "temporary_password"
    assert replacement.json()["temporary_password"]


def test_temporary_password_allows_only_setup_then_activates_account(client, db_session):
    admin = make_admin_user(db_session, username="first_login_temp_admin", super_admin=True)
    member = make_member(db_session, psn="PSN-FIRST-TEMP", email=None)
    response = _issue_login(client, db_session, admin, member)
    assert response.status_code == 201, response.text
    body = response.json()
    temporary_password = body["temporary_password"]
    assert temporary_password
    assert body["delivery_method"] == "temporary_password"
    assert body["delivery_status"] == "displayed"

    user = _member_user(db_session, member)
    record = db_session.query(models.PasswordResetToken).filter_by(user_id=user.id).one()
    assert record.token_hash == hashlib.sha256(temporary_password.encode()).hexdigest()
    assert record.token_hash != temporary_password
    assert user.password_hash != temporary_password
    assert verify_password(temporary_password, user.password_hash)
    assert 23 <= (record.expires_at - record.created_at).total_seconds() / 3600 <= 25

    login = client.post(
        "/api/auth/login",
        json={"username": member.psn, "password": temporary_password},
    )
    assert login.status_code == 200, login.text
    assert login.json()["must_change_password"] is True
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    db_session.refresh(record)
    assert record.used_at is not None

    replay = client.post(
        "/api/auth/login",
        json={"username": member.psn, "password": temporary_password},
    )
    assert replay.status_code == 401

    assert client.get("/api/auth/me", headers=headers).status_code == 200
    blocked = client.get("/api/members", headers=headers)
    assert blocked.status_code == 403
    assert "setting up" in blocked.json()["detail"]

    changed = client.post(
        "/api/auth/change-password",
        json={"current_password": temporary_password, "new_password": "MemberChosen123!"},
        headers=headers,
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["account_status"] == "active"
    assert client.get("/api/auth/me", headers=headers).status_code == 200

    old_login = client.post(
        "/api/auth/login",
        json={"username": member.psn, "password": temporary_password},
    )
    assert old_login.status_code == 401
    new_login = client.post(
        "/api/auth/login",
        json={"username": member.psn, "password": "MemberChosen123!"},
    )
    assert new_login.status_code == 200


@pytest.mark.parametrize(
    "account_status",
    [models.AccountStatus.SUSPENDED, models.AccountStatus.DEACTIVATED],
)
def test_reset_cannot_reactivate_an_inactive_login(client, db_session, account_status):
    admin = make_admin_user(db_session, username=f"inactive_reset_{account_status.value}", super_admin=True)
    member = make_member(db_session, psn=f"PSN-INACTIVE-{account_status.value}", email=None)
    _issue_login(client, db_session, admin, member)
    user = _member_user(db_session, member)
    user.account_status = account_status
    user.is_active = False
    db_session.commit()
    original_hash = user.password_hash

    response = client.post(
        "/api/auth/reset-member-password",
        json={"member_id": str(member.id)},
        headers=auth_headers(admin),
    )

    assert response.status_code == 409, response.text
    db_session.refresh(user)
    assert user.account_status == account_status
    assert user.is_active is False
    assert user.password_hash == original_hash
    assert db_session.query(models.PasswordResetToken).filter_by(user_id=user.id).count() == 1


def test_legacy_member_token_without_session_identifier_is_rejected(client, db_session):
    member = make_member(db_session, psn="PSN-LEGACY-SESSION")
    make_member_user(db_session, member)
    login = client.post(
        "/api/auth/login",
        json={"username": member.psn, "password": "Passw0rd!"},
    )
    assert login.status_code == 200
    payload = decode_access_token(login.json()["access_token"])
    assert payload is not None and payload.get("jti")
    payload.pop("jti")
    legacy_token = jwt.encode(payload, SECRET_KEY, algorithm="HS256")

    assert client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {legacy_token}"},
    ).status_code == 401


def test_replacement_invalidates_old_credentials_and_sessions(client, db_session):
    admin = make_admin_user(db_session, username="first_login_replace_admin", super_admin=True)
    member = make_member(db_session, psn="PSN-FIRST-REPLACE", email=None)
    first = _issue_login(client, db_session, admin, member).json()
    first_password = first["temporary_password"]
    user = _member_user(db_session, member)
    first_record = db_session.query(models.PasswordResetToken).filter_by(user_id=user.id).one()

    first_login = client.post(
        "/api/auth/login",
        json={"username": member.psn, "password": first_password},
    )
    old_headers = {"Authorization": f"Bearer {first_login.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=old_headers).status_code == 200

    replacement = client.post(
        "/api/auth/reset-member-password",
        json={"member_id": str(member.id)},
        headers=auth_headers(admin),
    )
    assert replacement.status_code == 200, replacement.text
    second_password = replacement.json()["temporary_password"]
    assert second_password != first_password

    db_session.refresh(first_record)
    records = (
        db_session.query(models.PasswordResetToken)
        .filter_by(user_id=user.id)
        .order_by(models.PasswordResetToken.created_at)
        .all()
    )
    assert len(records) == 2
    assert first_record.used_at is not None
    assert first_record.replaced_at is None
    assert client.get("/api/auth/me", headers=old_headers).status_code == 401
    assert (
        client.post(
            "/api/auth/login",
            json={"username": member.psn, "password": first_password},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login",
            json={"username": member.psn, "password": second_password},
        ).status_code
        == 200
    )


def test_expired_temporary_password_is_rejected_and_audited(client, db_session):
    admin = make_admin_user(db_session, username="first_login_expired_admin", super_admin=True)
    member = make_member(db_session, psn="PSN-FIRST-EXPIRED", email=None)
    temporary_password = _issue_login(client, db_session, admin, member).json()["temporary_password"]
    user = _member_user(db_session, member)
    record = db_session.query(models.PasswordResetToken).filter_by(user_id=user.id).one()
    record.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db_session.commit()

    response = client.post(
        "/api/auth/login",
        json={"username": member.psn, "password": temporary_password},
    )
    assert response.status_code == 401
    db_session.refresh(record)
    assert record.delivery_status == models.CredentialDeliveryStatus.EXPIRED
    assert (
        db_session.query(models.AuditEvent)
        .filter(
            models.AuditEvent.entity_id == str(user.id),
            models.AuditEvent.event_type == "auth.first_login_credential_expired",
        )
        .count()
        == 1
    )


def test_setup_and_recovery_tokens_cannot_be_interchanged(client, db_session, monkeypatch):
    admin = make_admin_user(db_session, username="first_login_purpose_admin", super_admin=True)
    member = make_member(db_session, psn="PSN-FIRST-PURPOSE", email="purpose@example.com")
    sent = []

    def fake_send(**kwargs):
        sent.append(kwargs)
        return EmailResult(True, SENT, message_id="msg_purpose")

    monkeypatch.setattr("app.credential_service.send_email", fake_send)
    _issue_login(client, db_session, admin, member)
    setup_token = _setup_token_from_email(sent)

    assert client.post("/api/auth/verify-reset-token", json={"token": setup_token}).status_code == 400
    assert (
        client.post(
            "/api/auth/reset-password",
            json={"token": setup_token, "new_password": "PurposePassword123!"},
        ).status_code
        == 400
    )

    user = _member_user(db_session, member)
    raw_recovery = "recovery-token-for-purpose-test"
    recovery = models.PasswordResetToken(
        user_id=user.id,
        token_hash=hashlib.sha256(raw_recovery.encode()).hexdigest(),
        expires_at=datetime.utcnow() + timedelta(minutes=15),
        purpose=models.PasswordTokenPurpose.RECOVERY,
    )
    db_session.add(recovery)
    db_session.commit()
    assert client.post("/api/auth/verify-setup-token", json={"token": raw_recovery}).status_code == 400


def test_forced_password_change_gate_allows_only_auth_setup_paths(client, db_session):
    admin = make_admin_user(db_session, username="forced_change_admin", super_admin=True)
    admin.must_change_password = True
    db_session.commit()
    login = client.post(
        "/api/auth/login",
        json={"username": admin.username, "password": "Passw0rd!"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    assert client.get("/api/auth/me", headers=headers).status_code == 200
    blocked = client.get("/api/admin/users", headers=headers)
    assert blocked.status_code == 403
    assert "change your password" in blocked.json()["detail"]

    changed = client.post(
        "/api/auth/change-password",
        json={"current_password": "Passw0rd!", "new_password": "ForcedChanged123!"},
        headers=headers,
    )
    assert changed.status_code == 200
    assert client.get("/api/admin/users", headers=headers).status_code == 200


def test_credential_issuance_is_rate_limited_in_postgres(client, db_session, monkeypatch):
    monkeypatch.setattr("app.credential_service.MAX_CREDENTIAL_ISSUANCES_PER_MEMBER", 1)
    admin = make_admin_user(db_session, username="first_login_rate_admin", super_admin=True)
    member = make_member(db_session, psn="PSN-FIRST-RATE", email=None)

    assert _issue_login(client, db_session, admin, member).status_code == 201
    limited = client.post(
        "/api/auth/reset-member-password",
        json={"member_id": str(member.id)},
        headers=auth_headers(admin),
    )
    assert limited.status_code == 429
    assert (
        db_session.query(models.AuthRateLimit)
        .filter(models.AuthRateLimit.bucket_key == f"credential:member:{member.id}")
        .one()
        .request_count
        == 2
    )


def test_rate_limited_login_creation_does_not_leave_an_orphan_account(
    client, db_session, monkeypatch
):
    monkeypatch.setattr("app.credential_service.MAX_CREDENTIAL_ISSUANCES_PER_MEMBER", 0)
    admin = make_admin_user(db_session, username="first_login_orphan_admin", super_admin=True)
    member = make_member(db_session, psn="PSN-FIRST-ORPHAN", email=None)

    response = _issue_login(client, db_session, admin, member)

    assert response.status_code == 429
    assert (
        db_session.query(models.User)
        .filter(models.User.member_id == member.id, models.User.role == models.UserRole.MEMBER)
        .count()
        == 0
    )


def test_login_rate_limit_returns_429_before_password_check(client, db_session, monkeypatch):
    monkeypatch.setattr("app.credential_service.MAX_LOGIN_ATTEMPTS_PER_WINDOW", 2)
    make_admin_user(db_session, username="login_rate_admin", password="Passw0rd!")

    for _ in range(2):
        assert (
            client.post(
                "/api/auth/login",
                json={"username": "login_rate_admin", "password": "wrong"},
            ).status_code
            == 401
        )
    limited = client.post(
        "/api/auth/login",
        json={"username": "login_rate_admin", "password": "Passw0rd!"},
    )
    assert limited.status_code == 429


def test_blocked_ip_does_not_create_new_username_buckets(client, db_session, monkeypatch):
    monkeypatch.setattr("app.credential_service.MAX_LOGIN_ATTEMPTS_PER_WINDOW", 1)

    for index in range(3):
        assert client.post(
            "/api/auth/login",
            json={"username": f"unknown_{index}", "password": "wrong"},
        ).status_code == 401

    before = db_session.query(models.AuthRateLimit).count()
    response = client.post(
        "/api/auth/login",
        json={"username": "unknown_after_ip_block", "password": "wrong"},
    )
    assert response.status_code == 429
    assert db_session.query(models.AuthRateLimit).count() == before
