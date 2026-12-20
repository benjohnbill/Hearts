-- Only public business data participates in a logical restore. Never rewind this schema.
CREATE SCHEMA prevention;
GRANT USAGE ON SCHEMA prevention TO hearts_app;

-- Initialized exactly once. Missing is not equivalent to zero blocked subjects.
CREATE TABLE prevention.store (initialized boolean PRIMARY KEY CHECK (initialized));
INSERT INTO prevention.store VALUES (true);
ALTER TABLE prevention.store ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.store FORCE ROW LEVEL SECURITY;
CREATE POLICY ready ON prevention.store FOR SELECT TO hearts_app USING (initialized);
GRANT SELECT ON prevention.store TO hearts_app;

CREATE TABLE prevention.record (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    kind text NOT NULL CHECK (kind IN ('revoke', 'delete', 'unshare', 'session', 'send', 'stop', 'cancel')),
    subject text NOT NULL CHECK (btrim(subject) <> ''),
    attempt_id text,
    CHECK ((kind = 'send') = (attempt_id IS NOT NULL) AND btrim(attempt_id) <> ''),
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id, account_id, kind, subject)
);

ALTER TABLE prevention.record ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.record FORCE ROW LEVEL SECURITY;
-- A grant generation identifies its grantee. Reassignment must not remove the block.
CREATE POLICY account_record ON prevention.record TO hearts_app USING (
    owner_id = nullif(current_setting('hearts.owner_id', true), '')
    AND CASE WHEN kind IN ('session', 'send', 'stop', 'cancel') THEN account_id = ''
             ELSE account_id = current_setting('hearts.account_id', true) END
);
GRANT SELECT, INSERT ON prevention.record TO hearts_app;

-- This binding is part of the restorable delegation, not authority to dispatch.
CREATE TABLE operation_gate (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    task_id text NOT NULL CHECK (btrim(task_id) <> ''),
    operation_key text NOT NULL CHECK (btrim(operation_key) <> ''),
    PRIMARY KEY (owner_id, account_id, task_id, operation_key)
);
ALTER TABLE operation_gate ENABLE ROW LEVEL SECURITY;
ALTER TABLE operation_gate FORCE ROW LEVEL SECURITY;
CREATE POLICY operation_scope ON operation_gate TO hearts_app USING (
    owner_id = nullif(current_setting('hearts.owner_id', true), '')
    AND account_id = current_setting('hearts.account_id', true)
);
GRANT SELECT, INSERT ON operation_gate TO hearts_app;
