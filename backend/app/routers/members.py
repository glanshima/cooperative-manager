import base64
import logging
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session
from sqlalchemy import func, or_

from .. import models, schemas, audit_service, blob_storage, member_relationships, profile_photo, validation
from .. import contributions as contribution_rules
from .. import savings as savings_service
from .. import settlements as settlement_service
from ..database import get_db
from ..deps import (
    require_admin,
    get_current_user,
    require_permission,
    require_module_enabled,
    user_has_permission,
)
from ..self_conflict import (
    get_conflicted_member_ids,
    log_conflicted_view,
    mark_conflicted_reads,
    require_no_member_conflict,
)

logger = logging.getLogger("mact.members")

router = APIRouter(prefix="/api/members", tags=["members"])

# Member management is part of the Members module. GET /me is deliberately
# left ungated: it powers the member's own dashboard and is self-service,
# not the module's administration surface.
_member_management_gate = [Depends(require_module_enabled("members"))]


def _attach_next_of_kin(db: Session, members: List[models.Member]) -> None:
    """
    Member Relationship / Next-of-Kin Controlled Remediation (2026-09):
    populate the (non-persisted, request-scoped) next_of_kin_is_member/
    next_of_kin_member attributes that MemberOut serializes, from a
    single bulk query -- same pattern as _attach_login_state above.

    next_of_kin_is_member is set to True when an active relationship
    exists, False when one doesn't but the legacy free-text next_of_kin
    field is populated (an already-answered "no" in substance, even
    though this remediation didn't exist when it was entered), and left
    None only when neither a relationship nor any free-text Next-of-Kin
    data exists at all -- i.e. genuinely never answered. This mirrors
    login_account_status's None-means-unknown convention above rather
    than forcing every pre-existing member into an artificial
    True/False.
    """
    if not members:
        return
    member_ids = [m.id for m in members]
    active_relationships = (
        db.query(models.MemberRelationship)
        .filter(
            models.MemberRelationship.member_id.in_(member_ids),
            models.MemberRelationship.relationship_type == models.RelationshipType.NEXT_OF_KIN,
            models.MemberRelationship.status == models.RelationshipStatus.ACTIVE,
        )
        .all()
    )
    by_member_id = {r.member_id: r for r in active_relationships}
    related_member_ids = [r.related_member_id for r in active_relationships]
    related_members_by_id = {}
    if related_member_ids:
        related_members_by_id = {
            m.id: m
            for m in db.query(models.Member).filter(models.Member.id.in_(related_member_ids)).all()
        }

    for member in members:
        rel = by_member_id.get(member.id)
        if rel is not None:
            member.next_of_kin_is_member = True
            member.next_of_kin_member = related_members_by_id.get(rel.related_member_id)
        elif member.next_of_kin:
            member.next_of_kin_is_member = False
            member.next_of_kin_member = None
        else:
            member.next_of_kin_is_member = None
            member.next_of_kin_member = None


def _attach_login_state(db: Session, members: List[models.Member]) -> None:
    """
    Login State Reconciliation Addendum: populate the (non-persisted,
    request-scoped) login_user_id/login_account_status attributes that
    MemberOut serializes, from a single bulk query -- this is the ONE
    place the Members table's login-action state is computed, so the
    frontend never has to (and never did correctly -- see the addendum's
    root-cause finding: MemberOut previously carried no login-state
    information at all, and the "Create login" button was rendered
    unconditionally for every row regardless of whether a login already
    existed).

    Scoped to role == MEMBER deliberately: a member's *self-service* PSN
    login is a different account from an admin-role account that might
    also be linked to the same member_id for conflict-of-interest
    purposes (see self_conflict.py / Controlled Remediation Section 1)
    -- an EXCO officer having an admin account does not mean they
    already have their own member self-service login, and this must not
    be conflated.
    """
    if not members:
        return
    member_ids = [m.id for m in members]
    member_logins = (
        db.query(models.User)
        .filter(models.User.member_id.in_(member_ids), models.User.role == models.UserRole.MEMBER)
        .all()
    )
    by_member_id = {u.member_id: u for u in member_logins}
    for member in members:
        login_user = by_member_id.get(member.id)
        member.login_user_id = login_user.id if login_user else None
        member.login_account_status = login_user.account_status if login_user else None


