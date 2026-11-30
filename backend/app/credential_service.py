import hashlib
import logging
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import quote

from fastapi import HTTPException, Request
from sqlalchemy import case
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from . import audit_service, models, notification_service
from .auth import hash_password
from .cooperative_branding import current_brand
from .email_utils import account_setup_email_html, send_email

logger = logging.getLogger(__name__)

FIRST_LOGIN_TOKEN_EXPIRE_MINUTES = int(os.getenv("FIRST_LOGIN_TOKEN_EXPIRE_MINUTES", "30"))
TEMPORARY_PASSWORD_EXPIRE_HOURS = int(os.getenv("TEMPORARY_PASSWORD_EXPIRE_HOURS", "24"))
MAX_CREDENTIAL_ISSUANCES_PER_HOUR = int(os.getenv("MAX_CREDENTIAL_ISSUANCES_PER_HOUR", "20"))
MAX_CREDENTIAL_ISSUANCES_PER_MEMBER = int(os.getenv("MAX_CREDENTIAL_ISSUANCES_PER_MEMBER", "3"))
MAX_LOGIN_ATTEMPTS_PER_WINDOW = int(os.getenv("MAX_LOGIN_ATTEMPTS_PER_WINDOW", "20"))
LOGIN_RATE_WINDOW_SECONDS = int(os.getenv("LOGIN_RATE_WINDOW_SECONDS", "900"))
MAX_SETUP_TOKEN_ATTEMPTS = 5


@dataclass
class IssuedCredential:
    record: models.PasswordResetToken
    temporary_password: str | None = None


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def client_ip(request: Request | None) -> str | None:
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def enforce_rate_limit(db: Session, bucket_key: str, limit: int, window_seconds: int) -> None:
    now = datetime.utcnow()
    expires_at = now + timedelta(seconds=window_seconds)
    statement = (
        insert(models.AuthRateLimit)
        .values(
            bucket_key=bucket_key,
            window_started_at=now,
            expires_at=expires_at,
            request_count=1,
        )
        .on_conflict_do_update(
            index_elements=[models.AuthRateLimit.bucket_key],
            set_={
                "window_started_at": case(
                    (models.AuthRateLimit.expires_at <= now, now),
                    else_=models.AuthRateLimit.window_started_at,
                ),
                "expires_at": case(
                    (models.AuthRateLimit.expires_at <= now, expires_at),
                    else_=models.AuthRateLimit.expires_at,
                ),
                "request_count": case(
                    (models.AuthRateLimit.expires_at <= now, 1),
                    else_=models.AuthRateLimit.request_count + 1,
                ),
            },
        )
        .returning(models.AuthRateLimit.request_count)
    )
    count = db.execute(statement).scalar_one()
    db.commit()
    if count > limit:
        raise HTTPException(status_code=429, detail="Too many requests. Please try again later.")


def enforce_login_rate_limit(db: Session, username: str, request: Request) -> None:
    ip = client_ip(request) or "unknown"
    enforce_rate_limit(
        db,
        f"login:ip:{ip}",
        MAX_LOGIN_ATTEMPTS_PER_WINDOW * 3,
        LOGIN_RATE_WINDOW_SECONDS,
    )
    identity = username.strip().lower()[:254] or "unknown"
    enforce_rate_limit(
        db,
        f"login:user:{identity}",
        MAX_LOGIN_ATTEMPTS_PER_WINDOW,
        LOGIN_RATE_WINDOW_SECONDS,
    )


def enforce_credential_issuance_rate_limits(
    db: Session,
    *,
    member_id,
    issued_by_id,
) -> None:
    enforce_rate_limit(
        db,
        f"credential:issuer:{issued_by_id}",
        MAX_CREDENTIAL_ISSUANCES_PER_HOUR,
        3600,
    )
    enforce_rate_limit(
        db,
        f"credential:member:{member_id}",
        MAX_CREDENTIAL_ISSUANCES_PER_MEMBER,
        3600,
    )


def revoke_sessions(db: Session, user: models.User, reason: str) -> None:
    now = datetime.utcnow()
    sessions = (
        db.query(models.AuthSession)
        .filter(models.AuthSession.user_id == user.id, models.AuthSession.revoked_at.is_(None))
        .all()
    )
    for session in sessions:
        session.revoked_at = now
        session.revoked_reason = reason


