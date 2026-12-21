-- An operation can be claimed by only one worker across Tasks. The immutable
-- K10 send record, not the lease, decides whether a later attempt is possible.
CREATE TABLE prevention.calendar_claim (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    operation_key uuid NOT NULL,
    operation_revision bigint NOT NULL CHECK (operation_revision>0),
    attempt_id uuid NOT NULL,
    lease_until timestamptz NOT NULL,
    consumed boolean NOT NULL DEFAULT false,
    PRIMARY KEY (owner_id,operation_key)
);
ALTER TABLE prevention.calendar_claim ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.calendar_claim FORCE ROW LEVEL SECURITY;
CREATE POLICY own_claim ON prevention.calendar_claim USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT (operation_key,operation_revision,attempt_id,lease_until),
    UPDATE (operation_revision,attempt_id,lease_until,consumed) ON prevention.calendar_claim TO hearts_app;