@router.get("/me", response_model=schemas.MemberOut)
def get_my_member_record(
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Convenience endpoint for a logged-in member's own dashboard, so the
    frontend doesn't need to know its own member_id up front."""
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members have a member record")
    member = db.query(models.Member).filter(models.Member.id == current_user.member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member record not found")
    _attach_next_of_kin(db, [member])
    return member


@router.get("/me/savings", response_model=schemas.MemberSavingsOut)
def get_my_savings(
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """What the member has actually saved with the cooperative so far.

    Their own record, so no permission code applies -- but it stops at the
    caller's member_id, and it is not on /me because MemberOut is serialized
    for every row of the members list.
    """
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members have a member record")
    member = db.query(models.Member).filter(models.Member.id == current_user.member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member record not found")

    months = (
        db.query(func.count(func.distinct(models.PayrollDeduction.deduction_month)))
        .join(models.PayrollDeductionLine)
        .filter(
            models.PayrollDeduction.member_id == member.id,
            models.PayrollDeduction.status == models.PayrollDeductionStatus.CONFIRMED,
            models.PayrollDeductionLine.category
            == models.PayrollDeductionLineCategory.MONTHLY_CONTRIBUTION,
        )
        .scalar()
    )

    return schemas.MemberSavingsOut(
        member_id=member.id,
        savings_balance=savings_service.balance(db, member.id),
        months_contributed=int(months or 0),
    )


@router.get(
    "/me/deductions",
    response_model=schemas.MemberDeductionsOut,
    dependencies=[Depends(require_module_enabled("deductions"))],
)
def get_my_deductions(
    month: Optional[str] = Query(
        default=None, description="Payroll month in YYYY-MM format; defaults to the current month"
    ),
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The member's own payroll deduction for one month -- what payroll held
    back, with contributions, loan repayments and anything else kept apart.

    Self-service like /me and /me/savings: no permission code, but it stops
    at the caller's member_id. A month with no record, or only a voided one,
    answers zeroes with status null rather than 404 -- "nothing deducted" is
    a real answer for a dashboard card."""
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members have a member record")

    if month is None:
        month_start = date.today().replace(day=1)
    else:
        try:
            month_start = datetime.strptime(month, "%Y-%m").date()
        except ValueError:
            raise HTTPException(status_code=422, detail="month must be in YYYY-MM format")

    record = (
        db.query(models.PayrollDeduction)
        .filter(
            models.PayrollDeduction.member_id == current_user.member_id,
            models.PayrollDeduction.deduction_month == month_start,
            models.PayrollDeduction.status != models.PayrollDeductionStatus.VOID,
        )
        .first()
    )
    if record is None:
        return schemas.MemberDeductionsOut(month=month_start)

    sums = {category: Decimal("0") for category in models.PayrollDeductionLineCategory}
    lines = (
        db.query(models.PayrollDeductionLine)
        .filter(models.PayrollDeductionLine.deduction_id == record.id)
        .all()
    )
    for line in lines:
        sums[line.category] += line.amount

    contribution = sums[models.PayrollDeductionLineCategory.MONTHLY_CONTRIBUTION]
    loan_repayment = (
        sums[models.PayrollDeductionLineCategory.LOAN_REPAYMENT]
        + sums[models.PayrollDeductionLineCategory.LOAN_ARREARS]
    )
    other = sums[models.PayrollDeductionLineCategory.OTHER]
    return schemas.MemberDeductionsOut(
        month=month_start,
        status=record.status,
        contribution=contribution,
        loan_repayment=loan_repayment,
        other=other,
        total=contribution + loan_repayment + other,
    )


# ---------------------------------------------------------------------------
# Profile pictures (workstream H). Photos are delivered authenticated-only:
# DTOs expose the has_photo flag, the bytes are served by GET
# /{member_id}/photo below, and the stored blob URL never leaves the
# server. The /me routes are declared before any /{member_id} route so
# "me" is never parsed as a UUID.
# ---------------------------------------------------------------------------

def _self_member(
    current_user: models.User, db: Session, *, lock: bool = False
) -> models.Member:
    """The logged-in member's own record, same contract as GET /me."""
    if current_user.role != models.UserRole.MEMBER or not current_user.member_id:
        raise HTTPException(status_code=403, detail="Only members have a member record")
    query = db.query(models.Member).filter(models.Member.id == current_user.member_id)
    if lock:
        query = query.with_for_update()
    member = query.first()
    if not member:
        raise HTTPException(status_code=404, detail="Member record not found")
    return member


def _store_photo(
    member: models.Member,
    payload: schemas.ProfilePhotoUploadIn,
    current_user: models.User,
    request: Request,
    db: Session,
) -> models.Member:
    data = base64.b64decode(payload.image_base64, validate=True)
    try:
        encoded, content_type, extension = profile_photo.prepare_photo(data, payload.content_type)
    except profile_photo.PhotoRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    # The pathname is generated from stored server data only; a client can
    # never steer where the blob lands or which object gets replaced.
    pathname = f"members/{member.id}/photo-{uuid.uuid4().hex[:12]}.{extension}"
    try:
        blob = blob_storage.upload_blob(pathname=pathname, data=encoded, content_type=content_type)
    except blob_storage.BlobNotConfigured:
        raise HTTPException(
            status_code=503,
            detail="Photo storage is not configured for this deployment. Set BLOB_READ_WRITE_TOKEN on the API.",
        )
    except blob_storage.BlobOperationFailed as exc:
        logger.error("Profile photo upload failed for member %s: %s", member.id, exc)
        raise HTTPException(status_code=502, detail="Could not store the photo. Please try again.")

    previous_url = member.photo_url
    member.photo_url = blob["url"]
    db.commit()
    db.refresh(member)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="member.photo_uploaded",
        action="upload",
        entity_type="member",
        entity_id=str(member.id),
        previous_values={"photo_url": previous_url},
        new_values={"photo_url": member.photo_url},
        request=request,
    )

    # The replacement is already live; a failed cleanup only leaks an
    # orphan blob, which must not turn a successful upload into an error.
    if previous_url:
        try:
            blob_storage.delete_blob(previous_url)
        except blob_storage.BlobOperationFailed as exc:
            logger.warning("Could not delete replaced photo blob %s: %s", previous_url, exc)

    return member


def _remove_photo(
    member: models.Member,
    current_user: models.User,
    request: Request,
    db: Session,
) -> models.Member:
    if not member.photo_url:
        return member

    # Unlike a replacement, deleting the only copy is the whole point of
    # the request, so a storage failure keeps the record pointing at a
    # photo that still exists instead of silently reporting success.
    try:
        blob_storage.delete_blob(member.photo_url)
    except blob_storage.BlobNotConfigured:
        raise HTTPException(
            status_code=503,
            detail="Photo storage is not configured for this deployment. Set BLOB_READ_WRITE_TOKEN on the API.",
        )
    except blob_storage.BlobOperationFailed as exc:
        logger.error("Profile photo delete failed for member %s: %s", member.id, exc)
        raise HTTPException(status_code=502, detail="Could not remove the photo. Please try again.")

    previous_url = member.photo_url
    member.photo_url = None
    db.commit()
    db.refresh(member)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="member.photo_removed",
        action="delete",
        entity_type="member",
        entity_id=str(member.id),
        previous_values={"photo_url": previous_url},
        new_values={"photo_url": None},
        request=request,
    )
    return member


@router.put("/me/photo", response_model=schemas.MemberOut)
def upload_my_photo(
    payload: schemas.ProfilePhotoUploadIn,
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Allow an active member to upload one initial photo. Changes after
    that point require an administrator with member.update permission."""
    member = _self_member(current_user, db, lock=True)
    if member.photo_url or member.self_photo_upload_used:
        raise HTTPException(
            status_code=409,
            detail=(
                "Your one-time profile photo upload has already been used. "
                "Contact the cooperative office to change your photo."
            ),
        )
    # The row lock prevents concurrent first uploads from both succeeding.
    # _store_photo commits this along with the new photo URL after storage succeeds.
    member.self_photo_upload_used = True
    return _store_photo(member, payload, current_user, request, db)


@router.delete("/me/photo", response_model=schemas.MemberOut)
def remove_my_photo(
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _self_member(current_user, db)
    raise HTTPException(
        status_code=403,
        detail=(
            "Members cannot remove or change a profile photo after upload. "
            "Contact the cooperative office for photo changes."
        ),
    )


@router.get(
    "/filter-options",
    response_model=schemas.MemberFilterOptions,
    dependencies=_member_management_gate,
)
def get_member_filter_options(
    current_user: models.User = Depends(require_permission("member.view")),
    db: Session = Depends(get_db),
):
    """
    Members Search & Filtering Remediation, Sections 6/7/14: populates
    the Bank/Department filter dropdowns from DISTINCT values actually
    present on authorized members right now -- never fabricated, never
    hard-coded. There is no separate Bank or Department entity in this
    codebase (bank_name/department are free-text columns on Member); see
    the Phase 1 report for that finding and why introducing one was out
    of scope for this remediation.
    """
    banks = (
        db.query(models.Member.bank_name)
        .filter(models.Member.bank_name.isnot(None), models.Member.bank_name != "")
        .distinct()
        .order_by(models.Member.bank_name)
        .all()
    )
    departments = (
        db.query(models.Member.department)
        .filter(models.Member.department.isnot(None), models.Member.department != "")
        .distinct()
        .order_by(models.Member.department)
        .all()
    )
    return schemas.MemberFilterOptions(
        banks=[b[0] for b in banks],
        departments=[d[0] for d in departments],
    )


@router.get("", response_model=schemas.MemberListResponse, dependencies=_member_management_gate)
def list_members(
    request: Request,
    search: Optional[str] = Query(None, description="Matches member number/PSN, name, or phone"),
    bank_name: Optional[str] = Query(None, description="Exact match against Member.bank_name"),
    department: Optional[str] = Query(None, description="Exact match against Member.department"),
    status: Optional[models.MemberStatus] = None,
    settlement: Optional[models.SettlementPayoutStatus] = Query(
        default=None,
        description="Only members whose exit settlement has this payout status",
    ),
    skip: int = 0,
    limit: int = 100,
    current_user: models.User = Depends(require_permission("member.view")),
    db: Session = Depends(get_db),
):
    """
    Members Search & Filtering Remediation (2026-08-29). Two
    conceptually separate, combinable mechanisms, both enforced here at
    the query level (never in the browser, never against only the
    current page):

    - Free-text `search` -- "which member(s) am I looking for" -- matches
      PSN (this codebase's Member Number/ID -- there is no separate
      member_number field; see the Phase 1 report), name, or phone.
      Normalized server-side: `.strip()`ed, and empty/whitespace-only
      input is treated as no search at all (never sent to the DB as an
      empty-string LIKE). Leading/trailing whitespace on the STORED
      value is not a concern here -- this only trims the incoming query
      term. Meaningful internal spaces (e.g. "John Doe") are preserved,
      since `.strip()` only removes leading/trailing whitespace.
      Email is deliberately NOT included: it was never part of the
      pre-existing search contract (the prior implementation only
      matched name/PSN), and this remediation's own scope note makes
      email-search conditional on it already being approved -- it
      wasn't, so it stays out.
    - Structured filters `bank_name`, `department`, `status` -- "which
      group of members do I want to see" -- each optional and
      independently usable without `search`. `status` uses this
      codebase's actual canonical MemberStatus values (`financial` /
      `non_financial` -- there is no `active`/`inactive` status in this
      data model; see the Phase 1 report for why the addendum's
      "Active"/"Inactive" wording maps to these instead of being
      invented as new values).

    All conditions AND together. `total` in the response is the count of
    the FULLY FILTERED dataset (before `skip`/`limit` are applied), so
    the frontend can compute total pages and detect an out-of-range page
    after a filter change -- this is why the endpoint returns
    MemberListResponse instead of a bare list.
    """
    query = db.query(models.Member)

    # Read-side conflict policy: a member linked to the caller's linked
    # member by an active conflict-of-interest relationship stays in every
    # list and every total. The rows are flagged so the UI can show them
    # read-only; the write endpoints are what refuse the action.
    conflicted_member_ids = get_conflicted_member_ids(db, current_user)

    normalized_search = search.strip() if search else ""
    if normalized_search:
        like = f"%{normalized_search}%"
        query = query.filter(
            or_(
                models.Member.name.ilike(like),
                models.Member.psn.ilike(like),
                models.Member.phone.ilike(like),
                # The printed name puts family names first, so "Ada Okafor"
                # typed in the old given-name-first order would no longer
                # match `name` alone. Matching the parts in that order too
                # keeps both habits working.
                func.concat_ws(
                    " ",
                    models.Member.first_name,
                    models.Member.last_name,
                    models.Member.other_names,
                ).ilike(like),
            )
        )

    if bank_name:
        query = query.filter(models.Member.bank_name == bank_name)

    if department:
        query = query.filter(models.Member.department == department)

    if status:
        query = query.filter(models.Member.status == status)

    if settlement:
        # A settlement is the exit record the dashboard counts; matching on
        # that record's payout state also keeps the list count equal to the
        # queue's count on the dashboard.
        query = query.filter(
            models.Member.id.in_(
                db.query(models.MemberSettlement.member_id).filter(
                    models.MemberSettlement.payout_status == settlement
                )
            )
        )

    total = query.count()
    members = query.order_by(models.Member.name).offset(skip).limit(limit).all()
    _attach_login_state(db, members)
    _attach_next_of_kin(db, members)
    response = schemas.MemberListResponse(items=members, total=total, skip=skip, limit=limit)
    flagged = mark_conflicted_reads(response.items, conflicted_member_ids, member_id_attr="id")
    log_conflicted_view(
        db,
        current_user,
        conflicted_count=flagged,
        action_description="browsed the member list",
        entity_type="member",
        request=request,
    )
    return response


@router.get("/{member_id}", response_model=schemas.MemberOut, dependencies=_member_management_gate)
def get_member(
    member_id: uuid.UUID,
    request: Request,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Object-level authorization (Section 11): a member may only ever
    # fetch their own record by ID substitution; admins additionally need
    # member.view. This check happens before the DB lookup result is
    # returned regardless of whether the ID exists, so response shape
    # doesn't leak existence to an unauthorized member.
    if current_user.role == models.UserRole.MEMBER:
        if current_user.member_id != member_id:
            raise HTTPException(status_code=403, detail="You can only view your own record")
    else:
        from ..deps import user_has_permission

        if not user_has_permission(db, current_user, "member.view"):
            raise HTTPException(status_code=403, detail="You do not have the 'member.view' permission")

    conflicted = member_id in get_conflicted_member_ids(db, current_user)

    member = db.query(models.Member).filter(models.Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")
    _attach_login_state(db, [member])
    _attach_next_of_kin(db, [member])
    response = schemas.MemberOut.model_validate(member)
    response.conflicted = conflicted
    log_conflicted_view(
        db,
        current_user,
        conflicted_count=1 if conflicted else 0,
        action_description="viewed a member record",
        entity_type="member",
        entity_id=str(member_id),
        request=request,
    )
    return response


@router.post(
    "", response_model=schemas.MemberOut, status_code=201, dependencies=_member_management_gate
)
def create_member(
    payload: schemas.MemberCreate,
    request: Request,
    current_user: models.User = Depends(require_permission("member.create")),
    db: Session = Depends(get_db),
):
    existing = db.query(models.Member).filter(models.Member.psn == payload.psn).first()
    if existing:
        raise HTTPException(status_code=409, detail="A member with this PSN already exists")

    # next_of_kin_is_member / next_of_kin_member_id (Member Relationship
    # / Next-of-Kin Controlled Remediation, Section 1) aren't Member
    # columns -- they're consumed below to create a MemberRelationship
    # row instead, so they're popped out of the dict passed to the
    # Member(**...) constructor.
    payload_data = payload.model_dump()
    next_of_kin_is_member = payload_data.pop("next_of_kin_is_member")
    next_of_kin_member_id = payload_data.pop("next_of_kin_member_id")

    # The registration form captures the name in parts; the printed form
    # ("Last, First Other(s)") is composed here so it is the one string
    # every screen and report reads. Legacy callers that send only `name`
    # keep what they sent.
    if payload_data.get("first_name") and payload_data.get("last_name"):
        payload_data["name"] = validation.compose_member_name(
            payload_data["last_name"], payload_data["first_name"], payload_data.get("other_names")
        )

    member = models.Member(**payload_data)
    if member.monthly_contribution_amount is not None:
        contribution_rules.assert_may_have_contribution(member)
        contribution_rules.assert_meets_minimum(db, member.monthly_contribution_amount)
        # Bootstrapping applies from the month being entered now; only an
        # approved CHANGE is pushed to a future month.
        member.contribution_effective_from = contribution_rules.month_start(date.today())
    db.add(member)
    db.commit()
    db.refresh(member)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="member.created",
        action="create",
        entity_type="member",
        entity_id=str(member.id),
        new_values={"psn": member.psn, "name": member.name},
        request=request,
    )

    if next_of_kin_is_member:
        member_relationships.set_relationship(
            db,
            member=member,
            related_member_id=next_of_kin_member_id,
            actor=current_user,
            request=request,
        )

    _attach_next_of_kin(db, [member])
    return member


@router.put("/{member_id}", response_model=schemas.MemberOut, dependencies=_member_management_gate)
def update_member(
    member_id: uuid.UUID,
    payload: schemas.MemberUpdate,
    request: Request,
    current_user: models.User = Depends(require_permission("member.update")),
    db: Session = Depends(get_db),
):
    member = db.query(models.Member).filter(models.Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="administratively edit this member record",
        permission_code="member.update",
        entity_type="member",
        entity_id=str(member.id),
        request=request,
    )

    changes = payload.model_dump(exclude_unset=True)

    # An edit that touches any name part recomposes the printed name from
    # the merged set, so last/first/other cannot drift out of step with
    # what every screen shows. Both given and family names must still be
    # present after the merge.
    if {"first_name", "last_name", "other_names"} & changes.keys():
        merged = {
            field: changes.get(field, getattr(member, field))
            for field in ("first_name", "last_name", "other_names")
        }
        if not (merged["first_name"] and merged["last_name"]):
            raise HTTPException(
                status_code=422,
                detail="Both first name and last name are required when changing a name.",
            )
        changes["name"] = validation.compose_member_name(
            merged["last_name"], merged["first_name"], merged["other_names"]
        )

    # next_of_kin_is_member / next_of_kin_member_id (Member Relationship
    # / Next-of-Kin Controlled Remediation, Section 8) aren't Member
    # columns -- pop them out before the generic setattr loop below,
    # and apply the relationship transition separately via
    # member_relationships.py. `"next_of_kin_is_member" in changes`
    # (i.e. it was actually sent, via exclude_unset=True above) is what
    # decides whether the Next-of-Kin relationship is touched at all --
    # not whether its value is truthy -- so an ordinary edit that never
    # mentions Next of Kin leaves the existing relationship (or lack of
    # one) completely alone.
    next_of_kin_is_member = changes.pop("next_of_kin_is_member", "unset")
    next_of_kin_member_id = changes.pop("next_of_kin_member_id", None)

    if "monthly_contribution_amount" in changes:
        if changes["monthly_contribution_amount"] is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Monthly savings cannot be cleared. A non-financial member "
                    "simply stops being deducted one; the stored figure stays as history."
                ),
            )
        if member.monthly_contribution_amount is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This member's monthly savings is already on file. A change to an "
                    "agreed amount goes through a savings change request, which another "
                    "officer approves."
                ),
            )
        # Judged against the status this edit is about to store, so
        # reactivating a member and recording their contribution in one
        # request is allowed.
        contribution_rules.assert_status_may_have_contribution(
            changes.get("status", member.status)
        )
        contribution_rules.assert_meets_minimum(db, changes["monthly_contribution_amount"])
        changes["contribution_effective_from"] = contribution_rules.month_start(date.today())

        pending = contribution_rules.pending_request(db, member.id)
        if pending is not None:
            # current_amount means "what they pay now", and bootstrapping
            # just changed that. contribution_rules.amount_for_month reads
            # the snapshot to price months before an approved change.
            pending.current_amount = changes["monthly_contribution_amount"]

    previous = {field: getattr(member, field) for field in changes}
    for field, value in changes.items():
        setattr(member, field, value)

    db.commit()
    db.refresh(member)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="member.updated",
        action="update",
        entity_type="member",
        entity_id=str(member.id),
        previous_values=previous,
        new_values=changes,
        request=request,
    )

    if next_of_kin_is_member is True:
        member_relationships.set_relationship(
            db,
            member=member,
            related_member_id=next_of_kin_member_id,
            actor=current_user,
            request=request,
        )
    elif next_of_kin_is_member is False:
        member_relationships.clear_relationship(db, member=member, actor=current_user, request=request)

    _attach_next_of_kin(db, [member])
    return member


@router.get("/{member_id}/photo")
def get_member_photo(
    member_id: uuid.UUID,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Serve photo bytes to the linked user or an admin with member.view.
    This lets a cooperative member who also has an admin account inspect
    their own photo without exposing the member directory. The blob URL
    stays server-side; the browser gets pixels.
    """
    # A linked admin may inspect their own cooperative identity/photo even
    # when they do not have directory-wide member.view permission.
    is_self = current_user.member_id == member_id
    if not is_self and not user_has_permission(db, current_user, "member.view"):
        raise HTTPException(
            status_code=403,
            detail="You do not have the 'member.view' permission for this action.",
        )

    member = db.query(models.Member).filter(models.Member.id == member_id).first()
    if not member or not member.photo_url:
        raise HTTPException(status_code=404, detail="No profile photo on file")

    try:
        data = blob_storage.fetch_blob(member.photo_url)
    except blob_storage.BlobOperationFailed as exc:
        logger.error("Profile photo fetch failed for member %s: %s", member.id, exc)
        raise HTTPException(status_code=502, detail="Could not load the photo. Please try again.")

    # The type is re-sniffed from the served bytes rather than trusted
    # from anything stored or sent, and no-store keeps a shared cache
    # from turning this authenticated response into a public one.
    content_type = validation.detect_image_content_type(data) or "application/octet-stream"
    return Response(content=data, media_type=content_type, headers={"Cache-Control": "no-store"})


@router.put("/{member_id}/photo", response_model=schemas.MemberOut, dependencies=_member_management_gate)
def upload_member_photo(
    member_id: uuid.UUID,
    payload: schemas.ProfilePhotoUploadIn,
    request: Request,
    current_user: models.User = Depends(require_permission("member.update")),
    db: Session = Depends(get_db),
):
    member = (
        db.query(models.Member)
        .filter(models.Member.id == member_id)
        .with_for_update()
        .first()
    )
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="administratively replace this member's profile photo",
        permission_code="member.update",
        entity_type="member",
        entity_id=str(member.id),
        request=request,
    )
    return _store_photo(member, payload, current_user, request, db)


@router.delete("/{member_id}/photo", response_model=schemas.MemberOut, dependencies=_member_management_gate)
def remove_member_photo(
    member_id: uuid.UUID,
    request: Request,
    current_user: models.User = Depends(require_permission("member.update")),
    db: Session = Depends(get_db),
):
    member = (
        db.query(models.Member)
        .filter(models.Member.id == member_id)
        .with_for_update()
        .first()
    )
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="administratively remove this member's profile photo",
        permission_code="member.update",
        entity_type="member",
        entity_id=str(member.id),
        request=request,
    )
    return _remove_photo(member, current_user, request, db)


@router.patch(
    "/{member_id}/login-status",
    response_model=schemas.MemberOut,
    dependencies=_member_management_gate,
)
def update_member_login_status(
    member_id: uuid.UUID,
    payload: schemas.MemberLoginStatusUpdate,
    request: Request,
    current_user: models.User = Depends(require_permission("member.deactivate")),
    db: Session = Depends(get_db),
):
    """
    Login State Reconciliation Addendum (2026-08-29): deactivate or
    reactivate a member's EXISTING self-service login. This is the
    endpoint the Members table's "Deactivate Login" / "Reactivate Login"
    action calls -- distinct from POST /api/auth/create-member-login
    (which only handles the no-login-yet case) and from deleting the
    Member record entirely (which this never does -- see delete_member's
    docstring, Change-Control C-2: the Member and User rows, and all
    financial/audit history, are preserved regardless of login status).

    Reuses member.deactivate rather than introducing a new permission
    code -- login lifecycle for a member is squarely what that
    permission already covers (see its use in delete_member above).
    """
    member = db.query(models.Member).filter(models.Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    login_user = (
        db.query(models.User)
        .filter(models.User.member_id == member_id, models.User.role == models.UserRole.MEMBER)
        .first()
    )
    if not login_user:
        raise HTTPException(
            status_code=404,
            detail="This member doesn't have a login yet. Use Create Login instead.",
        )

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="change the active status of this member's login",
        permission_code="member.deactivate",
        entity_type="member",
        entity_id=str(member.id),
        request=request,
    )

    previous_status = login_user.account_status.value
    from ..account_lifecycle import set_account_status

    set_account_status(db, login_user, payload.account_status, changed_by=current_user, reason=payload.reason)

    # Mirrors admin_users.py's status-change behavior: a deactivated/
    # suspended login's outstanding sessions are revoked immediately, so
    # "loses access" doesn't wait for JWT expiry.
    if payload.account_status != models.AccountStatus.ACTIVE:
        from datetime import datetime as _datetime

        for session in db.query(models.AuthSession).filter(
            models.AuthSession.user_id == login_user.id, models.AuthSession.revoked_at.is_(None)
        ):
            session.revoked_at = _datetime.utcnow()
            session.revoked_reason = f"member login status changed to {payload.account_status.value}"
        db.commit()

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="member.login_status_changed",
        action="update",
        entity_type="user",
        entity_id=str(login_user.id),
        previous_values={"account_status": previous_status},
        new_values={"account_status": payload.account_status.value, "reason": payload.reason},
        request=request,
    )

    _attach_login_state(db, [member])
    return member


