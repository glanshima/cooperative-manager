"""
Staff/admin user account management -- account lifecycle and
Office/Role assignment (Phase 1, Sections 7-9). This is distinct from
members.py (cooperative member business records) and from
routers/auth.py's create-member-login (which provisions a login for an
existing Member and is left untouched for backward compatibility).
"""
import uuid
import base64
import hashlib
import html
import secrets
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import models, schemas, audit_service, notification_service, blob_storage, profile_photo
from ..account_lifecycle import set_account_status, validate_password_strength
from ..auth import hash_password
from ..database import get_db
from ..deps import require_permission
from ..email_utils import send_email

router = APIRouter(prefix="/api/admin/users", tags=["admin-users"])


def _attach_admin_details(db: Session, users):
    user_list = users if isinstance(users, list) else [users]
    ids = [u.id for u in user_list]
    profiles = {p.user_id: p for p in db.query(models.AdminProfile).filter(models.AdminProfile.user_id.in_(ids)).all()} if ids else {}
    contacts = {c.user_id: c for c in db.query(models.AdminContact).filter(models.AdminContact.user_id.in_(ids)).all()} if ids else {}
    for user in user_list:
        profile, contact = profiles.get(user.id), contacts.get(user.id)
        if profile:
            user.admin_profile_name = f"{profile.last_name}, {profile.first_name} {profile.other_names or ''}".strip()
            user.admin_profile_last_name = profile.last_name
            user.admin_profile_email, user.admin_profile_phone, user.admin_profile_address = profile.email, profile.phone, profile.address
            user.admin_profile_has_photo = bool(profile.photo_url)
        if contact:
            user.admin_contact_type, user.admin_contact_name = contact.contact_type, contact.name
            user.admin_contact_email, user.admin_contact_phone = contact.email, contact.phone
            user.admin_contact_is_member, user.admin_contact_member_id = contact.is_cooperative_member, contact.related_member_id
            user.admin_contact_consent_status = contact.consent_status
            user.admin_contact_consent_delivery_status = contact.consent_delivery_status
    return users


@router.get("", response_model=List[schemas.UserOut])
def list_admin_users(
    current_user: models.User = Depends(require_permission("admin.user_manage")),
    db: Session = Depends(get_db),
):
    users = (
        db.query(models.User)
        .filter(models.User.role == models.UserRole.ADMIN)
        .order_by(models.User.username)
        .all()
    )
    return _attach_admin_details(db, users)


