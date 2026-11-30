from datetime import datetime, timedelta

import jwt
import pytest

from app import models
from app.auth import ALGORITHM, SECRET_KEY, create_access_token, decode_access_token
from app.deps import _revoke_expired_session
from tests.conftest import auth_headers, make_admin_user, make_member, make_member_user


def _login(client, username, password="Passw0rd!"):
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return response.json()


def _session_for(db_session, token):
    jti = decode_access_token(token)["jti"]
    return db_session.query(models.AuthSession).filter(models.AuthSession.jti == jti).one()


def test_login_creates_an_eight_hour_session_with_role_deadline(client, db_session):
    admin = make_admin_user(db_session, username="admin_session")
    body = _login(client, admin.username)
    session = _session_for(db_session, body["access_token"])
    payload = decode_access_token(body["access_token"])

    assert session.expires_at == datetime.utcfromtimestamp(payload["exp"])
    assert timedelta(hours=7, minutes=59) < session.expires_at - datetime.utcnow() <= timedelta(hours=8)
    assert session.last_activity_at == session.issued_at
    assert body["session"]["idle_timeout_seconds"] == 15 * 60
    assert body["session"]["can_continue"] is True
    assert body["session"]["expires_at"] == session.expires_at.isoformat().replace("+00:00", "Z")


def test_member_login_uses_thirty_minute_idle_deadline(client, db_session):
    member = make_member(db_session, psn="PSN-SESSION-MEMBER")
    make_member_user(db_session, member)
    body = _login(client, member.psn)

    assert body["session"]["idle_timeout_seconds"] == 30 * 60


@pytest.mark.parametrize("role", ["admin", "member"])
def test_new_token_without_matching_session_is_rejected(client, db_session, role):
    if role == "admin":
        user = make_admin_user(db_session, username="admin_missing_session")
    else:
        member = make_member(db_session, psn="PSN-MISSING-SESSION")
        user = make_member_user(db_session, member)
    token, _, _ = create_access_token(user_id=str(user.id), role=user.role.value)

    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


def test_session_bound_to_another_user_is_rejected(client, db_session):
    admin = make_admin_user(db_session, username="admin_wrong_binding")
    other = make_admin_user(db_session, username="admin_other_binding")
    token, jti, expires_at = create_access_token(user_id=str(admin.id), role=admin.role.value)
    db_session.add(
        models.AuthSession(
            jti=jti,
            user_id=other.id,
            issued_at=datetime.utcnow(),
            last_activity_at=datetime.utcnow(),
            expires_at=expires_at,
        )
    )
    db_session.flush()

    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("role", "idle_minutes"),
    [("admin", 16), ("member", 31)],
)
def test_idle_expiry_rejects_and_revokes_session(client, db_session, role, idle_minutes):
    if role == "admin":
        user = make_admin_user(db_session, username=f"admin_idle_{idle_minutes}")
    else:
        member = make_member(db_session, psn=f"PSN-IDLE-{idle_minutes}")
        user = make_member_user(db_session, member)
    body = _login(client, user.username)
    session = _session_for(db_session, body["access_token"])
    session.last_activity_at = datetime.utcnow() - timedelta(minutes=idle_minutes)
    db_session.commit()

    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})

    assert response.status_code == 401
    db_session.refresh(session)
    assert session.revoked_reason == "idle_expired"
    assert session.revoked_at is not None


def test_ordinary_api_traffic_does_not_renew_activity(client, db_session):
    admin = make_admin_user(db_session, username="admin_no_renew")
    body = _login(client, admin.username)
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    session = _session_for(db_session, body["access_token"])
    last_activity = datetime.utcnow() - timedelta(minutes=14)
    session.last_activity_at = last_activity
    db_session.commit()

    assert client.get("/api/auth/me", headers=headers).status_code == 200
    assert client.get("/api/notifications", headers=headers).status_code == 200
    db_session.refresh(session)
    assert session.last_activity_at == last_activity


def test_absolute_expiry_rejects_and_revokes_without_extending_deadline(client, db_session):
    admin = make_admin_user(db_session, username="admin_absolute")
    body = _login(client, admin.username)
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    session = _session_for(db_session, body["access_token"])
    session.expires_at = datetime.utcnow() - timedelta(seconds=1)
    expired_at = session.expires_at
    db_session.commit()

    response = client.get("/api/auth/me", headers=headers)

    assert response.status_code == 401
    db_session.refresh(session)
    assert session.revoked_reason == "absolute_expired"
    assert session.expires_at == expired_at