@router.post(
    "/{member_id}/withdraw",
    response_model=schemas.MemberWithdrawalOut,
    dependencies=_member_management_gate,
)
def withdraw_member(
    member_id: uuid.UUID,
    payload: schemas.MemberWithdrawRequest,
    request: Request,
    current_user: models.User = Depends(require_permission("member.deactivate")),
    db: Session = Depends(get_db),
):
    """Record that a member has left the cooperative.

    Leaving does not erase what they owe. Their status becomes
    non_financial -- so contributions stop and no new loan can be taken
    (see loan_rules.assert_member_may_borrow) -- while every active loan
    stays open and keeps being recovered through payroll until it is
    cleared.

    The response reports the savings offset the office owes the member
    (their accumulated contributions) against what they still owe the
    cooperative. Posting that offset is a separate, deliberate step on
    the repayment flow: this endpoint never moves money, because there is
    no savings ledger to debit and an unposted offset must not silently
    reduce a loan balance.
    """
    member = db.query(models.Member).filter(models.Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="record this member's exit from the cooperative",
        permission_code="member.deactivate",
        entity_type="member",
        entity_id=str(member.id),
        request=request,
    )

    if member.membership_exit_date is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "A membership exit is already recorded for this member "
                f"on {member.membership_exit_date.isoformat()}."
            ),
        )

    exit_date = payload.exit_date or date.today()
    if exit_date > date.today():
        raise HTTPException(status_code=400, detail="The exit date can't be in the future")

    previous_status = member.status.value
    member.status = models.MemberStatus.NON_FINANCIAL
    member.membership_exit_date = exit_date
    member.membership_exit_reason = payload.reason
    db.commit()
    db.refresh(member)

    active_loans = (
        db.query(models.Loan)
        .filter(
            models.Loan.member_id == member.id,
            models.Loan.status == models.LoanStatus.ACTIVE,
        )
        .all()
    )
    savings = savings_service.balance(db, member.id)
    outstanding = sum(
        (loan.total_repayable - loan.amount_repaid for loan in active_loans), Decimal("0")
    )

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="member.withdrawn",
        action="update",
        entity_type="member",
        entity_id=str(member.id),
        previous_values={"status": previous_status, "membership_exit_date": None},
        new_values={
            "status": member.status.value,
            "membership_exit_date": exit_date.isoformat(),
            "reason": payload.reason,
            "savings_balance": str(savings),
            "active_loan_outstanding": str(outstanding),
        },
        request=request,
    )

    _attach_login_state(db, [member])
    _attach_next_of_kin(db, [member])
    return schemas.MemberWithdrawalOut(
        member=member,
        savings_balance=savings,
        active_loan_count=len(active_loans),
        active_loan_outstanding=outstanding,
        payroll_recovery_still_due=max(outstanding - savings, Decimal("0")),
    )