@router.post("", response_model=schemas.UserOut, status_code=201)
def create_admin_user(
    payload: schemas.AdminUserCreate,
    request: Request,
    current_user: models.User = Depends(require_permission("admin.user_manage")),
    db: Session = Depends(get_db),
):
    existing = db.query(models.User).filter(models.User.username == payload.username).first()
    if existing:
        raise HTTPException(status_code=409, detail="A user with this username already exists")

    error = validate_password_strength(payload.password)
    if error:
        raise HTTPException(status_code=400, detail=error)

    member = None
    contact_member = None
    if payload.is_cooperative_member:
        member = db.query(models.Member).filter(models.Member.id == payload.member_id).first()
        if not member:
            raise HTTPException(status_code=404, detail="Selected cooperative member was not found")
        if db.query(models.User).filter(models.User.role == models.UserRole.ADMIN, models.User.member_id == member.id).first():
            raise HTTPException(status_code=409, detail="This member is already linked to an admin account")
    if payload.contact_is_cooperative_member and payload.contact_member_id:
        contact_member = db.query(models.Member).filter(models.Member.id == payload.contact_member_id).first()
        if not contact_member:
            raise HTTPException(status_code=404, detail="Selected next-of-kin/guarantor member was not found")

    photo_url = None
    if not payload.is_cooperative_member:
        try:
            raw = base64.b64decode(payload.photo_image_base64, validate=True)
            data, content_type, extension = profile_photo.prepare_photo(raw, payload.photo_content_type)
            blob = blob_storage.upload_blob(f"admin-profiles/{uuid.uuid4()}.{extension}", data, content_type)
            photo_url = blob["url"]
        except (ValueError, profile_photo.PhotoRejected) as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Could not store the administrator photograph") from exc

    user = models.User(
        username=payload.username,
        password_hash=hash_password(payload.password),
        role=models.UserRole.ADMIN,
        must_change_password=True,
        account_status=payload.account_status,
        is_active=payload.account_status == models.AccountStatus.ACTIVE,
        is_super_admin=False,
        member_id=member.id if member else None,
    )
    db.add(user)
    try:
        db.flush()
        if not member:
            db.add(models.AdminProfile(
                user_id=user.id, first_name=payload.first_name, last_name=payload.last_name,
                other_names=payload.other_names, email=payload.email, phone=payload.phone,
                address=payload.address, photo_url=photo_url,
            ))
        if payload.contact_type:
            contact_name = contact_member.name if contact_member else payload.contact_name
            contact_email = contact_member.email if contact_member else payload.contact_email
            contact_phone = contact_member.phone if contact_member else payload.contact_phone
            pending = not payload.contact_is_cooperative_member
            raw_token = secrets.token_urlsafe(40) if pending else None
            contact = models.AdminContact(
                user_id=user.id, contact_type=payload.contact_type,
                is_cooperative_member=payload.contact_is_cooperative_member,
                related_member_id=contact_member.id if contact_member else None,
                name=contact_name, email=contact_email, phone=contact_phone,
                address=payload.contact_address, consent_status="pending" if pending else "not_required",
                consent_token_hash=hashlib.sha256(raw_token.encode()).hexdigest() if raw_token else None,
                consent_expires_at=datetime.utcnow() + timedelta(days=14) if raw_token else None,
                created_by_user_id=current_user.id,
            )
            db.add(contact)
        db.commit()
    except IntegrityError:
        db.rollback()
        if photo_url: blob_storage.delete_blob(photo_url)
        raise HTTPException(status_code=409, detail="Username or member link is already in use")
    except Exception:
        db.rollback()
        if photo_url: blob_storage.delete_blob(photo_url)
        raise
    db.refresh(user)

    if payload.contact_type and not payload.contact_is_cooperative_member:
        from ..routers.auth import APP_URL
        url = f"{APP_URL.rstrip('/')}/admin-contact-consent?token={raw_token}"
        safe_url = html.escape(url, quote=True)
        safe_admin = html.escape((f"{payload.last_name}, {payload.first_name} {payload.other_names or ''}").strip())
        safe_contact = html.escape(payload.contact_name or "")
        kind = "next of kin" if payload.contact_type == "next_of_kin" else "guarantor"
        result = send_email(
            payload.contact_email,
            "Consent requested for cooperative administrator registration",
            f"<p>Dear {safe_contact},</p><p>{safe_admin} has listed you as their {kind}. Your consent is required.</p><p><a href=\"{safe_url}\">Review and give consent</a></p><p>This link expires in 14 days.</p>",
        )
        contact = db.query(models.AdminContact).filter(models.AdminContact.user_id == user.id).first()
        contact.consent_delivery_status = result.status
        contact.consent_delivery_message_id = result.message_id
        contact.consent_delivery_detail = result.detail
        contact.consent_sent_at = datetime.utcnow() if result.ok else None
        db.commit()

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="admin.user_created",
        action="create",
        entity_type="user",
        entity_id=str(user.id),
        new_values={"username": user.username, "account_status": user.account_status.value, "member_id": str(user.member_id) if user.member_id else None, "nonmember_profile": not bool(member)},
        request=request,
    )
    return _attach_admin_details(db, user)


