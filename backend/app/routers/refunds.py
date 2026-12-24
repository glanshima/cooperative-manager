"""Refund Phase 2 staff API — source reconciliation and claim foundation."""
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import audit_service, cashbook, models, refund_models as rm, savings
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
    if amount > available:
        raise HTTPException(409, "Requested amount exceeds remaining capacity after existing reservations.")

    config = _active_configuration(db)
    if config is None:
        raise HTTPException(409, "No active cooperative refund configuration exists; configuration must be established before claims can be initiated.")
    if config.is_provisional and config.environment != "development":
        raise HTTPException(409, "Provisional refund configuration is restricted to development.")
    case = rm.RefundCase(
        member_id=group.member_id, capacity_id=capacity.id,
        revision_source_id=revision_source.id, configuration_version_id=config.id,
        requested_amount=amount,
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
    capacity.protected_hold = service.money(capacity.protected_hold) + amount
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


class DecisionPayload(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    reason: str = Field(min_length=3, max_length=2000)


class TransferPreparePayload(BaseModel):
    reservation_id: uuid.UUID
    amount: Decimal = Field(gt=0)
    idempotency_key: str = Field(min_length=12, max_length=128)
    destination_snapshot: dict


class TransferOutcomePayload(BaseModel):
    outcome: str = Field(pattern="^(success|failure|outcome_unknown)$")
    provider_reference: Optional[str] = None
    evidence_reference: str = Field(min_length=3, max_length=2000)
    reason: str = Field(min_length=3, max_length=2000)


class RecoveryCreatePayload(BaseModel):
    settlement_id: uuid.UUID
    authorized_amount: Decimal = Field(gt=0)
    reason: str = Field(min_length=3, max_length=2000)


class RecoveryReceiptPayload(BaseModel):
    amount: Decimal = Field(gt=0)
    evidence_reference: str = Field(min_length=3, max_length=2000)


DEFAULT_REFUND_CONFIGURATION = {
    "U01": {"historical_eligibility_months": 24, "out_of_window": "manual_review", "automatic_forfeiture": False},
    "U02": {"allocation_order": ["oldest_unpaid_obligation", "current"], "requires_exact_snapshot": True},
    "U03": {"maker_checker_approver": True, "self_approval": False, "two_approver_threshold": "100000.00", "one_approver_at_or_below": 1, "two_approvers_above": 2},
    "U04": {"reminders_days": [7, 14], "escalation_first_days": 30, "repeat_escalation_days": 30, "automatic_expiry": False},
    "U05": {"evidence_retention_years_after_closure": 7, "automatic_deletion": False},
    "U06": {"default_destination": "registered_member_bank_account", "alternate_requires_verification": True},
    "U07": {"mandatory": ["in_app"], "optional": ["email", "sms"]},
    "U08": {"chart_of_accounts": "development_fixture_only", "missing_mapping_blocks_posting": True},
    "U09": {"max_unresolved_external_attempts": 1, "automatic_retry": False, "unknown_outcome_blocks_new_attempt": True},
    "U10": {"infrastructure": "existing"},
    "U11": {"loan_allocation_requires_exact_principal_interest_snapshot": True, "unknown_split": "manual_review"},
    "U12": {"project_approver": "sole_project_approver", "synthetic_development_actors_only": True},
    "U13": {"tests_environment": "development_or_test_only", "production_migration": False},
}


def _active_configuration(db):
    return (db.query(rm.RefundConfigurationVersion)
            .filter(rm.RefundConfigurationVersion.status == "active")
            .order_by(rm.RefundConfigurationVersion.version.desc()).first())


@router.post("/configuration/provisional", status_code=201)
def create_provisional_configuration(
    reason: str = "Approved provisional development configuration",
    current_user: models.User = Depends(require_permission("admin.settings_manage")),
    db: Session = Depends(get_db),
):
    import os
    environment = os.getenv("APP_ENV", "development").lower()
    if environment in {"production", "prod"}:
        raise HTTPException(403, "Provisional refund configuration cannot be created in production.")
    latest = db.query(rm.RefundConfigurationVersion).order_by(rm.RefundConfigurationVersion.version.desc()).first()
    version = (latest.version + 1) if latest else 1
    row = rm.RefundConfigurationVersion(
        version=version, configuration=DEFAULT_REFUND_CONFIGURATION,
        is_provisional=True, environment="development", status="active",
        reason=reason, created_by_user_id=current_user.id, approved_by_user_id=current_user.id,
        activated_at=datetime.utcnow(),
    )
    db.add(row)
    db.flush()
    db.add(rm.RefundConfigurationEvent(
        configuration_version_id=row.id, prior_status=None, new_status="active",
        actor_user_id=current_user.id, reason=reason,
    ))
    db.commit()
    return {"id": str(row.id), "version": row.version, "status": row.status,
            "is_provisional": row.is_provisional, "configuration": row.configuration}


@router.post("/{case_id}/verify")
def verify_refund_case(
    case_id: uuid.UUID, payload: DecisionPayload, request: Request,
    current_user: models.User = Depends(require_permission("refund.verify")),
    db: Session = Depends(get_db),
):
    case = db.query(rm.RefundCase).filter(rm.RefundCase.id == case_id).with_for_update().first()
    if case is None:
        raise HTTPException(404, "Refund case not found")
    if case.created_by_user_id == current_user.id:
        raise HTTPException(409, "The maker cannot verify their own refund case.")
    if case.status != rm.RefundCaseStatus.DRAFT.value:
        raise HTTPException(409, "Only draft refund cases can be verified.")
    require_no_member_conflict(db, current_user, case.member_id, action_description="verify a refund case",
                               permission_code="refund.verify", entity_type="refund_case",
                               entity_id=str(case.id), request=request)
    if payload.decision == "rejected":
        case.status = rm.RefundCaseStatus.REJECTED.value
    else:
        case.status = rm.RefundCaseStatus.VERIFIED.value
        case.verified_by_user_id = current_user.id
        case.verified_at = datetime.utcnow()
    db.add(rm.RefundApprovalDecision(case_id=case.id, decision_stage="verification",
                                     decision=payload.decision, approver_user_id=current_user.id,
                                     amount_snapshot=case.requested_amount,
                                     configuration_version_id=case.configuration_version_id,
                                     reason=payload.reason))
    service.append_event(db, "refund_case", case.id, "refund.case.verification_decided",
                         current_user.id, payload.reason, {"decision": payload.decision})
    db.commit()
    return {"id": str(case.id), "status": case.status}


@router.post("/{case_id}/approve")
def approve_refund_case(
    case_id: uuid.UUID, payload: DecisionPayload, request: Request,
    current_user: models.User = Depends(require_permission("refund.approve")),
    db: Session = Depends(get_db),
):
    case = db.query(rm.RefundCase).filter(rm.RefundCase.id == case_id).with_for_update().first()
    if case is None:
        raise HTTPException(404, "Refund case not found")
    if case.status != rm.RefundCaseStatus.VERIFIED.value:
        raise HTTPException(409, "A verified case is required before approval.")
    if current_user.id in {case.created_by_user_id, case.verified_by_user_id}:
        raise HTTPException(409, "Maker and checker cannot approve the same case.")
    config = db.query(rm.RefundConfigurationVersion).filter(
        rm.RefundConfigurationVersion.id == case.configuration_version_id
    ).first() if case.configuration_version_id else _active_configuration(db)
    if config is None or config.is_provisional is False and config.status != "active":
        raise HTTPException(409, "No valid pinned refund configuration; manual review required.")
    threshold = Decimal(config.configuration.get("U03", {}).get("two_approver_threshold", "100000.00"))
    required = 1 if service.money(case.requested_amount) <= threshold else 2
    decisions = db.query(rm.RefundApprovalDecision).filter(
        rm.RefundApprovalDecision.case_id == case.id,
        rm.RefundApprovalDecision.decision_stage == "approval",
        rm.RefundApprovalDecision.decision == "approved",
    ).all()
    if any(x.approver_user_id == current_user.id for x in decisions):
        raise HTTPException(409, "An approver may record only one approval for this case.")
    if payload.decision == "rejected":
        db.add(rm.RefundApprovalDecision(case_id=case.id, decision_stage="approval",
                                         decision="rejected", approver_user_id=current_user.id,
                                         amount_snapshot=case.requested_amount,
                                         configuration_version_id=config.id, reason=payload.reason))
        case.status = rm.RefundCaseStatus.REJECTED.value
    else:
        db.add(rm.RefundApprovalDecision(case_id=case.id, decision_stage="approval",
                                         decision="approved", approver_user_id=current_user.id,
                                         amount_snapshot=case.requested_amount,
                                         configuration_version_id=config.id, reason=payload.reason))
        db.flush()
        if len(decisions) + 1 >= required:
            case.status = rm.RefundCaseStatus.APPROVED.value
            case.approved_amount = case.requested_amount
            case.approved_at = datetime.utcnow()
            case.approved_by_user_id = current_user.id
    service.append_event(db, "refund_case", case.id, "refund.case.approval_decided",
                         current_user.id, payload.reason, {"required_approvers": required})
    db.commit()
    return {"id": str(case.id), "status": case.status, "required_approvers": required,
            "recorded_approvals": len(decisions) + (1 if payload.decision == "approved" else 0)}


@router.post("/{case_id}/transfers", status_code=201)
def prepare_refund_transfer(
    case_id: uuid.UUID, payload: TransferPreparePayload, request: Request,
    current_user: models.User = Depends(require_permission("refund.transfer_prepare")),
    db: Session = Depends(get_db),
):
    case = db.query(rm.RefundCase).filter(rm.RefundCase.id == case_id).with_for_update().first()
    if case is None:
        raise HTTPException(404, "Refund case not found")
    if case.status != rm.RefundCaseStatus.APPROVED.value:
        raise HTTPException(409, "Only an approved refund case can have a transfer prepared.")
    existing = db.query(rm.RefundTransferAttempt).filter(
        rm.RefundTransferAttempt.idempotency_key == payload.idempotency_key
    ).first()
    if existing:
        if existing.case_id != case.id or service.money(existing.amount) != service.money(payload.amount):
            raise HTTPException(409, "Idempotency key was already used for a different transfer.")
        return {"id": str(existing.id), "state": existing.state, "idempotent_replay": True}
    unresolved = db.query(rm.RefundTransferAttempt).filter(
        rm.RefundTransferAttempt.case_id == case.id,
        rm.RefundTransferAttempt.state.in_(["prepared", "initiated", "outcome_unknown"]),
    ).first()
    if unresolved:
        raise HTTPException(409, "An unresolved transfer attempt blocks another attempt.")
    reservation = db.query(rm.RefundReservation).filter(
        rm.RefundReservation.id == payload.reservation_id,
        rm.RefundReservation.case_id == case.id,
    ).with_for_update().first()
    if reservation is None or reservation.state != rm.RefundReservationState.ACTIVE.value:
        raise HTTPException(409, "An active reservation linked to this case is required.")
    amount = service.money(payload.amount)
    if amount > service.money(case.approved_amount) or amount > service.money(reservation.amount):
        raise HTTPException(409, "Transfer amount exceeds approved or reserved amount.")
    attempt = rm.RefundTransferAttempt(
        case_id=case.id, reservation_id=reservation.id, amount=amount,
        destination_snapshot=payload.destination_snapshot, idempotency_key=payload.idempotency_key,
        created_by_user_id=current_user.id, state=rm.RefundTransferState.PREPARED.value,
    )
    db.add(attempt)
    db.flush()
    db.add(rm.RefundTransferEvent(transfer_attempt_id=attempt.id, prior_state=None,
                                  new_state=attempt.state, actor_user_id=current_user.id,
                                  reason="Transfer prepared"))
    db.commit()
    return {"id": str(attempt.id), "state": attempt.state}


@router.post("/transfers/{attempt_id}/initiate")
def initiate_refund_transfer(
    attempt_id: uuid.UUID, reason: str = "External transfer initiation recorded",
    current_user: models.User = Depends(require_permission("refund.transfer_initiate")),
    db: Session = Depends(get_db),
):
    attempt = db.query(rm.RefundTransferAttempt).filter(
        rm.RefundTransferAttempt.id == attempt_id
    ).with_for_update().first()
    if attempt is None:
        raise HTTPException(404, "Transfer attempt not found")
    if attempt.state != rm.RefundTransferState.PREPARED.value:
        raise HTTPException(409, "Only a prepared attempt can be initiated.")
    prior = attempt.state
    attempt.state = rm.RefundTransferState.INITIATED.value
    attempt.initiated_at = datetime.utcnow()
    db.add(rm.RefundTransferEvent(transfer_attempt_id=attempt.id, prior_state=prior,
                                  new_state=attempt.state, actor_user_id=current_user.id, reason=reason))
    db.commit()
    return {"id": str(attempt.id), "state": attempt.state}


@router.post("/transfers/{attempt_id}/outcome")
def record_refund_transfer_outcome(
    attempt_id: uuid.UUID, payload: TransferOutcomePayload,
    current_user: models.User = Depends(require_permission("refund.transfer_reconcile")),
    db: Session = Depends(get_db),
):
    attempt = db.query(rm.RefundTransferAttempt).filter(
        rm.RefundTransferAttempt.id == attempt_id
    ).with_for_update().first()
    if attempt is None:
        raise HTTPException(404, "Transfer attempt not found")
    if attempt.state not in {"initiated", "outcome_unknown"}:
        raise HTTPException(409, "Only initiated or unknown attempts can be reconciled.")
    prior = attempt.state
    attempt.state = payload.outcome
    attempt.provider_reference = payload.provider_reference
    attempt.outcome_evidence = payload.evidence_reference + " | " + payload.reason
    attempt.resolved_at = datetime.utcnow() if payload.outcome != "outcome_unknown" else None
    db.add(rm.RefundTransferEvent(transfer_attempt_id=attempt.id, prior_state=prior,
                                  new_state=attempt.state, actor_user_id=current_user.id,
                                  reason=payload.reason, evidence_reference=payload.evidence_reference))
    if payload.outcome == "success":
        case = db.query(rm.RefundCase).filter(rm.RefundCase.id == attempt.case_id).with_for_update().first()
        settlement = rm.RefundSettlement(case_id=attempt.case_id, transfer_attempt_id=attempt.id,
                                          amount=attempt.amount, posting_state=rm.RefundPostingState.PENDING.value)
        db.add(settlement)
        db.flush()
        capacity = db.query(rm.RefundSourceCapacity).filter(
            rm.RefundSourceCapacity.id == case.capacity_id
        ).with_for_update().first()
        revision_source = db.query(rm.RefundRevisionSource).filter(
            rm.RefundRevisionSource.id == case.revision_source_id
        ).with_for_update().first()
        snapshot = dict(revision_source.allocation_snapshot or {})
        payroll_line_id = capacity.payroll_line_id
        loan_repayment_id = capacity.loan_repayment_id
        principal = interest = other = Decimal("0.00")
        source_facts = service.resolve_source(db, capacity.source_kind,
                                               payroll_line_id or loan_repayment_id)
        if capacity.source_kind == rm.RefundSourceKind.LOAN_REPAYMENT.value:
            if not {"principal_amount", "interest_amount", "snapshot_reference"}.issubset(snapshot):
                case.status = rm.RefundCaseStatus.MANUAL_REVIEW.value
                capacity.blocked = True
                capacity.block_reason = "Exact loan principal/interest allocation snapshot unavailable at settlement."
                raise HTTPException(409, capacity.block_reason)
            principal = service.money(snapshot["principal_amount"])
            interest = service.money(snapshot["interest_amount"])
            total = principal + interest
            if total != service.money(capacity.source_amount) or service.money(attempt.amount) != total:
                raise HTTPException(409, "Partial loan settlement requires an exact independently approved allocation; manual review required.")
        elif source_facts["category"] == "other":
            other = service.money(attempt.amount)
        allocation = rm.RefundSettlementAllocation(
            settlement_id=settlement.id, payroll_line_id=payroll_line_id,
            loan_repayment_id=loan_repayment_id, amount=attempt.amount,
            principal_amount=principal, interest_amount=interest, other_amount=other,
            allocation_snapshot=snapshot,
            source_snapshot={"kind": capacity.source_kind, "source_id": str(payroll_line_id or loan_repayment_id),
                             "category": source_facts["category"], "source_amount": str(capacity.source_amount),
                             "member_id": str(capacity.member_id), "loan_id": str(source_facts["loan_id"]) if source_facts["loan_id"] else None},
            created_by_user_id=current_user.id,
        )
        db.add(allocation)
        capacity.successful_exposure = service.money(capacity.successful_exposure) + service.money(attempt.amount)
        capacity.protected_hold = max(Decimal("0.00"), service.money(capacity.protected_hold) - service.money(attempt.amount))
        capacity.version += 1
    db.commit()
    return {"id": str(attempt.id), "state": attempt.state,
            "accounting_posting": "pending" if payload.outcome == "success" else "not_posted"}


@router.post("/recoveries", status_code=201)
def authorize_refund_recovery(
    payload: RecoveryCreatePayload, request: Request,
    current_user: models.User = Depends(require_permission("refund.recovery")),
    db: Session = Depends(get_db),
):
    settlement = db.query(rm.RefundSettlement).filter(
        rm.RefundSettlement.id == payload.settlement_id
    ).with_for_update().first()
    if settlement is None or settlement.posting_state != rm.RefundPostingState.POSTED.value:
        raise HTTPException(409, "Recovery requires an externally successful refund with accounting posting completed.")
    if payload.authorized_amount > service.money(settlement.amount):
        raise HTTPException(409, "Recovery authorization cannot exceed the posted settlement.")
    recovery = rm.RefundRecovery(settlement_id=settlement.id, authorized_amount=payload.authorized_amount,
                                 reason=payload.reason, created_by_user_id=current_user.id,
                                 authorized_by_user_id=None, status="pending_authorization")
    db.add(recovery)
    db.commit()
    return {"id": str(recovery.id), "status": recovery.status}


@router.post("/recoveries/{recovery_id}/authorize")
def independently_authorize_refund_recovery(
    recovery_id: uuid.UUID, payload: DecisionPayload, request: Request,
    current_user: models.User = Depends(require_permission("refund.recovery_authorize")),
    db: Session = Depends(get_db),
):
    recovery = db.query(rm.RefundRecovery).filter(
        rm.RefundRecovery.id == recovery_id
    ).with_for_update().first()
    if recovery is None:
        raise HTTPException(404, "Recovery case not found")
    if recovery.status != "pending_authorization":
        raise HTTPException(409, "Only pending recovery authorizations can be decided.")
    if recovery.created_by_user_id == current_user.id:
        raise HTTPException(409, "Recovery maker cannot authorize their own recovery.")
    if payload.decision == "rejected":
        recovery.status = "rejected"
    else:
        recovery.status = "authorized"
        recovery.authorized_by_user_id = current_user.id
    service.append_event(db, "refund_recovery", recovery.id, "refund.recovery.authorization_decided",
                         current_user.id, payload.reason, {"decision": payload.decision})
    db.commit()
    audit_service.log_event(db, actor=current_user, event_type="refund.recovery.authorization_decided",
                            action="approve", entity_type="refund_recovery", entity_id=str(recovery.id),
                            reason=payload.reason, request=request)
    return {"id": str(recovery.id), "status": recovery.status}


@router.post("/recoveries/{recovery_id}/receipts", status_code=201)
def report_recovery_receipt(
    recovery_id: uuid.UUID, payload: RecoveryReceiptPayload,
    current_user: models.User = Depends(require_permission("refund.recovery")),
    db: Session = Depends(get_db),
):
    recovery = db.query(rm.RefundRecovery).filter(
        rm.RefundRecovery.id == recovery_id
    ).with_for_update().first()
    if recovery is None:
        raise HTTPException(404, "Recovery authorization not found")
    if recovery.status != "authorized":
        raise HTTPException(409, "Recovery must be independently authorized before receipts are accepted.")
    if payload.amount > service.money(recovery.authorized_amount):
        raise HTTPException(409, "Receipt exceeds authorized recovery amount.")
    receipt = rm.RefundRecoveryReceipt(
        recovery_id=recovery.id, amount=payload.amount, evidence_reference=payload.evidence_reference,
        created_by_user_id=current_user.id, state="reported",
    )
    db.add(receipt)
    db.commit()
    return {"id": str(receipt.id), "state": receipt.state}


@router.post("/recoveries/receipts/{receipt_id}/verify")
def verify_recovery_receipt(
    receipt_id: uuid.UUID, reason: str = "Independent receipt verification",
    current_user: models.User = Depends(require_permission("refund.verify")),
    db: Session = Depends(get_db),
):
    receipt = db.query(rm.RefundRecoveryReceipt).filter(
        rm.RefundRecoveryReceipt.id == receipt_id
    ).with_for_update().first()
    if receipt is None:
        raise HTTPException(404, "Recovery receipt not found")
    if receipt.created_by_user_id == current_user.id:
        raise HTTPException(409, "Receipt maker cannot verify the same receipt.")
    if receipt.state != "reported":
        raise HTTPException(409, "Only reported receipts can be verified.")
    receipt.state = "verified"
    receipt.verified_by_user_id = current_user.id
    db.commit()
    return {"id": str(receipt.id), "state": receipt.state}


@router.post("/recoveries/receipts/{receipt_id}/post")
def post_recovery_receipt(
    receipt_id: uuid.UUID, reason: str = "Verified recovery receipt posted",
    current_user: models.User = Depends(require_permission("accounting.post")),
    db: Session = Depends(get_db),
):
    receipt = db.query(rm.RefundRecoveryReceipt).filter(
        rm.RefundRecoveryReceipt.id == receipt_id
    ).with_for_update().first()
    if receipt is None or receipt.state != "verified":
        raise HTTPException(409, "Only independently verified receipts can be posted.")
    if receipt.verified_by_user_id == current_user.id:
        raise HTTPException(409, "Receipt verifier cannot post the same receipt.")
    recovery = db.query(rm.RefundRecovery).filter(rm.RefundRecovery.id == receipt.recovery_id).with_for_update().first()
    prior_posted = db.query(rm.RefundRecoveryReceipt).filter(
        rm.RefundRecoveryReceipt.recovery_id == recovery.id,
        rm.RefundRecoveryReceipt.state == "posted",
    ).with_for_update().all()
    if sum((service.money(x.amount) for x in prior_posted), Decimal("0.00")) + service.money(receipt.amount) > service.money(recovery.authorized_amount):
        raise HTTPException(409, "Cumulative posted recovery exceeds authorization.")
    posting = rm.RefundRecoveryPosting(receipt_id=receipt.id, amount=receipt.amount,
                                       state="pending", posted_by_user_id=current_user.id)
    db.add(posting)
    receipt.state = "posted"
    receipt.posted_at = datetime.utcnow()
    db.commit()
    return {"receipt_id": str(receipt.id), "posting_id": str(posting.id), "state": "pending",
            "note": "Cashbook linkage requires the configured accounting mapping and must be completed before financial acceptance."}


@router.post("/settlements/{settlement_id}/post")
def post_refund_settlement_accounting(
    settlement_id: uuid.UUID, request: Request,
    current_user: models.User = Depends(require_permission("refund.settle")),
    db: Session = Depends(get_db),
):
    settlement = db.query(rm.RefundSettlement).filter(
        rm.RefundSettlement.id == settlement_id
    ).with_for_update().first()
    if settlement is None:
        raise HTTPException(404, "Refund settlement not found")
    if settlement.posting_state == rm.RefundPostingState.POSTED.value:
        entry = db.query(models.CashbookEntry).filter(
            models.CashbookEntry.id == settlement.cashbook_entry_id
        ).first()
        return {"settlement_id": str(settlement.id), "posting_state": "posted",
                "cashbook_entry_id": str(entry.id) if entry else None, "idempotent_replay": True}
    if settlement.posting_state not in {rm.RefundPostingState.PENDING.value, rm.RefundPostingState.FAILED.value}:
        raise HTTPException(409, "Settlement is not eligible for internal posting.")
    case = db.query(rm.RefundCase).filter(rm.RefundCase.id == settlement.case_id).with_for_update().first()
    if case.status not in {rm.RefundCaseStatus.APPROVED.value, rm.RefundCaseStatus.SETTLED.value}:
        raise HTTPException(409, "Current approved refund case is required.")
    allocation = db.query(rm.RefundSettlementAllocation).filter(
        rm.RefundSettlementAllocation.settlement_id == settlement.id
    ).with_for_update().first()
    if allocation is None:
        raise HTTPException(409, "Exact-source settlement allocation missing; manual review required.")
    try:
        entry = cashbook.post_refund_settlement(db, settlement=settlement, allocation=allocation,
                                               actor_id=current_user.id)
        if entry is None:
            raise cashbook.CashbookError(409, "Cashbook is not open.")
        source = allocation.source_snapshot
        if source.get("category") == "monthly_contribution":
            db.add(models.SavingsEntry(
                member_id=case.member_id, entry_type=models.SavingsEntryType.REFUND_PAYOUT,
                amount=settlement.amount, refund_settlement_id=settlement.id,
                posted_by_user_id=current_user.id,
                note=f"Refund of exact payroll deduction line {allocation.payroll_line_id}",
            ))
        settlement.cashbook_entry_id = entry.id
        settlement.posting_state = rm.RefundPostingState.POSTED.value
        settlement.posted_at = datetime.utcnow()
        case.status = rm.RefundCaseStatus.SETTLED.value
        service.append_event(db, "refund_settlement", settlement.id, "refund.settlement.posted",
                             current_user.id, "Cashbook and source subledger posting completed",
                             {"cashbook_entry_id": str(entry.id), "allocation_id": str(allocation.id)})
        db.commit()
        audit_service.log_event(db, actor=current_user, event_type="refund.settlement.posted",
                                action="post", entity_type="refund_settlement",
                                entity_id=str(settlement.id), request=request,
                                new_values={"cashbook_entry_id": str(entry.id), "amount": str(settlement.amount)})
        return {"settlement_id": str(settlement.id), "posting_state": "posted",
                "cashbook_entry_id": str(entry.id)}
    except cashbook.CashbookError as exc:
        db.rollback()
        settlement = db.query(rm.RefundSettlement).filter(rm.RefundSettlement.id == settlement_id).with_for_update().first()
        settlement.posting_state = rm.RefundPostingState.FAILED.value
        db.commit()
        raise HTTPException(exc.status_code, exc.detail)


@router.post("/recoveries/receipts/{receipt_id}/post-ledger")
def post_verified_recovery_to_cashbook(
    receipt_id: uuid.UUID, request: Request,
    current_user: models.User = Depends(require_permission("refund.recovery_post")),
    db: Session = Depends(get_db),
):
    receipt = db.query(rm.RefundRecoveryReceipt).filter(
        rm.RefundRecoveryReceipt.id == receipt_id
    ).with_for_update().first()
    if receipt is None or receipt.state != "verified":
        raise HTTPException(409, "Only independently verified receipts can be posted.")
    if receipt.verified_by_user_id == current_user.id or receipt.created_by_user_id == current_user.id:
        raise HTTPException(409, "Receipt maker and verifier cannot post the same receipt.")
    posting = db.query(rm.RefundRecoveryPosting).filter(
        rm.RefundRecoveryPosting.receipt_id == receipt.id
    ).with_for_update().first()
    if posting is None:
        posting = rm.RefundRecoveryPosting(receipt_id=receipt.id, amount=receipt.amount,
                                           state="pending", posted_by_user_id=current_user.id)
        db.add(posting)
        db.flush()
    if posting.state == "posted":
        return {"receipt_id": str(receipt.id), "state": "posted",
                "cashbook_entry_id": str(posting.cashbook_entry_id), "idempotent_replay": True}
    try:
        entry = cashbook.post_refund_recovery(db, receipt=receipt, actor_id=current_user.id)
        if entry is None:
            raise cashbook.CashbookError(409, "Cashbook is not open.")
        posting.cashbook_entry_id = entry.id
        posting.state = "posted"
        posting.posted_at = datetime.utcnow()
        receipt.cashbook_entry_id = entry.id
        receipt.posted_at = datetime.utcnow()
        receipt.state = "posted"
        db.commit()
        audit_service.log_event(db, actor=current_user, event_type="refund.recovery_receipt.posted",
                                action="post", entity_type="refund_recovery_receipt",
                                entity_id=str(receipt.id), request=request,
                                new_values={"cashbook_entry_id": str(entry.id), "amount": str(receipt.amount)})
        return {"receipt_id": str(receipt.id), "state": "posted", "cashbook_entry_id": str(entry.id)}
    except cashbook.CashbookError as exc:
        db.rollback()
        raise HTTPException(exc.status_code, exc.detail)
