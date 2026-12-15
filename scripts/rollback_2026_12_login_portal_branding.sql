ALTER TABLE settings
    DROP COLUMN IF EXISTS portal_soft_border_color,
    DROP COLUMN IF EXISTS portal_soft_bg_color,
    DROP COLUMN IF EXISTS portal_primary_hover_color,
    DROP COLUMN IF EXISTS portal_primary_color,
    DROP COLUMN IF EXISTS support_contact,
    DROP COLUMN IF EXISTS portal_announcement_body,
    DROP COLUMN IF EXISTS portal_announcement_title,
    DROP COLUMN IF EXISTS portal_announcement_enabled,
    DROP COLUMN IF EXISTS portal_identifier_label,
    DROP COLUMN IF EXISTS portal_subtitle;
