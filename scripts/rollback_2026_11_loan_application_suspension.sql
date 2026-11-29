-- Rollback for manual_migration_2026_11_loan_application_suspension.sql.
--
-- Run only before any application uses the suspended or expired status.
-- If those statuses are already in use, restore the named Neon branch instead
-- so the application history is preserved. PostgreSQL enum values cannot be
-- removed safely without rebuilding the type, so suspended and expired remain
-- as unused enum labels after this rollback.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM loan_applications
        WHERE status::text IN ('suspended', 'expired')
    ) THEN
        RAISE EXCEPTION 'Cannot roll back while suspended or expired applications exist; restore the Neon branch instead';
    END IF;
END$$;

ALTER TABLE loan_applications
    DROP CONSTRAINT IF EXISTS ck_loan_applications_resume_status_valid,
    DROP CONSTRAINT IF EXISTS ck_loan_applications_suspension_within_fee_year,
    DROP CONSTRAINT IF EXISTS ck_loan_applications_suspension_fields_complete;

ALTER TABLE loan_applications
    DROP COLUMN IF EXISTS suspended_at,
    DROP COLUMN IF EXISTS suspended_until,
    DROP COLUMN IF EXISTS resume_status,
    DROP COLUMN IF EXISTS fee_expires_on,
    DROP COLUMN IF EXISTS fee_forfeited_at;
