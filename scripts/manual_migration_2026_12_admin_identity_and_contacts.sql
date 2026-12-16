CREATE TABLE IF NOT EXISTS admin_profiles (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    first_name VARCHAR(80) NOT NULL,
    last_name VARCHAR(80) NOT NULL,
    other_names VARCHAR(120),
    email VARCHAR(254) NOT NULL,
    phone VARCHAR(40) NOT NULL,
    address TEXT NOT NULL,
    photo_url VARCHAR(500) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS admin_contacts (
    id UUID PRIMARY KEY,
    user_id UUID NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    contact_type VARCHAR(24) NOT NULL CHECK (contact_type IN ('next_of_kin', 'guarantor')),
    is_cooperative_member BOOLEAN NOT NULL DEFAULT FALSE,
    related_member_id UUID REFERENCES members(id) ON DELETE SET NULL,
    name VARCHAR(180) NOT NULL,
    email VARCHAR(254),
    phone VARCHAR(40),
    address TEXT,
    consent_status VARCHAR(24) NOT NULL DEFAULT 'not_required'
        CHECK (consent_status IN ('not_required', 'pending', 'accepted', 'expired')),
    consent_token_hash VARCHAR(64),
    consent_expires_at TIMESTAMP,
    consent_accepted_at TIMESTAMP,
    consent_delivery_status VARCHAR(24),
    consent_delivery_message_id VARCHAR(200),
    consent_delivery_detail VARCHAR(200),
    consent_sent_at TIMESTAMP,
    created_by_user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_admin_contact_member_link CHECK
      ((is_cooperative_member AND related_member_id IS NOT NULL) OR
       (NOT is_cooperative_member AND related_member_id IS NULL))
);

CREATE INDEX IF NOT EXISTS ix_admin_contacts_related_member_id ON admin_contacts(related_member_id);
CREATE INDEX IF NOT EXISTS ix_admin_contacts_consent_token_hash ON admin_contacts(consent_token_hash);
