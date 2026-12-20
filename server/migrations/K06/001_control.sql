-- Like access_step, only the routing index is owner-wide. An opaque Task
-- can be stopped before its plan is handed to the first execution worker.
CREATE TABLE control_route (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    task_id text NOT NULL,
    grant_id text NOT NULL REFERENCES access_grant,
    PRIMARY KEY (owner_id,task_id,grant_id)
);
ALTER TABLE control_route ENABLE ROW LEVEL SECURITY;
ALTER TABLE control_route FORCE ROW LEVEL SECURITY;
CREATE POLICY task_routes ON control_route USING (owner_id=access_owner())
    WITH CHECK (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON control_route TO hearts_app;

-- No provider payload, receipt link, or session is needed to preserve a finding.
CREATE TABLE control_result (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    task_id text NOT NULL,
    step_id text NOT NULL,
    state_revision bigint NOT NULL,
    finding jsonb NOT NULL,
    fingerprint bytea NOT NULL,
    PRIMARY KEY (owner_id,account_id,agent_id,task_id,step_id,state_revision)
);
ALTER TABLE control_result ENABLE ROW LEVEL SECURITY;
ALTER TABLE control_result FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped_result ON control_result USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON control_result TO hearts_app;

CREATE TABLE control_issue (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    task_id text NOT NULL,
    report_id uuid NOT NULL,
    category text NOT NULL,
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id,account_id,agent_id,task_id,report_id)
);
ALTER TABLE control_issue ENABLE ROW LEVEL SECURITY;
ALTER TABLE control_issue FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped_issue ON control_issue USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON control_issue TO hearts_app;