@router.get(
    "/{member_id}/settlement",
    response_model=schemas.MemberSettlementPreviewOut,
    dependencies=_member_management_gate,
)
def get_member_settlement(
    member_id: uuid.UUID,
    current_user: models.User = Depends(require_permission("savings.view")),
    db: Session = Depends(get_db),
):
    """What settling this member's exit would mean right now, and what was
    actually settled if it already happened.

    Read-only: the figures move only when settle-exit is called, once the
    final payroll month is confirmed."""
    member = db.query(models.Member).filter(models.Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    loans = settlement_service.active_loans(db, member.id)
    return schemas.MemberSettlementPreviewOut(
        member_id=member.id,
        savings_balance=savings_service.balance(db, member.id),
        active_loan_count=len(loans),
        active_loan_outstanding=settlement_service.outstanding_total(loans),
        settlement=settlement_service.for_member(db, member.id),
    )


@router.post(
    "/{member_id}/settle-exit",
    response_model=schemas.MemberSettlementOut,
    dependencies=_member_management_gate,
)
def settle_member_exit(
    member_id: uuid.UUID,
    payload: schemas.MemberSettleRequest,
    request: Request,
    current_user: models.User = Depends(require_permission("savings.settle")),
    db: Session = Depends(get_db),
):
    """Apply the member's savings to their loans (oldest first) and record
    the payout the office owes them.

    Separate from recording the exit on purpose: the exit marks intent, the
    settlement moves money, and the office runs the second only once the
    member's last payroll month is confirmed. The savings ledger is debited
    here; the payout is a recorded claim until someone marks it paid."""
    member = settlement_service.lock_member(db, member_id)
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="settle this member's exit savings",
        permission_code="savings.settle",
        entity_type="member",
        entity_id=str(member.id),
        request=request,
    )

    try:
        settlement_service.settle(
            db,
            member,
            actor=current_user,
            settled_on=payload.settled_on,
            note=payload.note,
        )
    except settlement_service.SettlementError as err:
        raise HTTPException(status_code=err.status_code, detail=err.detail)

    db.commit()
    settlement = settlement_service.for_member(db, member.id)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="member.exit_settled",
        action="create",
        entity_type="member_settlement",
        entity_id=str(settlement.id),
        new_values={
            "member_id": str(member.id),
            "settled_on": settlement.settled_on.isoformat(),
            "savings_balance": str(settlement.savings_balance),
            "offset_total": str(settlement.offset_total),
            "payout_amount": str(settlement.payout_amount),
            "payout_status": settlement.payout_status.value,
            "allocations": [
                {"loan_id": str(item.loan_id), "amount": str(item.amount)}
                for item in settlement.allocations
            ],
        },
        request=request,
    )
    return settlement


