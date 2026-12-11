-- Apply once to existing PostgreSQL/Neon databases before starting the API.
-- SQLAlchemy create_all() creates missing tables but does not add columns to an existing table.

ALTER TABLE papers
    ADD COLUMN IF NOT EXISTS exam_start_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS paper_access_codes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    centre_id UUID NOT NULL REFERENCES centre_profiles(user_id),
    code_hash VARCHAR(64) NOT NULL,
    valid_from TIMESTAMPTZ NOT NULL,
    expires_at TIMESTAMPTZ,
    access_expires_at TIMESTAMPTZ,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    verified_at TIMESTAMPTZ,
    sent_at TIMESTAMPTZ,
    email_status VARCHAR(20) NOT NULL DEFAULT 'pending',
    invalidated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_paper_access_code_centre UNIQUE (paper_id, centre_id)
);

CREATE INDEX IF NOT EXISTS ix_paper_access_codes_paper_id
    ON paper_access_codes (paper_id);
CREATE INDEX IF NOT EXISTS ix_paper_access_codes_centre_id
    ON paper_access_codes (centre_id);
