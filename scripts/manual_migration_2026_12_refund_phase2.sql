-- MACT Refund Phase 2 schema. Additive PostgreSQL migration.
-- Apply only to a disposable development/test database during this phase.
-- No production database is targeted or migrated by this change.

CREATE TABLE IF NOT EXISTS refund_membership_generations (
    id UUID PRIMARY KEY,
    member_id UUID NOT NULL REFERENCES members(id) ON DELETE RESTRICT,
    generation INTEGER NOT NULL CHECK (generation > 0),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    started_at TIMESTAMP NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMP NULL,
    created_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT uq_refund_member_generation UNIQUE (member_id, generation),
    CONSTRAINT uq_refund_generation_id_member UNIQUE (id, member_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_refund_one_active_generation
    ON refund_membership_generations(member_id) WHERE is_active = TRUE;

CREATE TABLE IF NOT EXISTS refund_configuration_versions (
    id UUID PRIMARY KEY,
    version INTEGER NOT NULL UNIQUE CHECK (version > 0),
    configuration JSONB NOT NULL,
    is_provisional BOOLEAN NOT NULL DEFAULT TRUE,
    environment VARCHAR(24) NOT NULL DEFAULT 'development',
    status VARCHAR(24) NOT NULL DEFAULT 'draft',
    reason TEXT NOT NULL,
    created_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    approved_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    activated_at TIMESTAMP NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS refund_source_capacities (
    id UUID PRIMARY KEY,
    source_kind VARCHAR(24) NOT NULL,
    payroll_line_id UUID NULL REFERENCES payroll_deduction_lines(id) ON DELETE RESTRICT,
    loan_repayment_id UUID NULL REFERENCES loan_repayments(id) ON DELETE RESTRICT,
    member_id UUID NOT NULL REFERENCES members(id) ON DELETE RESTRICT,
    source_amount NUMERIC(14,2) NOT NULL,
    verified_excess NUMERIC(14,2) NOT NULL DEFAULT 0,
    successful_exposure NUMERIC(14,2) NOT NULL DEFAULT 0,
    protected_hold NUMERIC(14,2) NOT NULL DEFAULT 0,
    blocked BOOLEAN NOT NULL DEFAULT TRUE,
    block_reason TEXT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_refund_source_exact_typed_identity CHECK (
      (source_kind = 'payroll_line' AND payroll_line_id IS NOT NULL AND loan_repayment_id IS NULL)
      OR (source_kind = 'loan_repayment' AND loan_repayment_id IS NOT NULL AND payroll_line_id IS NULL)
    ),
    CONSTRAINT ck_refund_source_amounts_nonnegative CHECK (
      source_amount >= 0 AND verified_excess >= 0 AND successful_exposure >= 0 AND protected_hold >= 0
    ),
    CONSTRAINT uq_refund_capacity_id_member UNIQUE (id, member_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_refund_capacity_payroll_line
    ON refund_source_capacities(payroll_line_id) WHERE payroll_line_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_refund_capacity_loan_repayment
    ON refund_source_capacities(loan_repayment_id) WHERE loan_repayment_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS refund_reconciliation_groups (
    id UUID PRIMARY KEY,
    member_id UUID NOT NULL REFERENCES members(id) ON DELETE RESTRICT,
    membership_generation_id UUID NOT NULL,
    source_capacity_id UUID NOT NULL,
    loan_id UUID NULL REFERENCES loans(id) ON DELETE RESTRICT,
    scope VARCHAR(24) NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'open',
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_refund_group_generation_member FOREIGN KEY (membership_generation_id, member_id)
      REFERENCES refund_membership_generations(id, member_id) ON DELETE RESTRICT,
    CONSTRAINT fk_refund_group_capacity_member FOREIGN KEY (source_capacity_id, member_id)
      REFERENCES refund_source_capacities(id, member_id) ON DELETE RESTRICT
);
CREATE INDEX IF NOT EXISTS ix_refund_group_member ON refund_reconciliation_groups(member_id);

CREATE TABLE IF NOT EXISTS refund_reconciliation_revisions (
    id UUID PRIMARY KEY,
    group_id UUID NOT NULL REFERENCES refund_reconciliation_groups(id) ON DELETE RESTRICT,
    revision_number INTEGER NOT NULL CHECK (revision_number > 0),
    state VARCHAR(24) NOT NULL DEFAULT 'draft',
    evidence_reference TEXT NULL,
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    verified_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    verified_at TIMESTAMP NULL,
    reason TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_refund_reconciliation_revision UNIQUE (group_id, revision_number)
);

CREATE TABLE IF NOT EXISTS refund_revision_sources (
    id UUID PRIMARY KEY,
    revision_id UUID NOT NULL REFERENCES refund_reconciliation_revisions(id) ON DELETE RESTRICT,
    capacity_id UUID NOT NULL REFERENCES refund_source_capacities(id) ON DELETE RESTRICT,
    eligible_excess NUMERIC(14,2) NOT NULL CHECK (eligible_excess >= 0),
    allocation_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence_reference TEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_refund_revision_source UNIQUE (revision_id, capacity_id),
    CONSTRAINT uq_refund_revision_source_id_capacity UNIQUE (id, capacity_id)
);

CREATE TABLE IF NOT EXISTS refund_cases (
    id UUID PRIMARY KEY,
    member_id UUID NOT NULL REFERENCES members(id) ON DELETE RESTRICT,
    capacity_id UUID NOT NULL REFERENCES refund_source_capacities(id) ON DELETE RESTRICT,
    revision_source_id UUID NOT NULL,
    configuration_version_id UUID NULL REFERENCES refund_configuration_versions(id) ON DELETE RESTRICT,
    requested_amount NUMERIC(14,2) NOT NULL CHECK (requested_amount > 0),
    approved_amount NUMERIC(14,2) NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'draft',
    reason TEXT NOT NULL,
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    verified_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    approved_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    verified_at TIMESTAMP NULL,
    approved_at TIMESTAMP NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_refund_case_revision_source_capacity FOREIGN KEY (revision_source_id, capacity_id)
      REFERENCES refund_revision_sources(id, capacity_id) ON DELETE RESTRICT,
    CONSTRAINT fk_refund_case_capacity_member FOREIGN KEY (capacity_id, member_id)
      REFERENCES refund_source_capacities(id, member_id) ON DELETE RESTRICT,
    CONSTRAINT uq_refund_case_id_capacity UNIQUE (id, capacity_id)
);
CREATE INDEX IF NOT EXISTS ix_refund_case_member_status ON refund_cases(member_id, status);

CREATE TABLE IF NOT EXISTS refund_reservations (
    id UUID PRIMARY KEY,
    case_id UUID NOT NULL REFERENCES refund_cases(id) ON DELETE RESTRICT,
    capacity_id UUID NOT NULL REFERENCES refund_source_capacities(id) ON DELETE RESTRICT,
    parent_reservation_id UUID NULL REFERENCES refund_reservations(id) ON DELETE RESTRICT,
    revision_number INTEGER NOT NULL DEFAULT 1,
    amount NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    state VARCHAR(24) NOT NULL DEFAULT 'active',
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_refund_reservation_id_case UNIQUE (id, case_id),
    CONSTRAINT fk_refund_reservation_case_capacity FOREIGN KEY (case_id, capacity_id)
      REFERENCES refund_cases(id, capacity_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS refund_transfer_attempts (
    id UUID PRIMARY KEY,
    case_id UUID NOT NULL REFERENCES refund_cases(id) ON DELETE RESTRICT,
    reservation_id UUID NOT NULL REFERENCES refund_reservations(id) ON DELETE RESTRICT,
    amount NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    destination_snapshot JSONB NOT NULL,
    state VARCHAR(32) NOT NULL DEFAULT 'prepared',
    idempotency_key VARCHAR(128) NOT NULL UNIQUE,
    provider_reference VARCHAR(128) NULL,
    outcome_evidence TEXT NULL,
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    initiated_at TIMESTAMP NULL,
    resolved_at TIMESTAMP NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_refund_transfer_reservation_case FOREIGN KEY (reservation_id, case_id)
      REFERENCES refund_reservations(id, case_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS refund_settlements (
    id UUID PRIMARY KEY,
    case_id UUID NOT NULL REFERENCES refund_cases(id) ON DELETE RESTRICT,
    transfer_attempt_id UUID NOT NULL UNIQUE REFERENCES refund_transfer_attempts(id) ON DELETE RESTRICT,
    amount NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    posting_state VARCHAR(24) NOT NULL DEFAULT 'pending',
    cashbook_entry_id UUID NULL REFERENCES cashbook_entries(id) ON DELETE RESTRICT,
    posted_at TIMESTAMP NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS refund_recoveries (
    id UUID PRIMARY KEY,
    settlement_id UUID NOT NULL REFERENCES refund_settlements(id) ON DELETE RESTRICT,
    authorized_amount NUMERIC(14,2) NOT NULL CHECK (authorized_amount > 0),
    reason TEXT NOT NULL,
    status VARCHAR(24) NOT NULL DEFAULT 'authorized',
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    authorized_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS refund_recovery_receipts (
    id UUID PRIMARY KEY,
    recovery_id UUID NOT NULL REFERENCES refund_recoveries(id) ON DELETE RESTRICT,
    amount NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    evidence_reference TEXT NOT NULL,
    state VARCHAR(24) NOT NULL DEFAULT 'reported',
    verified_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    cashbook_entry_id UUID NULL REFERENCES cashbook_entries(id) ON DELETE RESTRICT,
    posted_at TIMESTAMP NULL,
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS refund_events (
    id UUID PRIMARY KEY,
    entity_type VARCHAR(40) NOT NULL,
    entity_id UUID NOT NULL,
    event_type VARCHAR(80) NOT NULL,
    actor_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    reason TEXT NULL,
    payload JSONB NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_refund_events_entity ON refund_events(entity_type, entity_id);

-- Additional immutable workflow history introduced by the approved D1-D7 completion.
CREATE TABLE IF NOT EXISTS refund_approval_decisions (
    id UUID PRIMARY KEY,
    case_id UUID NOT NULL REFERENCES refund_cases(id) ON DELETE RESTRICT,
    decision_stage VARCHAR(24) NOT NULL CHECK (decision_stage IN ('verification','approval')),
    decision VARCHAR(16) NOT NULL CHECK (decision IN ('approved','rejected')),
    approver_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    amount_snapshot NUMERIC(14,2) NOT NULL CHECK (amount_snapshot > 0),
    configuration_version_id UUID NOT NULL REFERENCES refund_configuration_versions(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_refund_case_approver_stage UNIQUE (case_id, approver_user_id, decision_stage)
);

CREATE TABLE IF NOT EXISTS refund_transfer_events (
    id UUID PRIMARY KEY,
    transfer_attempt_id UUID NOT NULL REFERENCES refund_transfer_attempts(id) ON DELETE RESTRICT,
    prior_state VARCHAR(32) NULL,
    new_state VARCHAR(32) NOT NULL,
    actor_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL,
    evidence_reference TEXT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_refund_transfer_events_attempt
    ON refund_transfer_events(transfer_attempt_id, created_at);

CREATE TABLE IF NOT EXISTS refund_recovery_attempts (
    id UUID PRIMARY KEY,
    recovery_id UUID NOT NULL REFERENCES refund_recoveries(id) ON DELETE RESTRICT,
    amount NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    idempotency_key VARCHAR(128) NOT NULL UNIQUE,
    state VARCHAR(24) NOT NULL DEFAULT 'prepared',
    provider_reference VARCHAR(128) NULL,
    evidence_reference TEXT NULL,
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS refund_recovery_postings (
    id UUID PRIMARY KEY,
    receipt_id UUID NOT NULL UNIQUE REFERENCES refund_recovery_receipts(id) ON DELETE RESTRICT,
    amount NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    cashbook_entry_id UUID NULL REFERENCES cashbook_entries(id) ON DELETE RESTRICT,
    state VARCHAR(24) NOT NULL DEFAULT 'pending',
    posted_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    posted_at TIMESTAMP NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS refund_reversals (
    id UUID PRIMARY KEY,
    original_settlement_id UUID NOT NULL REFERENCES refund_settlements(id) ON DELETE RESTRICT,
    amount NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    reversal_sequence INTEGER NOT NULL,
    reason TEXT NOT NULL,
    cashbook_entry_id UUID NULL REFERENCES cashbook_entries(id) ON DELETE RESTRICT,
    state VARCHAR(24) NOT NULL DEFAULT 'pending',
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    approved_by_user_id UUID NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_refund_reversal_sequence UNIQUE (original_settlement_id, reversal_sequence)
);

CREATE TABLE IF NOT EXISTS refund_configuration_events (
    id UUID PRIMARY KEY,
    configuration_version_id UUID NOT NULL REFERENCES refund_configuration_versions(id) ON DELETE RESTRICT,
    prior_status VARCHAR(24) NULL,
    new_status VARCHAR(24) NOT NULL,
    actor_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_refund_config_events_version
    ON refund_configuration_events(configuration_version_id, created_at);

-- Refund source allocations and cooperative ledger event types.
ALTER TABLE refund_recoveries ALTER COLUMN authorized_by_user_id DROP NOT NULL;

DO $$ BEGIN
    ALTER TYPE cashbookentrysource ADD VALUE IF NOT EXISTS 'refund_settlement';
    ALTER TYPE cashbookentrysource ADD VALUE IF NOT EXISTS 'refund_recovery';
    ALTER TYPE cashbookentrysource ADD VALUE IF NOT EXISTS 'refund_reversal';
EXCEPTION WHEN undefined_object THEN
    RAISE EXCEPTION 'cashbookentrysource enum is missing; verify base schema before refund migration';
END $$;

DO $$ BEGIN
    ALTER TYPE savingsentrytype ADD VALUE IF NOT EXISTS 'refund_payout';
EXCEPTION WHEN undefined_object THEN
    RAISE EXCEPTION 'savingsentrytype enum is missing; verify base schema before refund migration';
END $$;

ALTER TABLE savings_entries
    ADD COLUMN IF NOT EXISTS refund_settlement_id UUID NULL
    REFERENCES refund_settlements(id) ON DELETE RESTRICT;
CREATE UNIQUE INDEX IF NOT EXISTS uq_savings_entries_refund_settlement
    ON savings_entries(refund_settlement_id) WHERE refund_settlement_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS refund_settlement_allocations (
    id UUID PRIMARY KEY,
    settlement_id UUID NOT NULL UNIQUE REFERENCES refund_settlements(id) ON DELETE RESTRICT,
    payroll_line_id UUID NULL REFERENCES payroll_deduction_lines(id) ON DELETE RESTRICT,
    loan_repayment_id UUID NULL REFERENCES loan_repayments(id) ON DELETE RESTRICT,
    amount NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    principal_amount NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK (principal_amount >= 0),
    interest_amount NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK (interest_amount >= 0),
    other_amount NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK (other_amount >= 0),
    allocation_snapshot JSONB NOT NULL,
    source_snapshot JSONB NOT NULL,
    created_by_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_refund_settlement_allocation_exact_source CHECK (
      (payroll_line_id IS NOT NULL AND loan_repayment_id IS NULL)
      OR (payroll_line_id IS NULL AND loan_repayment_id IS NOT NULL)
    ),
    CONSTRAINT ck_refund_settlement_allocation_balanced CHECK (
      amount = principal_amount + interest_amount + other_amount
    )
);

CREATE TABLE IF NOT EXISTS refund_recovery_allocations (
    id UUID PRIMARY KEY,
    receipt_id UUID NOT NULL REFERENCES refund_recovery_receipts(id) ON DELETE RESTRICT,
    settlement_allocation_id UUID NOT NULL REFERENCES refund_settlement_allocations(id) ON DELETE RESTRICT,
    amount NUMERIC(14,2) NOT NULL CHECK (amount > 0),
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_refund_recovery_allocation_target UNIQUE (receipt_id, settlement_allocation_id)
);

-- The allocation must distinguish savings liability from loan principal,
-- loan interest and other payroll liabilities.
ALTER TABLE refund_settlement_allocations
    ADD COLUMN IF NOT EXISTS savings_amount NUMERIC(14,2) NOT NULL DEFAULT 0
    CHECK (savings_amount >= 0);
ALTER TABLE refund_settlement_allocations
    DROP CONSTRAINT IF EXISTS ck_refund_settlement_allocation_balanced;
ALTER TABLE refund_settlement_allocations
    ADD CONSTRAINT ck_refund_settlement_allocation_balanced
    CHECK (amount = principal_amount + interest_amount + other_amount + savings_amount);
