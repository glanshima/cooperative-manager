"""Refund Phase 2 staff API — source reconciliation and claim foundation."""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import audit_service, models, refund_models as rm
from ..database import get_db
from ..deps import require_permission
from .. import refund_service as service
from ..self_conflict import require_no_member_conflict

router = APIRouter(prefix="/api/refunds", tags=["refunds"])


class ReconciliationCreate(BaseModel):
    source_kind: str
    source_id: uuid.UUID
    reason: str = Field(min_length=3, max_length=2000)


class RevisionCreate(BaseModel):
    eligible_excess: Decimal = Field(ge=0)
    reason: str = Field(min_length=3, max_length=2000)
    evidence_reference: Optional[str] = None
    allocation_snapshot: dict = Field(default_factory=dict)


class ClaimCreate(BaseModel):
    revision_source_id: uuid.UUID
    requested_amount: Decimal = Field(gt=0)
    reason: str = Field(min_length=3, max_length=2000)


def _error(exc):
    raise HTTPException(status_code=exc.status_code, detail=exc.detail)


def _event(db, actor, entity_type, entity_id, event_type, action, reason, request, values=None):
    service.append_event(db, entity_type, entity_id, event_type, actor.id, reason, values)
    db.commit()
    audit_service.log_event(
        db, actor=actor, event_type=event_type, action=action,
        entity_type=entity_type, entity_id=str(entity_id), reason=reason,
        new_values=values, request=request,
    )


@router.post("/reconciliation-groups", status_code=201)
def create_reconciliation_group(
    payload: ReconciliationCreate,
    request: Request,
    current_user: models.User = Depends(require_permission("refund.reconcile")),
    db: Session = Depends(get_db),
):
    try:
        facts = service.resolve_source(db, payload.source_kind, payload.source_id)
        require_no_member_conflict(
            db, current_user, facts["member_id"],
            action_description="reconcile a refund source",
            permission_code="refund.reconcile",
            entity_type="refund_source", entity_id=str(payload.source_id), request=request,
        )
        capacity = service.get_or_create_capacity(db, facts)
        generation = service.active_generation(db, facts["member_id"])
        group = rm.RefundReconciliationGroup(
            member_id=facts["member_id"], source_capacity_id=capacity.id,
            membership_generation_id=generation.id,
            loan_id=facts["loan_id"], scope="loan" if facts["loan_id"] else "member",
            created_by_user_id=current_user.id,
        )
        db.add(group)
        db.flush()
        service.append_event(db, "reconciliation_group", group.id, "refund.reconciliation_group.created",
                             current_user.id, payload.reason, {"capacity_id": str(capacity.id)})
        db.commit()
        return {"id": str(group.id), "capacity_id": str(capacity.id), "member_id": str(group.member_id),
                "membership_generation": generation.generation,
                "source": {"kind": facts["kind"], "source_id": str(facts["id"]),
                           "amount": str(facts["amount"]), "category": facts["category"],
                           "period": facts["period"]}}
    except service.RefundDomainError as exc:
        db.rollback()
        _error(exc)


