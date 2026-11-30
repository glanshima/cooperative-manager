-- Manual Migration: First-login credential delivery and auth rate limits.
-- Additive: existing recovery tokens keep purpose=recovery and remain valid.

DO $$
BEGIN
    CREATE TYPE passwordtokenpurpose AS ENUM ('recovery', 'first_login');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END$$;

DO $$
BEGIN
    CREATE TYPE credentialdeliverymethod AS ENUM ('email', 'temporary_password');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END$$;

DO $$
BEGIN
    CREATE TYPE credentialdeliverystatus AS ENUM ('pending', 'sent', 'failed', 'displayed', 'expired');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END$$;

ALTER TABLE password_reset_tokens
    ADD COLUMN IF NOT EXISTS purpose passwordtokenpurpose NOT NULL DEFAULT 'recovery',
    ADD COLUMN IF NOT EXISTS issued_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS replaced_at TIMESTAMP WITHOUT TIME ZONE,
    ADD COLUMN IF NOT EXISTS replaced_by_token_id UUID REFERENCES password_reset_tokens(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS delivery_method credentialdeliverymethod,
    ADD COLUMN IF NOT EXISTS delivery_status credentialdeliverystatus,
    ADD COLUMN IF NOT EXISTS delivery_attempts INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS delivery_completed_at TIMESTAMP WITHOUT TIME ZONE,
    ADD COLUMN IF NOT EXISTS delivery_message_id VARCHAR,
    ADD COLUMN IF NOT EXISTS delivery_detail VARCHAR;

ALTER TABLE password_reset_tokens
    ALTER COLUMN purpose SET DEFAULT 'recovery',
    ALTER COLUMN delivery_attempts SET DEFAULT 0;

CREATE INDEX IF NOT EXISTS ix_password_reset_tokens_issued_by_user_id
    ON password_reset_tokens (issued_by_user_id);
CREATE INDEX IF NOT EXISTS ix_password_reset_tokens_replaced_by_token_id
    ON password_reset_tokens (replaced_by_token_id);
CREATE INDEX IF NOT EXISTS ix_password_reset_tokens_purpose_user_id
    ON password_reset_tokens (purpose, user_id);

CREATE TABLE IF NOT EXISTS auth_rate_limits (
    bucket_key VARCHAR PRIMARY KEY,
    window_started_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL,
    request_count INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS ix_auth_rate_limits_expires_at
    ON auth_rate_limits (expires_at);
