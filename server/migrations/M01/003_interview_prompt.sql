-- A business restore must not resurrect a consumed consent prompt.
-- The actual setting is a confirmed, encrypted M01 preference.
CREATE TABLE prevention.interview_prompt (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    binding bytea NOT NULL,
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id, account_id, agent_id)
);
ALTER TABLE prevention.interview_prompt ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.interview_prompt FORCE ROW LEVEL SECURITY;
CREATE POLICY private_interview_prompt ON prevention.interview_prompt
    USING (access_scope(owner_id, account_id, agent_id));
GRANT SELECT, INSERT, DELETE ON prevention.interview_prompt TO hearts_app;