@router.get("/contact-consent", response_model=schemas.AdminContactConsentView)
def view_admin_contact_consent(token: str, db: Session = Depends(get_db)):
    digest = __import__("hashlib").sha256(token.encode()).hexdigest()
    contact = db.query(models.AdminContact).filter(models.AdminContact.consent_token_hash == digest).first()
    if not contact:
        raise HTTPException(status_code=404, detail="Consent link is invalid or has already been used")
    status = contact.consent_status
    if status == "pending" and contact.consent_expires_at and contact.consent_expires_at < datetime.utcnow():
        status = "expired"
    profile = db.query(models.AdminProfile).filter(models.AdminProfile.user_id == contact.user_id).first()
    member = db.query(models.Member).filter(models.Member.id == contact.related_member_id).first() if contact.related_member_id else None
    admin_name = profile and f"{profile.last_name}, {profile.first_name} {profile.other_names or ''}" or (member.name if member else "Cooperative administrator")
    return {"status": status, "admin_name": admin_name.strip(), "contact_name": contact.name, "contact_type": contact.contact_type, "expires_at": contact.consent_expires_at}


@router.post("/contact-consent")
def accept_admin_contact_consent(payload: schemas.AdminContactConsentAccept, db: Session = Depends(get_db)):
    digest = __import__("hashlib").sha256(payload.token.encode()).hexdigest()
    contact = db.query(models.AdminContact).filter(models.AdminContact.consent_token_hash == digest).with_for_update().first()
    if not contact or contact.consent_status != "pending":
        raise HTTPException(status_code=404, detail="Consent link is invalid or has already been used")
    if contact.consent_expires_at and contact.consent_expires_at < datetime.utcnow():
        contact.consent_status = "expired"
        db.commit()
        raise HTTPException(status_code=410, detail="This consent link has expired")
    contact.consent_status = "accepted"
    contact.consent_accepted_at = datetime.utcnow()
    contact.consent_token_hash = None
    db.commit()
    return {"message": "Consent recorded. The administrator's account is now eligible for assigned permissions."}


@router.post("/{user_id}/contact-consent/resend")
def resend_admin_contact_consent(
    user_id: uuid.UUID,
    current_user: models.User = Depends(require_permission("admin.user_manage")),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.id == user_id, models.User.role == models.UserRole.ADMIN).first()
    contact = db.query(models.AdminContact).filter(models.AdminContact.user_id == user_id).first()
    profile = db.query(models.AdminProfile).filter(models.AdminProfile.user_id == user_id).first()
    if not user or not contact or contact.is_cooperative_member:
        raise HTTPException(status_code=404, detail="External next-of-kin or guarantor record not found")
    if contact.consent_status == "accepted":
        raise HTTPException(status_code=409, detail="Consent has already been recorded")
    raw_token = secrets.token_urlsafe(40)
    contact.consent_status = "pending"
    contact.consent_token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    contact.consent_expires_at = datetime.utcnow() + timedelta(days=14)
    contact.consent_delivery_status = "sending"
    db.commit()
    from ..routers.auth import APP_URL
    url = html.escape(f"{APP_URL.rstrip('/')}/admin-contact-consent?token={raw_token}", quote=True)
    admin_name = profile and f"{profile.last_name}, {profile.first_name} {profile.other_names or ''}".strip() or user.username
    kind = "next of kin" if contact.contact_type == "next_of_kin" else "guarantor"
    result = send_email(
        contact.email or "", "Consent requested for cooperative administrator registration",
        f"<p>Dear {html.escape(contact.name)},</p><p>{html.escape(admin_name)} has listed you as their {kind}. Your consent is required.</p><p><a href=\"{url}\">Review and give consent</a></p><p>This link expires in 14 days.</p>",
    )
    contact.consent_delivery_status = result.status
    contact.consent_delivery_message_id = result.message_id
    contact.consent_delivery_detail = result.detail
    contact.consent_sent_at = datetime.utcnow() if result.ok else None
    db.commit()
    return {"consent_status": contact.consent_status, "delivery_status": result.status}