def test_naturally_expired_jwt_revokes_its_matching_session(client, db_session):
    admin = make_admin_user(db_session, username="admin_jwt_absolute")
    body = _login(client, admin.username)
    session = _session_for(db_session, body["access_token"])
    expired_at = datetime.utcnow() - timedelta(seconds=1)
    session.expires_at = expired_at
    db_session.commit()
    token = jwt.encode(
        {
            "sub": str(admin.id),
            "role": "admin",
            "exp": expired_at,
            "jti": session.jti,
        },
        SECRET_KEY,
        algorithm=ALGORITHM,
    )

    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
    db_session.refresh(session)
    assert session.revoked_reason == "absolute_expired"
    assert session.revoked_at is not None


def test_stale_expiry_read_does_not_revoke_a_concurrently_continued_session(client, db_session):
    admin = make_admin_user(db_session, username="admin_continue_race")
    body = _login(client, admin.username)
    session = _session_for(db_session, body["access_token"])
    stale = db_session.query(models.AuthSession).filter(models.AuthSession.jti == session.jti).one()
    stale_activity = stale.last_activity_at
    db_session.expunge(stale)
    db_session.query(models.AuthSession).filter(models.AuthSession.jti == session.jti).update(
        {"last_activity_at": datetime.utcnow()},
        synchronize_session=False,
    )
    db_session.commit()

    revoked = _revoke_expired_session(
        db_session,
        stale,
        admin.role,
        stale_activity + timedelta(minutes=16),
        token_absolute_expired=False,
    )

    assert revoked is False
    current = (
        db_session.query(models.AuthSession)
        .populate_existing()
        .filter(models.AuthSession.jti == session.jti)
        .one()
    )
    assert current.revoked_at is None
    assert current.revoked_reason is None


def test_continue_session_updates_only_activity(client, db_session):
    admin = make_admin_user(db_session, username="admin_continue")
    body = _login(client, admin.username)
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    session = _session_for(db_session, body["access_token"])
    original_expiry = session.expires_at
    previous_activity = datetime.utcnow() - timedelta(minutes=14)
    session.last_activity_at = previous_activity
    db_session.commit()

    response = client.post("/api/auth/continue-session", headers=headers)

    assert response.status_code == 200
    db_session.refresh(session)
    assert session.last_activity_at > previous_activity
    assert session.expires_at == original_expiry
    assert response.json()["expires_at"] == original_expiry.isoformat().replace("+00:00", "Z")
    assert response.json()["can_continue"] is True


def test_continue_session_rejects_idle_expired_session(client, db_session):
    admin = make_admin_user(db_session, username="admin_continue_expired")
    body = _login(client, admin.username)
    session = _session_for(db_session, body["access_token"])
    original_expiry = session.expires_at
    session.last_activity_at = datetime.utcnow() - timedelta(minutes=16)
    db_session.commit()

    response = client.post(
        "/api/auth/continue-session",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )

    assert response.status_code == 401
    db_session.refresh(session)
    assert session.revoked_reason == "idle_expired"
    assert session.expires_at == original_expiry


def test_continue_session_is_rate_limited_without_renewing_activity(client, db_session):
    admin = make_admin_user(db_session, username="admin_continue_limited")
    body = _login(client, admin.username)
    session = _session_for(db_session, body["access_token"])
    last_activity = session.last_activity_at
    db_session.add(
        models.AuthRateLimit(
            bucket_key=f"session:continue:{admin.id}",
            window_started_at=datetime.utcnow(),
            expires_at=datetime.utcnow() + timedelta(minutes=5),
            request_count=20,
        )
    )
    db_session.commit()

    response = client.post(
        "/api/auth/continue-session",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )

    assert response.status_code == 429
    db_session.refresh(session)
    assert session.last_activity_at == last_activity


def test_legacy_admin_token_is_bounded_and_cannot_be_continued(client, db_session):
    admin = make_admin_user(db_session, username="admin_legacy")
    expires_at = datetime.utcnow() + timedelta(hours=1)
    token = jwt.encode(
        {"sub": str(admin.id), "role": "admin", "exp": expires_at},
        SECRET_KEY,
        algorithm=ALGORITHM,
    )
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/api/auth/me", headers=headers).status_code == 200
    status = client.get("/api/auth/session", headers=headers)
    assert status.status_code == 200
    assert status.json()["can_continue"] is False
    assert client.post("/api/auth/continue-session", headers=headers).status_code == 401


def test_legacy_member_token_remains_rejected(client, db_session):
    member = make_member(db_session, psn="PSN-LEGACY-MEMBER")
    user = make_member_user(db_session, member)
    token = jwt.encode(
        {"sub": str(user.id), "role": "member", "exp": datetime.utcnow() + timedelta(hours=1)},
        SECRET_KEY,
        algorithm=ALGORITHM,
    )

    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