def invalidate_outstanding_tokens(
    db: Session,
    user: models.User,
    replaced_by_token_id,
) -> None:
    now = datetime.utcnow()
    query = db.query(models.PasswordResetToken).filter(
        models.PasswordResetToken.user_id == user.id,
        models.PasswordResetToken.used_at.is_(None),
        models.PasswordResetToken.replaced_at.is_(None),
    )
    if replaced_by_token_id is not None:
        query = query.filter(models.PasswordResetToken.id != replaced_by_token_id)
    tokens = query.all()
    for token in tokens:
        token.replaced_at = now
        token.replaced_by_token_id = replaced_by_token_id


def _generated_temporary_password() -> str:
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"
    return "M1!" + "".join(secrets.choice(alphabet) for _ in range(16))


def issue_member_credential(
    db: Session,
    *,
    user: models.User,
    member: models.Member,
    issued_by: models.User,
    request: Request,
    apply_rate_limits: bool = True,
) -> IssuedCredential:
    if apply_rate_limits:
        enforce_credential_issuance_rate_limits(
            db,
            member_id=member.id,
            issued_by_id=issued_by.id,
        )

    email = member.email.strip() if member.email and member.email.strip() else None
    now = datetime.utcnow()
    method = (
        models.CredentialDeliveryMethod.EMAIL
        if email
        else models.CredentialDeliveryMethod.TEMPORARY_PASSWORD
    )
    raw_credential = secrets.token_urlsafe(32) if email else _generated_temporary_password()
    expires_at = now + timedelta(
        minutes=FIRST_LOGIN_TOKEN_EXPIRE_MINUTES
        if email
        else 0,
        hours=0 if email else TEMPORARY_PASSWORD_EXPIRE_HOURS,
    )

    user.password_hash = hash_password(
        raw_credential if method == models.CredentialDeliveryMethod.TEMPORARY_PASSWORD else secrets.token_urlsafe(32)
    )
    user.must_change_password = True
    user.account_status = models.AccountStatus.PENDING
    user.is_active = False
    user.status_reason = "first-login credential setup pending"
    user.status_changed_at = now
    user.status_changed_by_user_id = issued_by.id
    user.failed_login_count = 0
    user.locked_until = None

    record = models.PasswordResetToken(
        user_id=user.id,
        token_hash=hash_token(raw_credential),
        expires_at=expires_at,
        purpose=models.PasswordTokenPurpose.FIRST_LOGIN,
        issued_by_user_id=issued_by.id,
        delivery_method=method,
        delivery_status=models.CredentialDeliveryStatus.PENDING,
        delivery_attempts=0,
        ip_address=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    db.add(record)
    db.flush()
    invalidate_outstanding_tokens(db, user, record.id)
    revoke_sessions(db, user, "credential_replaced")

    if email:
        brand = current_brand(db)
        setup_url = f"{os.getenv('APP_URL', 'http://localhost:3000').rstrip('/')}/change-password?token={quote(raw_credential, safe='')}"
        result = send_email(
            to=email,
            subject=f"Set up your {brand.name} login",
            html=account_setup_email_html(
                recipient_name=member.name,
                setup_url=setup_url,
                expires_minutes=FIRST_LOGIN_TOKEN_EXPIRE_MINUTES,
                brand=brand,
            ),
            sender_name=brand.name,
            idempotency_key=f"first-login:{record.id}",
        )
        record.delivery_attempts += 1
        record.delivery_status = (
            models.CredentialDeliveryStatus.SENT
            if result.ok
            else models.CredentialDeliveryStatus.FAILED
        )
        record.delivery_completed_at = datetime.utcnow()
        record.delivery_message_id = result.message_id
        record.delivery_detail = result.detail
        db.commit()
        if not result.ok:
            logger.warning("First-login email not delivered (status=%s)", result.status)
    else:
        record.delivery_status = models.CredentialDeliveryStatus.DISPLAYED
        record.delivery_completed_at = datetime.utcnow()
        db.commit()

    notification_service.notify(
        db,
        user_id=user.id,
        category=models.NotificationCategory.ACCOUNT,
        title="Your login is ready",
        body=(
            "Use the setup link sent to your email address to choose your password."
            if email
            else "An officer has provided your one-time temporary password. Use it to choose your own password."
        ),
        link_path="/change-password",
    )

    audit_service.log_event(
        db,
        actor=issued_by,
        event_type="auth.member_credential_issued",
        action="issue_credential",
        entity_type="user",
        entity_id=str(user.id),
        new_values={
            "member_id": str(member.id),
            "delivery_method": method.value,
            "delivery_status": record.delivery_status.value,
            "expires_at": record.expires_at.isoformat(),
        },
        request=request,
    )
    if record.delivery_status == models.CredentialDeliveryStatus.FAILED:
        audit_service.log_event(
            db,
            actor=issued_by,
            event_type="auth.credential_delivery_failed",
            action="issue_credential",
            entity_type="user",
            entity_id=str(user.id),
            reason=record.delivery_detail,
            request=request,
        )

    return IssuedCredential(
        record=record,
        temporary_password=(
            raw_credential
            if method == models.CredentialDeliveryMethod.TEMPORARY_PASSWORD
            else None
        ),
    )


def _reject_setup_token(
    db: Session,
    record: models.PasswordResetToken | None,
    *,
    reason: str,
    detail: str,
    request: Request | None,
) -> None:
    if record is not None:
        record.attempt_count += 1
        if reason == "expired":
            record.delivery_status = models.CredentialDeliveryStatus.EXPIRED
        db.commit()
        actor = record.user
        entity_id = str(record.user_id)
    else:
        actor = None
        entity_id = None
    audit_service.log_event(
        db,
        actor=actor,
        event_type="auth.first_login_setup_failed",
        action="setup_password",
        entity_type="user" if entity_id else None,
        entity_id=entity_id,
        reason=reason,
        request=request,
    )
    raise HTTPException(status_code=400, detail=detail)


def get_setup_token(
    db: Session,
    raw_token: str,
    *,
    request: Request | None = None,
    lock: bool = False,
) -> models.PasswordResetToken:
    query = db.query(models.PasswordResetToken).filter(
        models.PasswordResetToken.token_hash == hash_token(raw_token)
    )
    if lock:
        query = query.with_for_update()
    record = query.first()
    if record is None or record.purpose != models.PasswordTokenPurpose.FIRST_LOGIN:
        _reject_setup_token(
            db,
            None,
            reason="unknown token",
            detail="This account setup link is invalid.",
            request=request,
        )
    if record.replaced_at is not None:
        _reject_setup_token(
            db,
            record,
            reason="replaced token",
            detail="This account setup link has been replaced. Ask an officer for a new one.",
            request=request,
        )
    if record.used_at is not None:
        _reject_setup_token(
            db,
            record,
            reason="used token",
            detail="This account setup link has already been used.",
            request=request,
        )
    if record.expires_at <= datetime.utcnow():
        _reject_setup_token(
            db,
            record,
            reason="expired token",
            detail="This account setup link has expired. Ask an officer for a new one.",
            request=request,
        )
    if record.attempt_count >= MAX_SETUP_TOKEN_ATTEMPTS:
        _reject_setup_token(
            db,
            record,
            reason="attempt limit exceeded",
            detail="Too many attempts on this setup link. Ask an officer for a new one.",
            request=request,
        )
    return record


def consume_temporary_credential(
    db: Session,
    user: models.User,
    password: str,
    *,
    request: Request,
) -> bool:
    record = (
        db.query(models.PasswordResetToken)
        .filter(
            models.PasswordResetToken.user_id == user.id,
            models.PasswordResetToken.token_hash == hash_token(password),
            models.PasswordResetToken.purpose == models.PasswordTokenPurpose.FIRST_LOGIN,
            models.PasswordResetToken.delivery_method
            == models.CredentialDeliveryMethod.TEMPORARY_PASSWORD,
        )
        .with_for_update()
        .first()
    )
    if record is None:
        return False
    if record.expires_at <= datetime.utcnow():
        record.delivery_status = models.CredentialDeliveryStatus.EXPIRED
        db.commit()
        audit_service.log_event(
            db,
            actor=user,
            event_type="auth.first_login_credential_expired",
            action="login",
            entity_type="user",
            entity_id=str(user.id),
            reason="temporary password expired",
            request=request,
        )
        return False
    if (
        record.used_at is not None
        or record.replaced_at is not None
        or record.attempt_count >= MAX_SETUP_TOKEN_ATTEMPTS
    ):
        return False
    record.used_at = datetime.utcnow()
    return True