@router.patch("/{user_id}/status", response_model=schemas.UserOut)
def update_admin_user_status(
    user_id: uuid.UUID,
    payload: schemas.AdminUserStatusUpdate,
    request: Request,
    current_user: models.User = Depends(require_permission("admin.user_manage")),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_user.id and payload.account_status != models.AccountStatus.ACTIVE:
        raise HTTPException(status_code=400, detail="You cannot deactivate or suspend your own account")

    previous_status = user.account_status.value
    notification_service.notify(
        db,
        user_id=user.id,
        category=models.NotificationCategory.ACCOUNT,
        title="Account status changed",
        body=(
            f"An administrator changed your account status to "
            f"{payload.account_status.value}."
            + (f" Reason: {payload.reason}" if payload.reason else "")
        ),
    )
    set_account_status(db, user, payload.account_status, changed_by=current_user, reason=payload.reason)

    # A deactivated/suspended user's outstanding sessions are revoked
    # immediately, so "loses authority" doesn't wait for JWT expiry.
    if payload.account_status != models.AccountStatus.ACTIVE:
        for session in db.query(models.AuthSession).filter(
            models.AuthSession.user_id == user.id, models.AuthSession.revoked_at.is_(None)
        ):
            from datetime import datetime

            session.revoked_at = datetime.utcnow()
            session.revoked_reason = f"account status changed to {payload.account_status.value}"
        db.commit()

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="admin.user_status_changed",
        action="update",
        entity_type="user",
        entity_id=str(user.id),
        previous_values={"account_status": previous_status},
        new_values={"account_status": payload.account_status.value, "reason": payload.reason},
        request=request,
    )
    return user


@router.patch("/{user_id}/member-link", response_model=schemas.UserOut)
def update_admin_user_member_link(
    user_id: uuid.UUID,
    payload: schemas.AdminUserMemberLinkUpdate,
    request: Request,
    current_user: models.User = Depends(require_permission("admin.user_manage")),
    db: Session = Depends(get_db),
):
    """
    Controlled Phase 1 Remediation, Sections 1 and 10: explicitly link
    (or unlink) an admin account to the Member record it belongs to, for
    an elected EXCO officer who is also a cooperative member. This is
    the ONLY way User.member_id is ever set for an admin account -- there
    is no automatic/inferred linking anywhere in the codebase, by design
    (see self_conflict.py's module docstring for why: a wrong inference
    could either wrongly block an unrelated person or, worse, fail to
    catch a real conflict).

    Once linked, self_conflict.require_no_member_conflict() uses this
    field to block this admin from approving, disbursing, verifying, or
    otherwise administratively acting on their own member record,
    financial transactions, or a member linked to them as Next of Kin
    -- a protection that applies even if this admin is a super-admin
    (see self_conflict.py; super-admin status is never checked there).
    """
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role != models.UserRole.ADMIN:
        raise HTTPException(
            status_code=400,
            detail="Only admin-role accounts can be linked via this endpoint.",
        )

    # Governance Objective 2 (Admin Self-Link Protection): an admin can
    # never use this endpoint to set/change THEIR OWN account's
    # member_id -- decided as a blanket rule (not "only their own
    # existing member"), since allowing an admin to link themselves to
    # SOME OTHER member would let them grant themselves administrative
    # control over their own identity-mapping just as much as linking to
    # "their own" member would. Self-UNLINK (payload.member_id is None)
    # is deliberately NOT blocked here -- removing your own link removes
    # power rather than granting it, and Section 4's separate role-based
    # unlink protection still applies regardless of who performs it.
    # Unconditional: current_user.is_super_admin is never checked, same
    # as every other conflict-of-interest protection in this codebase
    # (self_conflict.py).
    if current_user.id == user_id and payload.member_id is not None:
        audit_service.log_event(
            db,
            actor=current_user,
            event_type="admin.member_link_self_conflict_denied",
            action="deny",
            entity_type="user",
            entity_id=str(user.id),
            reason=f"Blocked: admin attempted to link their own account to member {payload.member_id}.",
            request=request,
        )
        raise HTTPException(
            status_code=409,
            detail={
                "error": "self_conflict",
                "message": (
                    "You cannot link your own account to a Member record. "
                    "Ask another authorized admin to perform this link."
                ),
            },
        )

    previous_member_id = str(user.member_id) if user.member_id else None

    if payload.member_id is not None:
        member = db.query(models.Member).filter(models.Member.id == payload.member_id).first()
        if not member:
            raise HTTPException(status_code=404, detail="Member not found")

        # Friendly pre-check before relying on the partial unique index
        # as a backstop (Section 1: at most one ADMIN-role user per
        # member_id -- a member-role self-service account for the same
        # person, if one exists, is a separate row and unaffected).
        already_linked = (
            db.query(models.User)
            .filter(
                models.User.role == models.UserRole.ADMIN,
                models.User.member_id == payload.member_id,
                models.User.id != user_id,
            )
            .first()
        )
        if already_linked:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Member {payload.member_id} is already linked to another admin "
                    f"account ({already_linked.username})."
                ),
            )
    else:
        # Governance Objective 1, Section 4: do not allow the invalid
        # state (member_id=NULL while an active role.requires_member_link
        # role is held). Only checked when actually clearing a link
        # (payload.member_id is None) and only when the user currently
        # HAS a link to clear -- changing from one member to a different
        # one never passes through this branch, since the resulting
        # member_id is still non-null.
        if user.member_id is not None and _user_has_active_member_required_role(db, user_id):
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "member_link_required",
                    "message": (
                        "This account cannot be unlinked from its Member because it holds "
                        "an active role that requires Member linkage. Change or revoke "
                        "that role first."
                    ),
                },
            )

    user.member_id = payload.member_id
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This member is already linked to another admin account.",
        )
    db.refresh(user)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="admin.user_member_link_changed",
        action="update",
        entity_type="user",
        entity_id=str(user.id),
        previous_values={"member_id": previous_member_id},
        new_values={"member_id": str(user.member_id) if user.member_id else None},
        reason=payload.reason,
        request=request,
    )
    return user


