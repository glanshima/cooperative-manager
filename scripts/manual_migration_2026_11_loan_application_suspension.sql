-- Loan application suspension and financial-year fee expiry (2026-11).
--
-- A verified application fee remains usable only through the financial year
-- in which it was paid. Suspension preserves the application and its original
-- Cashbook entry; expiry is a workflow state, not a cash reversal.

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_enum
        WHERE enumlabel = 'suspended'
        AND enumtypid = (SELECT oid FROM pg_type WHERE typname = 'loanapplicationstatus')
    ) THEN
        ALTER TYPE loanapplicationstatus ADD VALUE 'suspended';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_enum
        WHERE enumlabel = 'expired'
        AND enumtypid = (SELECT oid FROM pg_type WHERE typname = 'loanapplicationstatus')
    ) THEN
        ALTER TYPE loanapplicationstatus ADD VALUE 'expired';
    END IF;
END$$;

ALTER TABLE loan_applications
    ADD COLUMN IF NOT EXISTS suspended_at TIMESTAMP,
    ADD COLUMN IF NOT EXISTS suspended_until DATE,
    ADD COLUMN IF NOT EXISTS resume_status VARCHAR(16),
    ADD COLUMN IF NOT EXISTS fee_expires_on DATE,
    ADD COLUMN IF NOT EXISTS fee_forfeited_at TIMESTAMP;

DO $$
BEGIN
    ALTER TABLE loan_applications
        ADD CONSTRAINT ck_loan_applications_resume_status_valid
        CHECK (resume_status IS NULL OR resume_status IN ('pending', 'approved'));
EXCEPTION
    WHEN duplicate_object THEN NULL;
END$$;

DO $$
BEGIN
    ALTER TABLE loan_applications
        ADD CONSTRAINT ck_loan_applications_suspension_within_fee_year
        CHECK (suspended_until IS NULL OR fee_expires_on IS NULL OR suspended_until <= fee_expires_on);
EXCEPTION
    WHEN duplicate_object THEN NULL;
END$$;

DO $$
BEGIN
    ALTER TABLE loan_applications
        ADD CONSTRAINT ck_loan_applications_suspension_fields_complete
        CHECK (
            (suspended_at IS NULL AND suspended_until IS NULL AND resume_status IS NULL)
            OR (suspended_at IS NOT NULL AND suspended_until IS NOT NULL AND resume_status IS NOT NULL)
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END$$;

-- Legacy verified payments did not store a deadline. Backfill it from the
-- verification timestamp and the configured fiscal-year start month. The
-- fiscal year is labelled by the calendar year in which it starts.
WITH config AS (
    SELECT fiscal_year_start_month
    FROM settings
    LIMIT 1
), fee_years AS (
    SELECT
        a.id,
        make_date(
            extract(year FROM a.payment_verified_at)::integer
                - CASE
                    WHEN extract(month FROM a.payment_verified_at)::integer < c.fiscal_year_start_month
                    THEN 1 ELSE 0
                  END,
            c.fiscal_year_start_month,
            1
        ) AS year_start
    FROM loan_applications a
    CROSS JOIN config c
    WHERE a.payment_status::text = 'verified'
        AND a.payment_verified_at IS NOT NULL
        AND a.fee_expires_on IS NULL
)
UPDATE loan_applications a
SET fee_expires_on = CASE
    WHEN c.fiscal_year_start_month = 1 THEN make_date(
        extract(year FROM fy.year_start)::integer, 12, 31
    )
    ELSE make_date(
        extract(year FROM fy.year_start)::integer + 1,
        c.fiscal_year_start_month - 1,
        extract(day FROM (
            make_date(extract(year FROM fy.year_start)::integer + 1, c.fiscal_year_start_month, 1)
            - interval '1 day'
        ))::integer
    )
END
FROM fee_years fy
CROSS JOIN config c
WHERE a.id = fy.id;
