-- Run once on Neon before restarting the updated FastAPI application.
-- Adds two-candidate review batches and centre-specific PDF copy identifiers.

ALTER TABLE papers
    ADD COLUMN IF NOT EXISTS batch_id UUID,
    ADD COLUMN IF NOT EXISTS candidate_number INTEGER;

CREATE INDEX IF NOT EXISTS ix_papers_batch_id
    ON papers (batch_id);

ALTER TABLE paper_access_grants
    ADD COLUMN IF NOT EXISTS watermark_code VARCHAR(16);

-- Backfill grants created before centre-specific watermarking was added.
UPDATE paper_access_grants
SET watermark_code = upper(substr(md5(random()::text || clock_timestamp()::text || id::text), 1, 10))
WHERE watermark_code IS NULL;

ALTER TABLE paper_access_grants
    ALTER COLUMN watermark_code SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_paper_access_grant_watermark_code
    ON paper_access_grants (watermark_code);
