-- Member profile pictures (2026-11-30, controlled remediation workstream H)
--
-- Adds an internal reference to a member's uploaded profile photo. The
-- image bytes live in Vercel Blob; `photo_url` is the server-side object
-- URL used to fetch and delete the blob. It is NEVER returned to clients:
-- photos are delivered only through the authenticated
-- GET /api/members/{member_id}/photo endpoint, per the approved privacy
-- decision (authenticated-only delivery).
--
-- ADDITIVE + IDEMPOTENT: the column is only added when missing and every
-- existing member simply has no photo (NULL), so re-running the file is
-- a no-op.

ALTER TABLE members ADD COLUMN IF NOT EXISTS photo_url VARCHAR(500);
