"""Refund Phase 2 persistence models.

The deployment has one independent PostgreSQL database per cooperative.
Accordingly, refund configuration is deployment/cooperative scoped and
these tables intentionally do not introduce a shared-database tenant key.
"""
import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, ForeignKeyConstraint, Index,
    Integer, Numeric, String, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy import JSON
from .database import Base

JSONType = JSON().with_variant(JSONB, "postgresql")


class RefundSourceKind(str, enum.Enum):
    PAYROLL_LINE = "payroll_line"
    LOAN_REPAYMENT = "loan_repayment"


class RefundRevisionState(str, enum.Enum):
    DRAFT = "draft"
    VERIFIED = "verified"
    SUPERSEDED = "superseded"
    REJECTED = "rejected"


class RefundCaseStatus(str, enum.Enum):
    DRAFT = "draft"
    VERIFIED = "verified"
    APPROVED = "approved"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    CANCELLED = "cancelled"
    SETTLED = "settled"
    MANUAL_REVIEW = "manual_review"


class RefundReservationState(str, enum.Enum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    RELEASED = "released"
    CONSUMED = "consumed"


class RefundTransferState(str, enum.Enum):
    PREPARED = "prepared"
    INITIATED = "initiated"
    SUCCESS = "success"
    FAILURE = "failure"
    OUTCOME_UNKNOWN = "outcome_unknown"
    CANCELLED_BEFORE_INITIATION = "cancelled_before_initiation"
    RECONCILED = "reconciled"


class RefundPostingState(str, enum.Enum):
    NOT_POSTED = "not_posted"
    PENDING = "pending"
    POSTED = "posted"
    FAILED = "failed"


class RefundMembershipGeneration(Base):
    __tablename__ = "refund_membership_generations"
    __table_args__ = (
        UniqueConstraint("member_id", "generation", name="uq_refund_member_generation"),
        UniqueConstraint("id", "member_id", name="uq_refund_generation_id_member"),
        CheckConstraint("generation > 0", name="ck_refund_generation_positive"),
        Index(
            "uq_refund_one_active_generation",
            "member_id",
            unique=True,
            postgresql_where=text("is_active = TRUE"),
        ),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    member_id = Column(UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT"), nullable=False)
    generation = Column(Integer, nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    ended_at = Column(DateTime, nullable=True)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)


class RefundConfigurationVersion(Base):
    __tablename__ = "refund_configuration_versions"
    __table_args__ = (
        UniqueConstraint("version", name="uq_refund_configuration_version"),
        CheckConstraint("version > 0", name="ck_refund_configuration_version_positive"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version = Column(Integer, nullable=False)
    configuration = Column(JSONType, nullable=False)
    is_provisional = Column(Boolean, nullable=False, default=True)
    environment = Column(String(24), nullable=False, default="development")
    status = Column(String(24), nullable=False, default="draft")
    reason = Column(Text, nullable=False)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    approved_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    activated_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundSourceCapacity(Base):
    """One exact typed source row; no name/date/amount matching is permitted."""
    __tablename__ = "refund_source_capacities"
    __table_args__ = (
        CheckConstraint(
            "(source_kind = 'payroll_line' AND payroll_line_id IS NOT NULL AND loan_repayment_id IS NULL) "
            "OR (source_kind = 'loan_repayment' AND loan_repayment_id IS NOT NULL AND payroll_line_id IS NULL)",
            name="ck_refund_source_exact_typed_identity",
        ),
        CheckConstraint("verified_excess >= 0 AND successful_exposure >= 0 AND protected_hold >= 0",
                        name="ck_refund_source_amounts_nonnegative"),
        UniqueConstraint("id", "member_id", name="uq_refund_capacity_id_member"),
        Index("uq_refund_capacity_payroll_line", "payroll_line_id", unique=True,
              postgresql_where=text("payroll_line_id IS NOT NULL")),
        Index("uq_refund_capacity_loan_repayment", "loan_repayment_id", unique=True,
              postgresql_where=text("loan_repayment_id IS NOT NULL")),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_kind = Column(String(24), nullable=False)
    payroll_line_id = Column(UUID(as_uuid=True), ForeignKey("payroll_deduction_lines.id", ondelete="RESTRICT"), nullable=True)
    loan_repayment_id = Column(UUID(as_uuid=True), ForeignKey("loan_repayments.id", ondelete="RESTRICT"), nullable=True)
    member_id = Column(UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT"), nullable=False)
    source_amount = Column(Numeric(14, 2), nullable=False)
    verified_excess = Column(Numeric(14, 2), nullable=False, default=0)
    successful_exposure = Column(Numeric(14, 2), nullable=False, default=0)
    protected_hold = Column(Numeric(14, 2), nullable=False, default=0)
    blocked = Column(Boolean, nullable=False, default=True)
    block_reason = Column(Text, nullable=True)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundReconciliationGroup(Base):
    __tablename__ = "refund_reconciliation_groups"
    __table_args__ = (
        Index("ix_refund_group_member", "member_id"),
        ForeignKeyConstraint(["membership_generation_id", "member_id"], ["refund_membership_generations.id", "refund_membership_generations.member_id"], name="fk_refund_group_generation_member"),
        ForeignKeyConstraint(["source_capacity_id", "member_id"], ["refund_source_capacities.id", "refund_source_capacities.member_id"], name="fk_refund_group_capacity_member"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    member_id = Column(UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT"), nullable=False)
    membership_generation_id = Column(UUID(as_uuid=True), nullable=False)
    source_capacity_id = Column(UUID(as_uuid=True), nullable=False)
    loan_id = Column(UUID(as_uuid=True), ForeignKey("loans.id", ondelete="RESTRICT"), nullable=True)
    scope = Column(String(24), nullable=False)
    status = Column(String(24), nullable=False, default="open")
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundReconciliationRevision(Base):
    __tablename__ = "refund_reconciliation_revisions"
    __table_args__ = (
        UniqueConstraint("group_id", "revision_number", name="uq_refund_reconciliation_revision"),
        CheckConstraint("revision_number > 0", name="ck_refund_revision_number_positive"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    group_id = Column(UUID(as_uuid=True), ForeignKey("refund_reconciliation_groups.id", ondelete="RESTRICT"), nullable=False)
    revision_number = Column(Integer, nullable=False)
    state = Column(String(24), nullable=False, default=RefundRevisionState.DRAFT.value)
    evidence_reference = Column(Text, nullable=True)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    verified_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundRevisionSource(Base):
    __tablename__ = "refund_revision_sources"
    __table_args__ = (
        UniqueConstraint("revision_id", "capacity_id", name="uq_refund_revision_source"),
        UniqueConstraint("id", "capacity_id", name="uq_refund_revision_source_id_capacity"),
        CheckConstraint("eligible_excess >= 0", name="ck_refund_revision_excess_nonnegative"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    revision_id = Column(UUID(as_uuid=True), ForeignKey("refund_reconciliation_revisions.id", ondelete="RESTRICT"), nullable=False)
    capacity_id = Column(UUID(as_uuid=True), ForeignKey("refund_source_capacities.id", ondelete="RESTRICT"), nullable=False)
    eligible_excess = Column(Numeric(14, 2), nullable=False)
    allocation_snapshot = Column(JSONType, nullable=False, default=dict)
    evidence_reference = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundCase(Base):
    __tablename__ = "refund_cases"
    __table_args__ = (
        CheckConstraint("requested_amount > 0", name="ck_refund_case_requested_positive"),
        Index("ix_refund_case_member_status", "member_id", "status"),
        ForeignKeyConstraint(["revision_source_id", "capacity_id"], ["refund_revision_sources.id", "refund_revision_sources.capacity_id"], name="fk_refund_case_revision_source_capacity"),
        ForeignKeyConstraint(["capacity_id", "member_id"], ["refund_source_capacities.id", "refund_source_capacities.member_id"], name="fk_refund_case_capacity_member"),
        UniqueConstraint("id", "capacity_id", name="uq_refund_case_id_capacity"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    member_id = Column(UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT"), nullable=False)
    capacity_id = Column(UUID(as_uuid=True), ForeignKey("refund_source_capacities.id", ondelete="RESTRICT"), nullable=False)
    revision_source_id = Column(UUID(as_uuid=True), nullable=False)
    configuration_version_id = Column(UUID(as_uuid=True), ForeignKey("refund_configuration_versions.id", ondelete="RESTRICT"), nullable=True)
    requested_amount = Column(Numeric(14, 2), nullable=False)
    approved_amount = Column(Numeric(14, 2), nullable=True)
    status = Column(String(24), nullable=False, default=RefundCaseStatus.DRAFT.value)
    reason = Column(Text, nullable=False)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    verified_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    approved_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundReservation(Base):
    __tablename__ = "refund_reservations"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_refund_reservation_amount_positive"),
        UniqueConstraint("id", "case_id", name="uq_refund_reservation_id_case"),
        ForeignKeyConstraint(["case_id", "capacity_id"], ["refund_cases.id", "refund_cases.capacity_id"], name="fk_refund_reservation_case_capacity"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id = Column(UUID(as_uuid=True), ForeignKey("refund_cases.id", ondelete="RESTRICT"), nullable=False)
    capacity_id = Column(UUID(as_uuid=True), ForeignKey("refund_source_capacities.id", ondelete="RESTRICT"), nullable=False)
    parent_reservation_id = Column(UUID(as_uuid=True), ForeignKey("refund_reservations.id", ondelete="RESTRICT"), nullable=True)
    revision_number = Column(Integer, nullable=False, default=1)
    amount = Column(Numeric(14, 2), nullable=False)
    state = Column(String(24), nullable=False, default=RefundReservationState.ACTIVE.value)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundTransferAttempt(Base):
    __tablename__ = "refund_transfer_attempts"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_refund_transfer_idempotency"),
        CheckConstraint("amount > 0", name="ck_refund_transfer_amount_positive"),
        ForeignKeyConstraint(["reservation_id", "case_id"], ["refund_reservations.id", "refund_reservations.case_id"], name="fk_refund_transfer_reservation_case"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id = Column(UUID(as_uuid=True), ForeignKey("refund_cases.id", ondelete="RESTRICT"), nullable=False)
    reservation_id = Column(UUID(as_uuid=True), ForeignKey("refund_reservations.id", ondelete="RESTRICT"), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    destination_snapshot = Column(JSONType, nullable=False)
    state = Column(String(32), nullable=False, default=RefundTransferState.PREPARED.value)
    idempotency_key = Column(String(128), nullable=False)
    provider_reference = Column(String(128), nullable=True)
    outcome_evidence = Column(Text, nullable=True)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    initiated_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundSettlement(Base):
    __tablename__ = "refund_settlements"
    __table_args__ = (
        UniqueConstraint("transfer_attempt_id", name="uq_refund_settlement_attempt"),
        CheckConstraint("amount > 0", name="ck_refund_settlement_amount_positive"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id = Column(UUID(as_uuid=True), ForeignKey("refund_cases.id", ondelete="RESTRICT"), nullable=False)
    transfer_attempt_id = Column(UUID(as_uuid=True), ForeignKey("refund_transfer_attempts.id", ondelete="RESTRICT"), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    posting_state = Column(String(24), nullable=False, default=RefundPostingState.PENDING.value)
    cashbook_entry_id = Column(UUID(as_uuid=True), ForeignKey("cashbook_entries.id", ondelete="RESTRICT"), nullable=True)
    posted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundRecovery(Base):
    __tablename__ = "refund_recoveries"
    __table_args__ = (CheckConstraint("authorized_amount > 0", name="ck_refund_recovery_amount_positive"),)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    settlement_id = Column(UUID(as_uuid=True), ForeignKey("refund_settlements.id", ondelete="RESTRICT"), nullable=False)
    authorized_amount = Column(Numeric(14, 2), nullable=False)
    reason = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default="authorized")
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    authorized_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundRecoveryReceipt(Base):
    __tablename__ = "refund_recovery_receipts"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_refund_recovery_receipt_positive"),)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recovery_id = Column(UUID(as_uuid=True), ForeignKey("refund_recoveries.id", ondelete="RESTRICT"), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    evidence_reference = Column(Text, nullable=False)
    state = Column(String(24), nullable=False, default="reported")
    verified_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    cashbook_entry_id = Column(UUID(as_uuid=True), ForeignKey("cashbook_entries.id", ondelete="RESTRICT"), nullable=True)
    posted_at = Column(DateTime, nullable=True)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundEvent(Base):
    __tablename__ = "refund_events"
    __table_args__ = (Index("ix_refund_events_entity", "entity_type", "entity_id"),)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    entity_type = Column(String(40), nullable=False)
    entity_id = Column(UUID(as_uuid=True), nullable=False)
    event_type = Column(String(80), nullable=False)
    actor_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    reason = Column(Text, nullable=True)
    payload = Column(JSONType, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundApprovalDecision(Base):
    """Immutable approval decision; one row per independent approver/action."""
    __tablename__ = "refund_approval_decisions"
    __table_args__ = (
        UniqueConstraint("case_id", "approver_user_id", "decision_stage", name="uq_refund_case_approver_stage"),
        CheckConstraint("decision IN ('approved', 'rejected')", name="ck_refund_approval_decision"),
        CheckConstraint("decision_stage IN ('verification', 'approval')", name="ck_refund_approval_stage"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    case_id = Column(UUID(as_uuid=True), ForeignKey("refund_cases.id", ondelete="RESTRICT"), nullable=False)
    decision_stage = Column(String(24), nullable=False)
    decision = Column(String(16), nullable=False)
    approver_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    amount_snapshot = Column(Numeric(14, 2), nullable=False)
    configuration_version_id = Column(UUID(as_uuid=True), ForeignKey("refund_configuration_versions.id", ondelete="RESTRICT"), nullable=False)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundTransferEvent(Base):
    """Append-only transfer state history; attempts themselves are never overwritten away."""
    __tablename__ = "refund_transfer_events"
    __table_args__ = (Index("ix_refund_transfer_events_attempt", "transfer_attempt_id", "created_at"),)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    transfer_attempt_id = Column(UUID(as_uuid=True), ForeignKey("refund_transfer_attempts.id", ondelete="RESTRICT"), nullable=False)
    prior_state = Column(String(32), nullable=True)
    new_state = Column(String(32), nullable=False)
    actor_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reason = Column(Text, nullable=False)
    evidence_reference = Column(Text, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundRecoveryAttempt(Base):
    """An immutable, individually evidenced recovery collection attempt."""
    __tablename__ = "refund_recovery_attempts"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_refund_recovery_attempt_amount_positive"),
        UniqueConstraint("idempotency_key", name="uq_refund_recovery_attempt_idempotency"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recovery_id = Column(UUID(as_uuid=True), ForeignKey("refund_recoveries.id", ondelete="RESTRICT"), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    idempotency_key = Column(String(128), nullable=False)
    state = Column(String(24), nullable=False, default="prepared")
    provider_reference = Column(String(128), nullable=True)
    evidence_reference = Column(Text, nullable=True)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundRecoveryPosting(Base):
    """Verified receipt posting/reversal linkage; posting is distinct from receipt reporting."""
    __tablename__ = "refund_recovery_postings"
    __table_args__ = (
        UniqueConstraint("receipt_id", name="uq_refund_recovery_posting_receipt"),
        CheckConstraint("amount > 0", name="ck_refund_recovery_posting_amount_positive"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    receipt_id = Column(UUID(as_uuid=True), ForeignKey("refund_recovery_receipts.id", ondelete="RESTRICT"), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    cashbook_entry_id = Column(UUID(as_uuid=True), ForeignKey("cashbook_entries.id", ondelete="RESTRICT"), nullable=True)
    state = Column(String(24), nullable=False, default="pending")
    posted_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    posted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundReversal(Base):
    """Explicit correction/reversal record; original financial history is retained."""
    __tablename__ = "refund_reversals"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_refund_reversal_amount_positive"),
        UniqueConstraint("original_settlement_id", "reversal_sequence", name="uq_refund_reversal_sequence"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    original_settlement_id = Column(UUID(as_uuid=True), ForeignKey("refund_settlements.id", ondelete="RESTRICT"), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    reversal_sequence = Column(Integer, nullable=False)
    reason = Column(Text, nullable=False)
    cashbook_entry_id = Column(UUID(as_uuid=True), ForeignKey("cashbook_entries.id", ondelete="RESTRICT"), nullable=True)
    state = Column(String(24), nullable=False, default="pending")
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    approved_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundConfigurationEvent(Base):
    """Immutable configuration lifecycle and activation audit."""
    __tablename__ = "refund_configuration_events"
    __table_args__ = (Index("ix_refund_config_events_version", "configuration_version_id", "created_at"),)
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    configuration_version_id = Column(UUID(as_uuid=True), ForeignKey("refund_configuration_versions.id", ondelete="RESTRICT"), nullable=False)
    prior_status = Column(String(24), nullable=True)
    new_status = Column(String(24), nullable=False)
    actor_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reason = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundSettlementAllocation(Base):
    """Exact-source allocation of a successful external refund; immutable."""
    __tablename__ = "refund_settlement_allocations"
    __table_args__ = (
        CheckConstraint(
            "(payroll_line_id IS NOT NULL AND loan_repayment_id IS NULL) OR "
            "(payroll_line_id IS NULL AND loan_repayment_id IS NOT NULL)",
            name="ck_refund_settlement_allocation_exact_source",
        ),
        CheckConstraint("amount > 0 AND principal_amount >= 0 AND interest_amount >= 0 AND other_amount >= 0 AND savings_amount >= 0",
                        name="ck_refund_settlement_allocation_nonnegative"),
        CheckConstraint("amount = principal_amount + interest_amount + other_amount + savings_amount",
                        name="ck_refund_settlement_allocation_balanced"),
        UniqueConstraint("settlement_id", name="uq_refund_settlement_allocation_once"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    settlement_id = Column(UUID(as_uuid=True), ForeignKey("refund_settlements.id", ondelete="RESTRICT"), nullable=False)
    payroll_line_id = Column(UUID(as_uuid=True), ForeignKey("payroll_deduction_lines.id", ondelete="RESTRICT"), nullable=True)
    loan_repayment_id = Column(UUID(as_uuid=True), ForeignKey("loan_repayments.id", ondelete="RESTRICT"), nullable=True)
    amount = Column(Numeric(14, 2), nullable=False)
    principal_amount = Column(Numeric(14, 2), nullable=False, default=0)
    interest_amount = Column(Numeric(14, 2), nullable=False, default=0)
    other_amount = Column(Numeric(14, 2), nullable=False, default=0)
    savings_amount = Column(Numeric(14, 2), nullable=False, default=0)
    allocation_snapshot = Column(JSONType, nullable=False)
    source_snapshot = Column(JSONType, nullable=False)
    created_by_user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class RefundRecoveryAllocation(Base):
    """Recovery receipt allocation to the exact original refund allocation."""
    __tablename__ = "refund_recovery_allocations"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_refund_recovery_allocation_positive"),
        UniqueConstraint("receipt_id", "settlement_allocation_id", name="uq_refund_recovery_allocation_target"),
    )
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    receipt_id = Column(UUID(as_uuid=True), ForeignKey("refund_recovery_receipts.id", ondelete="RESTRICT"), nullable=False)
    settlement_allocation_id = Column(UUID(as_uuid=True), ForeignKey("refund_settlement_allocations.id", ondelete="RESTRICT"), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
