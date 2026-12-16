import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .. import models, schemas, audit_service, notification_service
from ..credential_service import (
    client_ip,
    consume_temporary_credential,
    enforce_login_rate_limit,
    enforce_credential_issuance_rate_limits,
    enforce_rate_limit,
    get_setup_token,
    invalidate_outstanding_tokens,
    issue_member_credential,
    revoke_sessions,
)
from ..account_lifecycle import (
    is_locked_out,
    record_failed_login,
    record_successful_login,
    validate_password_strength,
)
from ..auth import hash_password, verify_password, create_access_token
from ..database import get_db
from ..deps import (
    get_auth_session,
    get_current_user,
    get_optional_current_user,
    require_admin,
    require_permission,
    user_permission_codes,
)
from ..self_conflict import require_no_member_conflict
from ..session_service import (
    CONTINUE_SESSION_RATE_LIMIT,
    CONTINUE_SESSION_RATE_WINDOW_SECONDS,
    legacy_session_status,
    revoke_if_expired,
    session_status,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=schemas.LoginResponse)
def login(payload: schemas.LoginRequest, request: Request, db: Session = Depends(get_db)):
    enforce_login_rate_limit(db, payload.username, request)
    user = (
        db.query(models.User)
        .filter(models.User.username == payload.username)
        .populate_existing()
        .with_for_update()
        .first()
    )

    invalid = HTTPException(status_code=401, detail="Invalid username or password")

    if not user:
        audit_service.log_event(
            db,
            actor=None,
            actor_username_override=payload.username,
            event_type="auth.login_failed",
            action="login",
            reason="unknown username",
            request=request,
        )
        raise invalid

    if is_locked_out(user):
        audit_service.log_event(
            db,
            actor=user,
            event_type="auth.login_blocked_lockout",
            action="login",
            reason="account temporarily locked after repeated failed attempts",
            request=request,
        )
        raise invalid

    if user.account_status == models.AccountStatus.PENDING:
        valid_temporary_credential = consume_temporary_credential(
            db,
            user,
            payload.password,
            request=request,
        )
        if not valid_temporary_credential or not verify_password(
            payload.password, user.password_hash
        ):
            record_failed_login(db, user)
            audit_service.log_event(
                db,
                actor=user,
                event_type="auth.login_failed",
                action="login",
                reason="invalid or expired first-login credential",
                request=request,
            )
            raise invalid
    elif not user.is_active or user.account_status != models.AccountStatus.ACTIVE:
        audit_service.log_event(
            db,
            actor=user,
            event_type="auth.login_blocked_inactive",
            action="login",
            reason=f"account_status={user.account_status.value}",
            request=request,
        )
        raise invalid
    elif not verify_password(payload.password, user.password_hash):
        record_failed_login(db, user)
        audit_service.log_event(
            db,
            actor=user,
            event_type="auth.login_failed",
            action="login",
            reason="incorrect password",
            request=request,
        )
        raise invalid

    record_successful_login(db, user)

    token, jti, expires_at = create_access_token(user_id=str(user.id), role=user.role.value)
    now = datetime.utcnow()
    ip = request.client.host if request.client else None
    session = models.AuthSession(
        jti=jti,
        user_id=user.id,
        issued_at=now,
        last_activity_at=now,
        expires_at=expires_at,
        ip_address=ip,
        user_agent=request.headers.get("user-agent"),
    )
    db.add(session)
    db.commit()

    audit_service.log_event(
        db, actor=user, event_type="auth.login_succeeded", action="login", request=request
    )

    return schemas.LoginResponse(
        access_token=token,
        role=user.role,
        must_change_password=user.must_change_password,
        session=session_status(session, user.role, datetime.utcnow()),
    )


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revokes the session behind the current access token so it can no
    longer be used, even though the underlying JWT hasn't expired yet."""
    auth_header = request.headers.get("authorization", "")
    token = auth_header.split(" ", 1)[1] if auth_header.lower().startswith("bearer ") else None
    from ..auth import decode_access_token

    payload = decode_access_token(token) if token else None
    jti = payload.get("jti") if payload else None

    if jti:
        session = db.query(models.AuthSession).filter(models.AuthSession.jti == jti).first()
        if session and session.revoked_at is None:
            session.revoked_at = datetime.utcnow()
            session.revoked_reason = "logout"
            db.commit()

    audit_service.log_event(
        db, actor=current_user, event_type="auth.logout", action="logout", request=request
    )
    return None


