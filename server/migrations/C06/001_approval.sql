-- Only an opaque head survives business-data restore. An older decision
-- cannot become current again when a newer one is missing.
CREATE TABLE prevention.approval_head (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    operation_key uuid NOT NULL,
    approval_id uuid NOT NULL,
    PRIMARY KEY (owner_id,operation_key)
);
ALTER TABLE prevention.approval_head ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.approval_head FORCE ROW LEVEL SECURITY;
CREATE POLICY approval_scope ON prevention.approval_head USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT (operation_key,approval_id), UPDATE (approval_id)
    ON prevention.approval_head TO hearts_app;

-- Reconstruct the decision from the permission-checked, sealed C05 Artifact.
-- No second copy of calendar contents, access credentials or request bodies.
CREATE TABLE action_approval (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    approval_id uuid NOT NULL,
    task_id text NOT NULL,
    step_id text NOT NULL,
    device_id text NOT NULL,
    write_grant_id text NOT NULL,
    approved_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    decision text NOT NULL CHECK (decision IN ('approve', 'direct')),
    request_digest bytea NOT NULL,
    record_digest bytea NOT NULL,
    PRIMARY KEY (owner_id,approval_id),
    FOREIGN KEY (owner_id,task_id) REFERENCES delegated_task,
    CHECK (expires_at > approved_at AND expires_at <= approved_at + interval '10 minutes')
);
ALTER TABLE action_approval ENABLE ROW LEVEL SECURITY;
ALTER TABLE action_approval FORCE ROW LEVEL SECURITY;
CREATE POLICY approval_scope ON action_approval USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT (approval_id,task_id,step_id,device_id,write_grant_id,
    approved_at,expires_at,decision,request_digest,record_digest) ON action_approval TO hearts_app;
