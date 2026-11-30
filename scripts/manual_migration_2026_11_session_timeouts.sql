-- Manual Migration: Server-authoritative idle and absolute session deadlines.
-- Existing sessions retain their current absolute expiry; their idle clock
-- starts from issuance so an old session cannot become newly active.

ALTER TABLE auth_sessions
    ADD COLUMN IF NOT EXISTS last_activity_at TIMESTAMP WITHOUT TIME ZONE;

UPDATE auth_sessions
SET last_activity_at = issued_at
WHERE last_activity_at IS NULL;

ALTER TABLE auth_sessions
    ALTER COLUMN last_activity_at SET DEFAULT now(),
    ALTER COLUMN last_activity_at SET NOT NULL;
