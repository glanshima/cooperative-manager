from datetime import datetime, timedelta

from . import models
ADMIN_IDLE_MINUTES = 15
MEMBER_IDLE_MINUTES = 30
SESSION_WARNING_SECONDS = 120
CONTINUE_SESSION_RATE_LIMIT = 20
CONTINUE_SESSION_RATE_WINDOW_SECONDS = 300


def idle_timeout(role: models.UserRole) -> timedelta:
    minutes = ADMIN_IDLE_MINUTES if role == models.UserRole.ADMIN else MEMBER_IDLE_MINUTES
    return timedelta(minutes=minutes)


def idle_expires_at(session: models.AuthSession, role: models.UserRole) -> datetime:
    last_activity = session.last_activity_at or session.issued_at
    return min(session.expires_at, last_activity + idle_timeout(role))


def expiry_reason(
    session: models.AuthSession,
    role: models.UserRole,
    now: datetime,
) -> str | None:
    if session.expires_at <= now:
        return "absolute_expired"
    if idle_expires_at(session, role) <= now:
        return "idle_expired"
    return None


def revoke_if_expired(
    session: models.AuthSession,
    role: models.UserRole,
    now: datetime,
) -> str | None:
    reason = expiry_reason(session, role, now)
    if reason and session.revoked_at is None:
        session.revoked_at = now
        session.revoked_reason = reason
    return reason


def session_status(
    session: models.AuthSession,
    role: models.UserRole,
    now: datetime,
) -> dict:
    idle_deadline = idle_expires_at(session, role)
    return {
        "expires_at": session.expires_at,
        "idle_expires_at": idle_deadline,
        "warning_at": idle_deadline - timedelta(seconds=SESSION_WARNING_SECONDS),
        "last_activity_at": session.last_activity_at or session.issued_at,
        "server_time": now,
        "idle_timeout_seconds": int(idle_timeout(role).total_seconds()),
        "can_continue": expiry_reason(session, role, now) is None,
    }


def legacy_session_status(expires_at: datetime, now: datetime) -> dict:
    return {
        "expires_at": expires_at,
        "idle_expires_at": expires_at,
        "warning_at": expires_at - timedelta(seconds=SESSION_WARNING_SECONDS),
        "last_activity_at": None,
        "server_time": now,
        "idle_timeout_seconds": 0,
        "can_continue": False,
    }