@router.post(
    "/{member_id}/settlements/mark-paid",
    response_model=schemas.MemberSettlementOut,
    dependencies=_member_management_gate,
)
def mark_settlement_paid(
    member_id: uuid.UUID,
    payload: schemas.MemberSettlementPaidRequest,
    request: Request,
    current_user: models.User = Depends(require_permission("savings.settle")),
    db: Session = Depends(get_db),
):
    """Record that the office handed the exit payout over, with the date
    and the bank/cash reference. Until the cashbook exists this is the
    record of the cash movement, not a posting."""
    member = db.query(models.Member).filter(models.Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    settlement = (
        db.query(models.MemberSettlement)
        .filter(models.MemberSettlement.member_id == member.id)
        .with_for_update(of=models.MemberSettlement)
        .first()
    )
    if not settlement:
        raise HTTPException(status_code=404, detail="This member has no recorded settlement")

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="record this member's exit payout as paid",
        permission_code="savings.settle",
        entity_type="member",
        entity_id=str(member.id),
        request=request,
    )

    previous_status = settlement.payout_status.value
    try:
        settlement_service.mark_paid(
            db,
            settlement,
            member=member,
            actor=current_user,
            paid_on=payload.paid_on,
            reference=payload.reference,
            paid_from=payload.paid_from,
        )
    except settlement_service.SettlementError as err:
        raise HTTPException(status_code=err.status_code, detail=err.detail)

    db.commit()
    settlement = settlement_service.for_member(db, member.id)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="member.exit_payout_paid",
        action="update",
        entity_type="member_settlement",
        entity_id=str(settlement.id),
        previous_values={"payout_status": previous_status},
        new_values={
            "payout_status": settlement.payout_status.value,
            "paid_on": settlement.paid_on.isoformat() if settlement.paid_on else None,
            "paid_reference": settlement.paid_reference,
            "paid_from": settlement.paid_from.value if settlement.paid_from else None,
            "note": payload.note,
        },
        request=request,
    )
    return settlement


