-- Older balances have no ordering evidence. Require a fresh operator attestation.
ALTER TABLE prevention.credit ADD COLUMN evidence_revision bigint NOT NULL DEFAULT 0 CHECK (evidence_revision >= 0);
UPDATE prevention.credit SET available = NULL, deducted = NULL, expires_at = NULL;
