-- Login portal copy, appearance and optional public notice (2026-12-15).
-- One settings row is used per deployment/cooperative.
--
-- IDEMPOTENT: safe to re-run. Defaults preserve the current app palette and
-- keep the announcement and support contact hidden until configured.

ALTER TABLE settings
    ADD COLUMN IF NOT EXISTS portal_subtitle VARCHAR(160) NOT NULL
        DEFAULT 'Member & Administrative Management Portal',
    ADD COLUMN IF NOT EXISTS portal_identifier_label VARCHAR(32) NOT NULL
        DEFAULT 'PSN',
    ADD COLUMN IF NOT EXISTS portal_announcement_enabled BOOLEAN NOT NULL
        DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS portal_announcement_title VARCHAR(120) NOT NULL
        DEFAULT '',
    ADD COLUMN IF NOT EXISTS portal_announcement_body TEXT NOT NULL
        DEFAULT '',
    ADD COLUMN IF NOT EXISTS support_contact VARCHAR(254) NOT NULL
        DEFAULT '',
    ADD COLUMN IF NOT EXISTS portal_primary_color VARCHAR(7) NOT NULL
        DEFAULT '#0876c9',
    ADD COLUMN IF NOT EXISTS portal_primary_hover_color VARCHAR(7) NOT NULL
        DEFAULT '#0665ac',
    ADD COLUMN IF NOT EXISTS portal_soft_bg_color VARCHAR(7) NOT NULL
        DEFAULT '#e6f1fb',
    ADD COLUMN IF NOT EXISTS portal_soft_border_color VARCHAR(7) NOT NULL
        DEFAULT '#c7d9ff';
