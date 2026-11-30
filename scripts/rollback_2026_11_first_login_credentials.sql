-- Rollback: first-login credential delivery and auth rate limits.
-- Review impact before running: first-login and superseded token rows are
-- deleted so they cannot be mistaken for recovery tokens after the purpose
-- and replacement columns are removed. Pending logins require an officer
-- to issue a replacement after the previous application version is restored.

DELETE FROM password_reset_tokens
WHERE purpose = 'first_login'
   OR replaced_at IS NOT NULL;

DROP TABLE IF EXISTS auth_rate_limits;

ALTER TABLE password_reset_tokens
    DROP COLUMN IF EXISTS issued_by_user_id,
    DROP COLUMN IF EXISTS replaced_at,
    DROP COLUMN IF EXISTS replaced_by_token_id,
    DROP COLUMN IF EXISTS purpose,
    DROP COLUMN IF EXISTS delivery_method,
    DROP COLUMN IF EXISTS delivery_status,
    DROP COLUMN IF EXISTS delivery_attempts,
    DROP COLUMN IF EXISTS delivery_completed_at,
    DROP COLUMN IF EXISTS delivery_message_id,
    DROP COLUMN IF EXISTS delivery_detail;

DROP TYPE IF EXISTS credentialdeliverystatus;
DROP TYPE IF EXISTS credentialdeliverymethod;
DROP TYPE IF EXISTS passwordtokenpurpose;
