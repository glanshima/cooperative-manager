-- Rollback: server-authoritative session activity tracking.
-- Revocation history and existing absolute session deadlines are preserved.

ALTER TABLE auth_sessions
    DROP COLUMN IF EXISTS last_activity_at;
