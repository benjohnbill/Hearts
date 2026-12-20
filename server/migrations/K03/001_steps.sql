CREATE ROLE hearts_app LOGIN NOSUPERUSER NOBYPASSRLS;

CREATE TABLE step_state (
    requester_id text NOT NULL DEFAULT current_setting('hearts.requester_id'),
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    task_id text NOT NULL,
    step_id text NOT NULL,
    state_revision bigint NOT NULL,
    progress jsonb NOT NULL,
    handler text NOT NULL,
    worker_id text,
    wake_at timestamptz,
    trace jsonb NOT NULL,
    PRIMARY KEY (requester_id, owner_id, account_id, agent_id, task_id, step_id, state_revision)
);

ALTER TABLE step_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE step_state FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped_step ON step_state TO hearts_app USING (
    requester_id = current_setting('hearts.requester_id', true)
    AND owner_id = current_setting('hearts.owner_id', true)
    AND account_id = current_setting('hearts.account_id', true)
    AND agent_id = current_setting('hearts.agent_id', true)
);
GRANT SELECT, INSERT, UPDATE (wake_at) ON step_state TO hearts_app;
CREATE INDEX due_steps ON step_state (handler, wake_at) WHERE wake_at IS NOT NULL;
