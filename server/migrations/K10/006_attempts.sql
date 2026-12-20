-- A private binding can be compared with the original attempt without
-- disclosing the Task, requester or agent in owner-wide prevention records.
ALTER TABLE operation_gate ADD COLUMN binding_id uuid NOT NULL DEFAULT gen_random_uuid();

-- Unresolved earlier sends remain locked. Store each attempt, never replace it.
ALTER TABLE prevention.record
    DROP CONSTRAINT record_pkey,
    ADD COLUMN ordinal bigint NOT NULL DEFAULT 1 CHECK (ordinal > 0),
    ADD COLUMN binding_id uuid,
    ADD COLUMN step_id text,
    ADD COLUMN approval_id text,
    ADD PRIMARY KEY (owner_id, account_id, kind, subject, ordinal),
    ADD UNIQUE NULLS NOT DISTINCT (owner_id, account_id, kind, subject, attempt_id),
    ADD UNIQUE (owner_id, approval_id);

CREATE TABLE prevention.terminal (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    operation_key text NOT NULL,
    attempt_id text NOT NULL,
    proof_ref text NOT NULL,
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id, operation_key, attempt_id)
);
ALTER TABLE prevention.terminal ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.terminal FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_outcome ON prevention.terminal TO hearts_app USING (
    owner_id = nullif(current_setting('hearts.owner_id', true), '')
);
GRANT SELECT, INSERT ON prevention.terminal TO hearts_app;