@router.get("/session", response_model=schemas.SessionStatusOut)
def get_session_status(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    auth_session: models.AuthSession | None = Depends(get_auth_session),
):
    now = datetime.utcnow()
    if auth_session is not None:
        return session_status(auth_session, current_user.role, now)
    expires_at = datetime.utcfromtimestamp(request.state.token_payload["exp"])
    return legacy_session_status(expires_at, now)


@router.post("/continue-session", response_model=schemas.SessionStatusOut)
def continue_session(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    auth_session: models.AuthSession | None = Depends(get_auth_session),
    db: Session = Depends(get_db),
):
    if auth_session is None:
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    enforce_rate_limit(
        db,
        f"session:continue:{current_user.id}",
        CONTINUE_SESSION_RATE_LIMIT,
        CONTINUE_SESSION_RATE_WINDOW_SECONDS,
    )
    user = (
        db.query(models.User)
        .filter(models.User.id == current_user.id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.account_status != models.AccountStatus.PENDING and (
        not user.is_active or user.account_status != models.AccountStatus.ACTIVE
    ):
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    session = (
        db.query(models.AuthSession)
        .filter(models.AuthSession.jti == auth_session.jti)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if session is None or session.user_id != user.id:
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    now = datetime.utcnow()
    reason = revoke_if_expired(session, user.role, now)
    if session.revoked_at is not None or reason:
        if reason:
            db.commit()
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    session.last_activity_at = now
    db.commit()
    db.refresh(session)
    audit_service.log_event(
        db,
        actor=user,
        event_type="auth.session_continued",
        action="update",
        entity_type="auth_session",
        entity_id=str(session.id),
        request=request,
    )
    return session_status(session, user.role, datetime.utcnow())


@router.post("/change-password", response_model=schemas.UserOut)
def change_password(
    payload: schemas.ChangePasswordRequest,
    request: Request,
    current_user: models.User | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
):
    error = validate_password_strength(payload.new_password)
    if error:
        raise HTTPException(status_code=400, detail=error)

    setup_record = None
    if payload.setup_token:
        setup_record = get_setup_token(db, payload.setup_token, request=request, lock=True)
        user = (
            db.query(models.User)
            .filter(models.User.id == setup_record.user_id)
            .with_for_update()
            .first()
        )
        if not user:
            raise HTTPException(status_code=404, detail="User account not found")
    else:
        if current_user is None:
            raise HTTPException(
                status_code=401,
                detail="Authentication is required to change your password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user = (
            db.query(models.User)
            .filter(models.User.id == current_user.id)
            .populate_existing()
            .with_for_update()
            .first()
        )
        if not user or not payload.current_password or not verify_password(
            payload.current_password, user.password_hash
        ):
            raise HTTPException(status_code=401, detail="Current password is incorrect")

    if user.account_status in (
        models.AccountStatus.SUSPENDED,
        models.AccountStatus.DEACTIVATED,
    ):
        raise HTTPException(
            status_code=403,
            detail="This account is currently suspended or deactivated. Contact an administrator.",
        )

    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    user.failed_login_count = 0
    user.locked_until = None
    if user.account_status == models.AccountStatus.PENDING:
        user.account_status = models.AccountStatus.ACTIVE
        user.is_active = True
        user.status_reason = None
        user.status_changed_at = datetime.utcnow()
        user.status_changed_by_user_id = user.id

    if setup_record is not None:
        setup_record.used_at = datetime.utcnow()
        invalidate_outstanding_tokens(db, user, setup_record.id)
        revoke_sessions(db, user, "first_login_setup")
    else:
        invalidate_outstanding_tokens(db, user, None)
        auth_header = request.headers.get("authorization", "")
        token = auth_header.split(" ", 1)[1] if auth_header.lower().startswith("bearer ") else None
        from ..auth import decode_access_token

        payload_jwt = decode_access_token(token) if token else None
        current_jti = payload_jwt.get("jti") if payload_jwt else None
        for session in db.query(models.AuthSession).filter(
            models.AuthSession.user_id == user.id,
            models.AuthSession.revoked_at.is_(None),
            models.AuthSession.jti != current_jti,
        ):
            session.revoked_at = datetime.utcnow()
            session.revoked_reason = "password_changed"

    notification_service.notify(
        db,
        user_id=user.id,
        category=models.NotificationCategory.ACCOUNT,
        title="Password changed",
        body=(
            "Your login is active and your password was changed."
            if setup_record is not None
            else "Your password was changed and your other sessions were signed out."
        ),
    )

    db.commit()
    db.refresh(user)

    audit_service.log_event(
        db,
        actor=user,
        event_type=(
            "auth.first_login_setup_completed"
            if setup_record is not None
            else "auth.password_changed"
        ),
        action="update",
        entity_type="user",
        entity_id=str(user.id),
        request=request,
    )
    return user


@router.get("/me", response_model=schemas.UserOut)
def get_me(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    out = schemas.UserOut.model_validate(current_user)
    update: dict = {"permissions": user_permission_codes(db, current_user)}
    if current_user.member_id:
        member = (
            db.query(
                models.Member.name,
                models.Member.psn,
                models.Member.last_name,
                models.Member.photo_url.isnot(None),
            )
            .filter(models.Member.id == current_user.member_id)
            .first()
        )
        if member:
            update.update(
                member_name=member[0],
                member_psn=member[1],
                member_last_name=member[2],
                member_has_photo=member[3],
            )
    elif current_user.role == models.UserRole.ADMIN:
        profile = db.query(models.AdminProfile).filter(models.AdminProfile.user_id == current_user.id).first()
        contact = db.query(models.AdminContact).filter(models.AdminContact.user_id == current_user.id).first()
        if profile:
            update.update(
                admin_profile_name=f"{profile.last_name}, {profile.first_name} {profile.other_names or ''}".strip(),
                admin_profile_last_name=profile.last_name, admin_profile_email=profile.email,
                admin_profile_phone=profile.phone, admin_profile_address=profile.address,
                admin_profile_has_photo=bool(profile.photo_url),
            )
        if contact:
            update.update(
                admin_contact_type=contact.contact_type, admin_contact_name=contact.name,
                admin_contact_email=contact.email, admin_contact_phone=contact.phone,
                admin_contact_is_member=contact.is_cooperative_member,
                admin_contact_member_id=contact.related_member_id,
                admin_contact_consent_status=contact.consent_status,
                admin_contact_consent_delivery_status=contact.consent_delivery_status,
            )
    return out.model_copy(update=update)


@router.post("/verify-setup-token")
def verify_setup_token(payload: schemas.VerifySetupTokenRequest, db: Session = Depends(get_db)):
    record = get_setup_token(db, payload.token)
    return {"valid": True, "expires_at": record.expires_at}


def _credential_delivery_response(user, member, issued):
    if issued.temporary_password is not None:
        message = (
            "Temporary password generated. Copy it now; it will not be shown again "
            "and expires in 24 hours."
        )
    elif issued.record.delivery_status == models.CredentialDeliveryStatus.FAILED:
        message = (
            "The login remains pending because the setup email could not be delivered. "
            "Issue a replacement credential after correcting the email address."
        )
    else:
        message = "A single-use account setup link was sent to the member's email address."
    return schemas.MemberCredentialDeliveryOut(
        user_id=user.id,
        member_id=member.id,
        username=user.username,
        account_status=user.account_status,
        delivery_method=issued.record.delivery_method,
        delivery_status=issued.record.delivery_status,
        expires_at=issued.record.expires_at,
        temporary_password=issued.temporary_password,
        message=message,
    )


@router.post("/create-member-login", response_model=schemas.MemberCredentialDeliveryOut, status_code=201)
def create_member_login(
    payload: schemas.CreateMemberLoginRequest,
    request: Request,
    current_user: models.User = Depends(require_permission("member.update")),
    db: Session = Depends(get_db),
):
    member = db.query(models.Member).filter(models.Member.id == payload.member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="create a self-service login for this member",
        entity_type="member",
        entity_id=str(member.id),
        request=request,
    )

    enforce_credential_issuance_rate_limits(
        db,
        member_id=member.id,
        issued_by_id=current_user.id,
    )

    existing = (
        db.query(models.User)
        .filter(models.User.member_id == member.id, models.User.role == models.UserRole.MEMBER)
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="This member already has a login")

    user = models.User(
        username=member.psn,
        password_hash=hash_password(uuid.uuid4().hex + "A1!"),
        role=models.UserRole.MEMBER,
        member_id=member.id,
        must_change_password=True,
        account_status=models.AccountStatus.PENDING,
        is_active=False,
        status_reason="first-login credential setup pending",
        status_changed_at=datetime.utcnow(),
        status_changed_by_user_id=current_user.id,
    )
    db.add(user)
    db.flush()
    issued = issue_member_credential(
        db,
        user=user,
        member=member,
        issued_by=current_user,
        request=request,
        apply_rate_limits=False,
    )

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="auth.member_login_created",
        action="create",
        entity_type="user",
        entity_id=str(user.id),
        new_values={"username": user.username, "member_id": str(member.id)},
        request=request,
    )
    return _credential_delivery_response(user, member, issued)


@router.post("/reset-member-password", response_model=schemas.MemberCredentialDeliveryOut)
def reset_member_password(
    payload: schemas.ResetMemberPasswordRequest,
    request: Request,
    current_user: models.User = Depends(require_permission("member.update")),
    db: Session = Depends(get_db),
):
    member = db.query(models.Member).filter(models.Member.id == payload.member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    enforce_credential_issuance_rate_limits(
        db,
        member_id=member.id,
        issued_by_id=current_user.id,
    )

    user = (
        db.query(models.User)
        .filter(
            models.User.member_id == payload.member_id,
            models.User.role == models.UserRole.MEMBER,
        )
        .populate_existing()
        .with_for_update()
        .first()
    )
    if not user:
        raise HTTPException(status_code=404, detail="This member doesn't have a login yet")

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="reset this member's password",
        entity_type="user",
        entity_id=str(user.id),
        request=request,
    )

    if user.account_status in (
        models.AccountStatus.SUSPENDED,
        models.AccountStatus.DEACTIVATED,
    ):
        raise HTTPException(
            status_code=409,
            detail="Suspended or deactivated logins must be reactivated before their password can be reset.",
        )

    issued = issue_member_credential(
        db,
        user=user,
        member=member,
        issued_by=current_user,
        request=request,
        apply_rate_limits=False,
    )

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="auth.member_password_reset",
        action="update",
        entity_type="user",
        entity_id=str(user.id),
        request=request,
    )
    return _credential_delivery_response(user, member, issued)


# ---------------------------------------------------------------------------
# Self-Service Password Recovery (Forgot Password / Reset Password)
# ---------------------------------------------------------------------------

import hashlib
import logging
import os
import secrets
from datetime import timedelta
from ..cooperative_branding import current_brand
from ..email_utils import password_reset_email_html, send_email

logger = logging.getLogger(__name__)

PASSWORD_RESET_TOKEN_EXPIRE_MINUTES = int(os.getenv("PASSWORD_RESET_TOKEN_EXPIRE_MINUTES", "15"))
APP_URL = os.getenv("APP_URL", "http://localhost:3000")
MAX_RECOVERY_REQUESTS_PER_WINDOW = int(os.getenv("MAX_RECOVERY_REQUESTS_PER_WINDOW", "3"))


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def _resolve_user_and_email_for_recovery(db: Session, identifier: str):
    """
    Resolves the target User and their recovery email/name.
    Matches username (case-insensitive), PSN, or member email.
    """
    clean_id = identifier.strip()
    if not clean_id:
        return None, None, None

    # 1. Exact or case-insensitive match on User.username
    user = (
        db.query(models.User)
        .filter(models.User.username.ilike(clean_id))
        .first()
    )

    # 2. If not found and clean_id contains '@', check Member.email
    if not user and "@" in clean_id:
        member = (
            db.query(models.Member)
            .filter(models.Member.email.ilike(clean_id))
            .first()
        )
        if member:
            user = member.get_member_login_user(db) or member.get_admin_login_user(db)
        if not user:
            profile = db.query(models.AdminProfile).filter(models.AdminProfile.email.ilike(clean_id)).first()
            if profile:
                user = db.query(models.User).filter(models.User.id == profile.user_id).first()

    # 3. If not found, check Member.psn
    if not user:
        member = (
            db.query(models.Member)
            .filter(models.Member.psn.ilike(clean_id))
            .first()
        )
        if member:
            user = member.get_member_login_user(db) or member.get_admin_login_user(db)

    if not user:
        return None, None, None

    # Resolve email and display name
    email = None
    name = user.username
    if user.member_id:
        member = db.query(models.Member).filter(models.Member.id == user.member_id).first()
        if member and member.email:
            email = member.email
            name = member.name
    elif "@" in user.username:
        email = user.username
        name = user.username
    elif user.role == models.UserRole.ADMIN:
        profile = db.query(models.AdminProfile).filter(models.AdminProfile.user_id == user.id).first()
        if profile:
            email = profile.email
            name = f"{profile.last_name}, {profile.first_name} {profile.other_names or ''}".strip()

    return user, email, name


@router.post("/forgot-password", response_model=schemas.GenericMessageResponse)
def forgot_password(
    payload: schemas.ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Initiates self-service password recovery.
    Always returns a generic success response to prevent account enumeration.
    """
    generic_msg = (
        "If an account matching the provided identifier exists, password reset "
        "instructions have been sent to the associated email address."
    )
    ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")

    user, email, name = _resolve_user_and_email_for_recovery(db, payload.identifier)

    # Account enumeration defense: if user not found, non-active, or has no email,
    # log event and return identical generic message.
    if not user or user.account_status != models.AccountStatus.ACTIVE or not email:
        audit_service.log_event(
            db,
            actor=None,
            actor_username_override=payload.identifier,
            event_type="auth.recovery_requested_unknown",
            action="request_recovery",
            reason="unknown or un-recoverable account identifier",
            request=request,
        )
        return schemas.GenericMessageResponse(message=generic_msg)

    window_seconds = PASSWORD_RESET_TOKEN_EXPIRE_MINUTES * 60
    try:
        enforce_rate_limit(
            db,
            f"recovery:user:{user.id}",
            MAX_RECOVERY_REQUESTS_PER_WINDOW,
            window_seconds,
        )
        enforce_rate_limit(
            db,
            f"recovery:ip:{ip or 'unknown'}",
            MAX_RECOVERY_REQUESTS_PER_WINDOW * 5,
            window_seconds,
        )
    except HTTPException as exc:
        if exc.status_code != 429:
            raise
        audit_service.log_event(
            db,
            actor=user,
            event_type="auth.recovery_rate_limited",
            action="request_recovery",
            entity_type="user",
            entity_id=str(user.id),
            reason="Rate limit exceeded for recovery requests",
            request=request,
        )
        return schemas.GenericMessageResponse(message=generic_msg)

    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.utcnow() + timedelta(minutes=PASSWORD_RESET_TOKEN_EXPIRE_MINUTES)
    reset_token_record = models.PasswordResetToken(
        user_id=user.id,
        token_hash=_hash_token(raw_token),
        expires_at=expires_at,
        attempt_count=0,
        purpose=models.PasswordTokenPurpose.RECOVERY,
        delivery_method=models.CredentialDeliveryMethod.EMAIL,
        delivery_status=models.CredentialDeliveryStatus.PENDING,
        ip_address=ip,
        user_agent=user_agent,
    )
    db.add(reset_token_record)
    db.flush()
    invalidate_outstanding_tokens(db, user, reset_token_record.id)
    revoke_sessions(db, user, "recovery_requested")
    db.commit()

    brand = current_brand(db)
    reset_url = f"{APP_URL.rstrip('/')}/reset-password?token={raw_token}"
    result = send_email(
        to=email,
        subject=f"Password Reset Request - {brand.name}",
        html=password_reset_email_html(
            recipient_name=name,
            reset_url=reset_url,
            expires_minutes=PASSWORD_RESET_TOKEN_EXPIRE_MINUTES,
            brand=brand,
        ),
        sender_name=brand.name,
        idempotency_key=f"password-recovery:{reset_token_record.id}",
    )
    reset_token_record.delivery_attempts += 1
    reset_token_record.delivery_status = (
        models.CredentialDeliveryStatus.SENT
        if result.ok
        else models.CredentialDeliveryStatus.FAILED
    )
    reset_token_record.delivery_completed_at = datetime.utcnow()
    reset_token_record.delivery_message_id = result.message_id
    reset_token_record.delivery_detail = result.detail
    db.commit()
    if not result.ok:
        logger.warning("Password reset email not delivered (status=%s)", result.status)

    audit_service.log_event(
        db,
        actor=user,
        event_type="auth.recovery_requested",
        action="request_recovery",
        entity_type="user",
        entity_id=str(user.id),
        new_values={"delivery_status": reset_token_record.delivery_status.value},
        request=request,
    )
    return schemas.GenericMessageResponse(message=generic_msg)


@router.post("/verify-reset-token")
def verify_reset_token(payload: schemas.VerifyResetTokenRequest, db: Session = Depends(get_db)):
    """
    Pre-validates a recovery token for the frontend without consuming it.
    """
    token_hash = _hash_token(payload.token)
    token_record = (
        db.query(models.PasswordResetToken)
        .filter(models.PasswordResetToken.token_hash == token_hash)
        .first()
    )
    if (
        not token_record
        or token_record.purpose != models.PasswordTokenPurpose.RECOVERY
        or token_record.used_at is not None
        or token_record.replaced_at is not None
    ):
        raise HTTPException(
            status_code=400,
            detail="This password reset link is invalid or has already been used.",
        )
    if token_record.expires_at <= datetime.utcnow():
        raise HTTPException(
            status_code=400,
            detail="This password reset link has expired. Please request a new one.",
        )
    if token_record.attempt_count >= 5:
        raise HTTPException(
            status_code=400,
            detail="Too many attempts on this link. Please request a new password reset.",
        )
    return {"valid": True}


@router.post("/reset-password", response_model=schemas.GenericMessageResponse)
def reset_password(
    payload: schemas.ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Consumes a valid recovery token atomically and updates the user's password.
    Revokes all active sessions for the user and clears login lockouts.
    """
    error = validate_password_strength(payload.new_password)
    if error:
        raise HTTPException(status_code=400, detail=error)

    token_hash = _hash_token(payload.token)

    # Concurrency / replay protection: Row lock on the token record
    token_record = (
        db.query(models.PasswordResetToken)
        .filter(models.PasswordResetToken.token_hash == token_hash)
        .with_for_update()
        .first()
    )

    if not token_record:
        audit_service.log_event(
            db,
            actor=None,
            event_type="auth.recovery_failed",
            action="reset_password",
            reason="unknown token hash",
            request=request,
        )
        raise HTTPException(
            status_code=400,
            detail="This password reset link is invalid or has already been used.",
        )

    if (
        token_record.purpose != models.PasswordTokenPurpose.RECOVERY
        or token_record.replaced_at is not None
    ):
        audit_service.log_event(
            db,
            actor=token_record.user,
            event_type="auth.recovery_failed",
            action="reset_password",
            reason="token is not an active recovery token",
            request=request,
        )
        raise HTTPException(
            status_code=400,
            detail="This password reset link is invalid or has already been used.",
        )

    # Check attempt limit
    if token_record.attempt_count >= 5:
        audit_service.log_event(
            db,
            actor=token_record.user,
            event_type="auth.recovery_failed",
            action="reset_password",
            reason="token attempt limit exceeded",
            request=request,
        )
        raise HTTPException(
            status_code=400,
            detail="Too many attempts on this link. Please request a new password reset.",
        )

    # Check single-use
    if token_record.used_at is not None:
        token_record.attempt_count += 1
        db.commit()
        audit_service.log_event(
            db,
            actor=token_record.user,
            event_type="auth.recovery_failed",
            action="reset_password",
            reason="token already used",
            request=request,
        )
        raise HTTPException(
            status_code=400,
            detail="This password reset link has already been used.",
        )

    # Check expiry
    if token_record.expires_at <= datetime.utcnow():
        token_record.attempt_count += 1
        db.commit()
        audit_service.log_event(
            db,
            actor=token_record.user,
            event_type="auth.recovery_failed",
            action="reset_password",
            reason="token expired",
            request=request,
        )
        raise HTTPException(
            status_code=400,
            detail="This password reset link has expired. Please request a new one.",
        )

    # Resolve user
    user = (
        db.query(models.User)
        .filter(models.User.id == token_record.user_id)
        .with_for_update()
        .first()
    )
    if not user:
        raise HTTPException(status_code=404, detail="User account not found.")

    if user.account_status in (models.AccountStatus.SUSPENDED, models.AccountStatus.DEACTIVATED):
        audit_service.log_event(
            db,
            actor=user,
            event_type="auth.recovery_blocked_inactive",
            action="reset_password",
            reason=f"account_status={user.account_status.value}",
            request=request,
        )
        raise HTTPException(
            status_code=403,
            detail="This account is currently suspended or deactivated. Contact an administrator.",
        )

    # Apply password reset
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    user.failed_login_count = 0
    user.locked_until = None

    # Consume current token
    token_record.used_at = datetime.utcnow()

    invalidate_outstanding_tokens(db, user, token_record.id)
    revoke_sessions(db, user, "password_recovery")

    notification_service.notify(
        db,
        user_id=user.id,
        category=models.NotificationCategory.ACCOUNT,
        title="Your password was reset",
        body="Your password was reset from a recovery link and all sessions were signed out.",
    )

    db.commit()
    db.refresh(user)

    audit_service.log_event(
        db,
        actor=user,
        event_type="auth.password_recovered",
        action="reset_password",
        entity_type="user",
        entity_id=str(user.id),
        request=request,
    )

    return schemas.GenericMessageResponse(
        message="Password has been successfully reset. You can now log in."
    )