@router.post("/reconciliation-groups/{group_id}/revisions", status_code=201)
def create_revision(
    group_id: uuid.UUID,
    payload: RevisionCreate,
    request: Request,
    current_user: models.User = Depends(require_permission("refund.reconcile")),
    db: Session = Depends(get_db),
):
    group = db.query(rm.RefundReconciliationGroup).filter(rm.RefundReconciliationGroup.id == group_id).with_for_update().first()
    if group is None:
        raise HTTPException(404, "Reconciliation group not found")
    if group.created_by_user_id != current_user.id:
        # A different officer may continue a group; exact member conflict remains the controlling rule.
        pass
    require_no_member_conflict(
        db, current_user, group.member_id, action_description="revise a refund reconciliation",
        permission_code="refund.reconcile", entity_type="reconciliation_group",
        entity_id=str(group.id), request=request,
    )
    latest = (db.query(rm.RefundReconciliationRevision)
              .filter(rm.RefundReconciliationRevision.group_id == group.id)
              .order_by(rm.RefundReconciliationRevision.revision_number.desc()).first())
    number = latest.revision_number + 1 if latest else 1
    revision = rm.RefundReconciliationRevision(
        group_id=group.id, revision_number=number, state=rm.RefundRevisionState.DRAFT.value,
        created_by_user_id=current_user.id, reason=payload.reason,
        evidence_reference=payload.evidence_reference,
    )
    db.add(revision)
    db.flush()
    # The group must have exactly one source in this initial implementation slice.
    capacity = db.query(rm.RefundSourceCapacity).filter(
        rm.RefundSourceCapacity.id == group.source_capacity_id,
        rm.RefundSourceCapacity.member_id == group.member_id,
    ).with_for_update().first()
    if capacity is None:
        db.rollback()
        raise HTTPException(409, "The exact source capacity linked to this group is missing; manual review required.")
    if payload.eligible_excess > Decimal(capacity.source_amount):
        db.rollback()
        raise HTTPException(422, "Eligible excess cannot exceed the exact source amount.")
    if capacity.source_kind == rm.RefundSourceKind.LOAN_REPAYMENT.value:
        if not {"principal_amount", "interest_amount", "snapshot_reference"}.issubset(payload.allocation_snapshot):
            db.rollback()
            raise HTTPException(409, "Exact historical principal/interest allocation evidence is required; route to manual review.")
        principal = Decimal(str(payload.allocation_snapshot["principal_amount"]))
        interest = Decimal(str(payload.allocation_snapshot["interest_amount"]))
        if principal < 0 or interest < 0 or principal + interest != Decimal(capacity.source_amount):
            db.rollback()
            raise HTTPException(409, "Loan principal/interest allocation is not evidenced exactly; route to manual review.")
    db.add(rm.RefundRevisionSource(
        revision_id=revision.id, capacity_id=capacity.id, eligible_excess=payload.eligible_excess,
        allocation_snapshot=payload.allocation_snapshot, evidence_reference=payload.evidence_reference,
    ))
    group.status = "reconciling"
    service.append_event(db, "reconciliation_revision", revision.id, "refund.reconciliation_revision.created",
                         current_user.id, payload.reason, {"revision_number": number})
    db.commit()
    return {"id": str(revision.id), "revision_number": number, "state": revision.state,
            "capacity_id": str(capacity.id), "eligible_excess": str(payload.eligible_excess)}


@router.post("/reconciliation-revisions/{revision_id}/verify")
def verify_revision(
    revision_id: uuid.UUID,
    request: Request,
    reason: str = "Independent source reconciliation verified",
    current_user: models.User = Depends(require_permission("refund.verify")),
    db: Session = Depends(get_db),
):
    revision = db.query(rm.RefundReconciliationRevision).filter(
        rm.RefundReconciliationRevision.id == revision_id
    ).with_for_update().first()
    if revision is None:
        raise HTTPException(404, "Reconciliation revision not found")
    if revision.created_by_user_id == current_user.id:
        raise HTTPException(409, "The reconciliation creator cannot verify the same revision.")
    if revision.state != rm.RefundRevisionState.DRAFT.value:
        raise HTTPException(409, "Only a draft revision can be verified.")
    group = db.query(rm.RefundReconciliationGroup).filter(
        rm.RefundReconciliationGroup.id == revision.group_id
    ).with_for_update().first()
    require_no_member_conflict(
        db, current_user, group.member_id, action_description="verify a refund reconciliation",
        permission_code="refund.verify", entity_type="reconciliation_group",
        entity_id=str(group.id), request=request,
    )
    rows = db.query(rm.RefundRevisionSource).filter(rm.RefundRevisionSource.revision_id == revision.id).all()
    if not rows:
        raise HTTPException(409, "A revision must contain at least one exact source.")
    for row in rows:
        capacity = db.query(rm.RefundSourceCapacity).filter(
            rm.RefundSourceCapacity.id == row.capacity_id
        ).with_for_update().first()
        if capacity.member_id != group.member_id:
            raise HTTPException(409, "Source/member identity mismatch.")
        capacity.verified_excess = row.eligible_excess
        capacity.blocked = False
        capacity.block_reason = None
        capacity.version += 1
    revision.state = rm.RefundRevisionState.VERIFIED.value
    revision.verified_by_user_id = current_user.id
    revision.verified_at = datetime.utcnow()
    group.status = "verified"
    db.add(rm.RefundEvent(entity_type="reconciliation_revision", entity_id=revision.id,
                          event_type="refund.reconciliation_revision.verified",
                          actor_user_id=current_user.id, reason=reason))
    db.commit()
    audit_service.log_event(db, actor=current_user, event_type="refund.reconciliation_revision.verified",
                            action="verify", entity_type="reconciliation_revision",
                            entity_id=str(revision.id), reason=reason, request=request)
    return {"id": str(revision.id), "state": revision.state, "verified_at": revision.verified_at.isoformat()}