@router.get("/{user_id}/assignments", response_model=List[schemas.UserRoleAssignmentOut])
def list_user_assignments(
    user_id: uuid.UUID,
    current_user: models.User = Depends(require_permission("admin.role_manage")),
    db: Session = Depends(get_db),
):
    assignments = (
        db.query(models.UserRoleAssignment)
        .filter(models.UserRoleAssignment.user_id == user_id)
        .all()
    )
    return [_to_assignment_out(a) for a in assignments]


def _user_has_active_member_required_role(db: Session, user_id: uuid.UUID) -> bool:
    """
    Admin Identity Governance remediation, Governance Objective 1
    (Sections 3-5): true if `user_id` currently holds at least one
    ACTIVE role assignment whose Role has requires_member_link=True.
    Mirrors the exact active-assignment convention already used by
    deps.py::user_has_permission (UserRoleAssignment.is_active AND
    Role.is_active), so "active" means the same thing here as it does
    everywhere else permission/role state is checked in this codebase.
    """
    return (
        db.query(models.UserRoleAssignment)
        .join(models.Role, models.UserRoleAssignment.role_id == models.Role.id)
        .filter(
            models.UserRoleAssignment.user_id == user_id,
            models.UserRoleAssignment.is_active.is_(True),
            models.Role.is_active.is_(True),
            models.Role.requires_member_link.is_(True),
        )
        .first()
        is not None
    )


