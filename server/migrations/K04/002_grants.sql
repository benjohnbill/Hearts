CREATE FUNCTION access_scope(owner text, account text, agent text) RETURNS boolean
LANGUAGE sql STABLE AS $$
    SELECT owner = access_owner() AND account = current_setting('hearts.account_id', true)
                                 AND agent = current_setting('hearts.agent_id', true)
$$;

-- Routing only. A route is not authority to use any resource.
CREATE TABLE access_route (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    PRIMARY KEY (owner_id, account_id, agent_id)
);
ALTER TABLE access_route ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_route FORCE ROW LEVEL SECURITY;
CREATE POLICY routes ON access_route USING (owner_id = access_owner())
    WITH CHECK (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON access_route TO hearts_app;

CREATE TABLE access_grant (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    grant_id text PRIMARY KEY,
    revision bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
    operation text NOT NULL,
    source_ref text NOT NULL,
    data_type text NOT NULL,
    terms jsonb NOT NULL,
    off_korea boolean NOT NULL,
    parent_id text REFERENCES access_grant,
    provider_scope text,
    sealed bytea,
    withdrawn_at timestamptz,
    FOREIGN KEY (owner_id,account_id,agent_id) REFERENCES access_route
);
ALTER TABLE access_grant ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_grant FORCE ROW LEVEL SECURITY;
CREATE POLICY grants ON access_grant USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, UPDATE (withdrawn_at, sealed) ON access_grant TO hearts_app;

CREATE TABLE access_step (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    task_id text NOT NULL, step_id text NOT NULL,
    grant_id text NOT NULL REFERENCES access_grant,
    PRIMARY KEY (owner_id, task_id, step_id)
);
ALTER TABLE access_step ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_step FORCE ROW LEVEL SECURITY;
CREATE POLICY step_routes ON access_step USING (owner_id = access_owner())
    WITH CHECK (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON access_step TO hearts_app;