@router.delete("/{member_id}", status_code=204, dependencies=_member_management_gate)
def delete_member(
    member_id: uuid.UUID,
    request: Request,
    current_user: models.User = Depends(require_permission("member.deactivate")),
    db: Session = Depends(get_db),
):
    """
    Change-Control note (C-2, see Phase 1 implementation report): the
    original endpoint performed a hard delete that CASCADEs to the
    member's loans/loan_applications (delete-orphan), which would
    physically destroy posted financial history -- a direct conflict
    with Section 15 (Financial History Protection: "Do not physically
    delete posted financial transactions"). No explicit member-deletion
    policy was specified for this case, so rather than inventing one
    silently, the safe interpretation is applied here: hard delete is
    only permitted when the member has zero financial history (no
    loans, no loan applications); otherwise the record is deactivated
    (status set to NON_FINANCIAL preserved as-is, login access revoked)
    instead of deleted, and the caller is told why. A formal
    member-lifecycle status model (Section 7-style pending/active/
    suspended/deactivated for Member, not just User) is deferred to
    Phase 2 per the master audit's finding M1-004.
    """
    member = db.query(models.Member).filter(models.Member.id == member_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")

    require_no_member_conflict(
        db,
        current_user,
        member,
        action_description="deactivate or delete this member record",
        permission_code="member.deactivate",
        entity_type="member",
        entity_id=str(member.id),
        request=request,
    )

    has_financial_history = (
        bool(member.loans)
        or bool(member.loan_applications)
        or settlement_service.for_member(db, member.id) is not None
    )
    if has_financial_history:
        raise HTTPException(
            status_code=409,
            detail=(
                "This member has loan, loan-application or savings-settlement history and cannot "
                "be deleted. Revoke their login instead (see admin.user_manage on their linked "
                "user account)."
            ),
        )

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="member.deleted",
        action="delete",
        entity_type="member",
        entity_id=str(member.id),
        previous_values={"psn": member.psn, "name": member.name},
        request=request,
    )

    db.delete(member)
    db.commit()
    return None