@router.post("/{user_id}/assignments", response_model=schemas.UserRoleAssignmentOut, status_code=201)
def assign_role(
    user_id: uuid.UUID,
    payload: schemas.UserRoleAssignmentCreate,
    request: Request,
    current_user: models.User = Depends(require_permission("admin.role_manage")),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user or user.role != models.UserRole.ADMIN:
        raise HTTPException(status_code=404, detail="Admin user not found")
    role = db.query(models.Role).filter(models.Role.id == payload.role_id).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    if payload.office_id:
        office = db.query(models.Office).filter(models.Office.id == payload.office_id).first()
        if not office:
            raise HTTPException(status_code=404, detail="Office not found")

    # Governance Objective 1, Section 3: a role marked requires_member_link
    # cannot be assigned to an account with no linked Member. Backend-
    # authoritative -- enforced here regardless of caller (UI, direct API
    # call, future client).
    if role.requires_member_link and user.member_id is None:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "member_link_required",
                "message": (
                    "This role requires the user account to be linked to a Member "
                    "before the role can be assigned."
                ),
            },
        )

    assignment = models.UserRoleAssignment(
        user_id=user_id,
        role_id=payload.role_id,
        office_id=payload.office_id,
        assigned_by_user_id=current_user.id,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="admin.role_assigned",
        action="create",
        entity_type="user_role_assignment",
        entity_id=str(assignment.id),
        new_values={"user_id": str(user_id), "role": role.name},
        request=request,
    )
    return _to_assignment_out(assignment)


@router.delete("/{user_id}/assignments/{assignment_id}", status_code=204)
def revoke_role(
    user_id: uuid.UUID,
    assignment_id: uuid.UUID,
    request: Request,
    current_user: models.User = Depends(require_permission("admin.role_manage")),
    db: Session = Depends(get_db),
):
    assignment = (
        db.query(models.UserRoleAssignment)
        .filter(models.UserRoleAssignment.id == assignment_id, models.UserRoleAssignment.user_id == user_id)
        .first()
    )
    if not assignment:
        raise HTTPException(status_code=404, detail="Assignment not found")

    from datetime import datetime

    assignment.is_active = False
    assignment.revoked_at = datetime.utcnow()
    assignment.revoked_by_user_id = current_user.id
    db.commit()

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="admin.role_revoked",
        action="update",
        entity_type="user_role_assignment",
        entity_id=str(assignment.id),
        request=request,
    )
    return None


def _to_assignment_out(a: models.UserRoleAssignment) -> schemas.UserRoleAssignmentOut:
    return schemas.UserRoleAssignmentOut(
        id=a.id,
        user_id=a.user_id,
        role_id=a.role_id,
        role_name=a.role.name if a.role else "",
        office_id=a.office_id,
        office_name=a.office.name if a.office else None,
        is_active=a.is_active,
        assigned_at=a.assigned_at,
        revoked_at=a.revoked_at,
    )


@router.post("/{user_id}/reset-password", response_model=schemas.UserOut)
def reset_admin_user_password(
    user_id: uuid.UUID,
    payload: schemas.AdminUserPasswordResetRequest,
    request: Request,
    current_user: models.User = Depends(require_permission("admin.user_manage")),
    db: Session = Depends(get_db),
):
    """
    Authorized Admin resets a staff/admin user's password with a temporary password,
    forces password change on their next login (must_change_password=True),
    clears any active lockout, and revokes all active sessions for that user.
    """
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role != models.UserRole.ADMIN:
        raise HTTPException(status_code=400, detail="Only staff/admin accounts can be reset via this endpoint")

    error = validate_password_strength(payload.temporary_password)
    if error:
        raise HTTPException(status_code=400, detail=error)

    user.password_hash = hash_password(payload.temporary_password)
    user.must_change_password = True
    user.failed_login_count = 0
    user.locked_until = None

    # Revoke all active sessions for this user
    from datetime import datetime as _datetime
    for session in db.query(models.AuthSession).filter(
        models.AuthSession.user_id == user.id, models.AuthSession.revoked_at.is_(None)
    ):
        session.revoked_at = _datetime.utcnow()
        session.revoked_reason = "admin_password_reset"

    notification_service.notify(
        db,
        user_id=user.id,
        category=models.NotificationCategory.ACCOUNT,
        title="Your password was reset",
        body=(
            "An administrator reset your password. Sign in with the temporary "
            "password you were given and choose a new one."
        ),
        link_path="/change-password",
    )

    db.commit()
    db.refresh(user)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="admin.user_password_reset",
        action="update",
        entity_type="user",
        entity_id=str(user.id),
        request=request,
    )
    return user