@router.post("", status_code=201)
def create_refund_case(
    payload: ClaimCreate,
    request: Request,
    current_user: models.User = Depends(require_permission("refund.initiate")),
    db: Session = Depends(get_db),
):
    revision_source = db.query(rm.RefundRevisionSource).filter(
        rm.RefundRevisionSource.id == payload.revision_source_id
    ).first()
    if revision_source is None:
        raise HTTPException(404, "Verified reconciliation source not found")
    revision = db.query(rm.RefundReconciliationRevision).filter(
        rm.RefundReconciliationRevision.id == revision_source.revision_id
    ).first()
    if revision is None or revision.state != rm.RefundRevisionState.VERIFIED.value:
        raise HTTPException(409, "Refund claims require a currently verified reconciliation revision.")
    group = db.query(rm.RefundReconciliationGroup).filter(
        rm.RefundReconciliationGroup.id == revision.group_id
    ).first()
    capacity = db.query(rm.RefundSourceCapacity).filter(
        rm.RefundSourceCapacity.id == revision_source.capacity_id
    ).with_for_update().first()
    require_no_member_conflict(
        db, current_user, group.member_id, action_description="initiate a refund claim",
        permission_code="refund.initiate", entity_type="refund_source",
        entity_id=str(capacity.id), request=request,
    )
    try:
        available = service.available_capacity(capacity)
    except service.RefundDomainError as exc:
        _error(exc)
    amount = service.money(payload.requested_amount)
    if amount > available or amount > service.money(revision_source.eligible_excess):
        raise HTTPException(409, "Requested amount exceeds currently available verified source capacity.")
    active = db.query(rm.RefundReservation).filter(
        rm.RefundReservation.capacity_id == capacity.id,
        rm.RefundReservation.state.in_([rm.RefundReservationState.ACTIVE.value, rm.RefundReservationState.SUSPENDED.value]),
    ).with_for_update().all()
    held = sum((service.money(x.amount) for x in active), Decimal("0.00"))
    if amount + held > available:
        raise HTTPException(409, "Concurrent or existing reservations consume this source capacity.")
    case = rm.RefundCase(
        member_id=group.member_id, capacity_id=capacity.id,
        revision_source_id=revision_source.id, requested_amount=amount,
        status=rm.RefundCaseStatus.DRAFT.value, reason=payload.reason,
        created_by_user_id=current_user.id,
    )
    db.add(case)
    db.flush()
    reservation = rm.RefundReservation(
        case_id=case.id, capacity_id=capacity.id, amount=amount,
        created_by_user_id=current_user.id,
    )
    db.add(reservation)
    capacity.protected_hold = held + amount
    capacity.version += 1
    db.add(rm.RefundEvent(entity_type="refund_case", entity_id=case.id,
                          event_type="refund.case.created", actor_user_id=current_user.id,
                          reason=payload.reason, payload={"amount": str(amount)}))
    db.commit()
    audit_service.log_event(db, actor=current_user, event_type="refund.case.created", action="create",
                            entity_type="refund_case", entity_id=str(case.id),
                            new_values={"amount": str(amount), "source_capacity_id": str(capacity.id)},
                            reason=payload.reason, request=request)
    return {"id": str(case.id), "status": case.status, "requested_amount": str(case.requested_amount),
            "reservation_id": str(reservation.id)}


@router.get("")
def list_refund_cases(
    current_user: models.User = Depends(require_permission("refund.view")),
    db: Session = Depends(get_db),
):
    rows = db.query(rm.RefundCase).order_by(rm.RefundCase.created_at.desc()).limit(200).all()
    return [{"id": str(x.id), "member_id": str(x.member_id), "status": x.status,
             "requested_amount": str(x.requested_amount),
             "approved_amount": str(x.approved_amount) if x.approved_amount is not None else None,
             "created_at": x.created_at.isoformat() if x.created_at else None} for x in rows]


@router.get("/{case_id}")
def get_refund_case(
    case_id: uuid.UUID,
    current_user: models.User = Depends(require_permission("refund.view")),
    db: Session = Depends(get_db),
):
    case = db.query(rm.RefundCase).filter(rm.RefundCase.id == case_id).first()
    if case is None:
        raise HTTPException(404, "Refund case not found")
    return {"id": str(case.id), "member_id": str(case.member_id), "capacity_id": str(case.capacity_id),
            "status": case.status, "requested_amount": str(case.requested_amount),
            "approved_amount": str(case.approved_amount) if case.approved_amount is not None else None,
            "reason": case.reason, "created_at": case.created_at.isoformat() if case.created_at else None}
