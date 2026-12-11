-- Run this once on the existing Neon database before restarting the API.
-- The previous one-time emailed-code table is replaced by persistent TOTP grants.

ALTER TABLE papers
    ADD COLUMN IF NOT EXISTS exam_start_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS paper_access_grants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paper_id UUID NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    centre_id UUID NOT NULL REFERENCES centre_profiles(user_id),
    access_expires_at TIMESTAMPTZ NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    verified_at TIMESTAMPTZ,
    invalidated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_paper_access_grant_centre UNIQUE (paper_id, centre_id)
);

CREATE INDEX IF NOT EXISTS ix_paper_access_grants_paper_id
    ON paper_access_grants (paper_id);
CREATE INDEX IF NOT EXISTS ix_paper_access_grants_centre_id
    ON paper_access_grants (centre_id);

-- Preserve the paper access window for existing scheduled papers.
INSERT INTO paper_access_grants (paper_id, centre_id, access_expires_at)
SELECT id, centre_id, exam_start_at + INTERVAL '3 hours'
FROM papers
WHERE exam_start_at IS NOT NULL
ON CONFLICT (paper_id, centre_id) DO NOTHING;

-- Emailed access codes and their hashes are obsolete after this migration.
DROP TABLE IF EXISTS paper_access_codes;
