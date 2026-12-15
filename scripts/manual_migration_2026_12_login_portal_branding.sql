-- Login portal copy, appearance and optional public notice (2026-12-15).
-- One settings row is used per deployment/cooperative.
--
-- IDEMPOTENT: safe to re-run. Defaults preserve the current app palette and
-- show the MACT remittance notice and contact by default; both remain editable.

ALTER TABLE settings
    ADD COLUMN IF NOT EXISTS portal_subtitle VARCHAR(160) NOT NULL
        DEFAULT 'Member & Administrative Management Portal',
    ADD COLUMN IF NOT EXISTS portal_identifier_label VARCHAR(32) NOT NULL
        DEFAULT 'PSN',
    ADD COLUMN IF NOT EXISTS portal_announcement_enabled BOOLEAN NOT NULL
        DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS portal_announcement_title VARCHAR(120) NOT NULL
        DEFAULT 'Member Notice • Remittance Schedule',
    ADD COLUMN IF NOT EXISTS portal_announcement_body TEXT NOT NULL
        DEFAULT 'Monthly savings deductions are reconciled on the 25th of each month. Contact the secretariat if your PSN or bank details require updating.',
    ADD COLUMN IF NOT EXISTS support_contact VARCHAR(254) NOT NULL
        DEFAULT 'secretariat@mactcoop.org',
    ADD COLUMN IF NOT EXISTS portal_primary_color VARCHAR(7) NOT NULL
        DEFAULT '#0033a1',
    ADD COLUMN IF NOT EXISTS portal_primary_hover_color VARCHAR(7) NOT NULL
        DEFAULT '#00257a',
    ADD COLUMN IF NOT EXISTS portal_soft_bg_color VARCHAR(7) NOT NULL
        DEFAULT '#eef4ff',
    ADD COLUMN IF NOT EXISTS portal_soft_border_color VARCHAR(7) NOT NULL
        DEFAULT '#c7d9ff';

-- Fill untouched values from installations that applied the earlier blank defaults.
UPDATE settings
SET portal_announcement_enabled = TRUE,
    portal_announcement_title = 'Member Notice • Remittance Schedule',
    portal_announcement_body = 'Monthly savings deductions are reconciled on the 25th of each month. Contact the secretariat if your PSN or bank details require updating.',
    support_contact = 'secretariat@mactcoop.org',
    portal_primary_color = CASE WHEN portal_primary_color = '#0876c9' THEN '#0033a1' ELSE portal_primary_color END,
    portal_primary_hover_color = CASE WHEN portal_primary_hover_color = '#0665ac' THEN '#00257a' ELSE portal_primary_hover_color END,
    portal_soft_bg_color = CASE WHEN portal_soft_bg_color = '#e6f1fb' THEN '#eef4ff' ELSE portal_soft_bg_color END
WHERE portal_announcement_enabled = FALSE
  AND portal_announcement_title = ''
  AND portal_announcement_body = ''
  AND support_contact = '';
