CREATE TABLE access_settings (
    owner_id text PRIMARY KEY DEFAULT current_setting('hearts.owner_id'),
    time_zone text NOT NULL, quiet_from text NOT NULL, quiet_until text NOT NULL,
    revision bigint NOT NULL DEFAULT 1
);
ALTER TABLE access_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY settings ON access_settings USING (owner_id = access_owner());
GRANT SELECT, INSERT, UPDATE (time_zone, quiet_from, quiet_until, revision) ON access_settings TO hearts_app;

CREATE TABLE access_item (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    grant_id text PRIMARY KEY REFERENCES access_grant,
    item text NOT NULL
);
ALTER TABLE access_item ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_item FORCE ROW LEVEL SECURITY;
CREATE POLICY items ON access_item USING (access_scope(owner_id,'',agent_id));
GRANT SELECT, INSERT, DELETE ON access_item TO hearts_app;

CREATE TABLE access_history (
    request_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id') CHECK (account_id <> ''),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    requested_at timestamptz NOT NULL,
    operation text NOT NULL, fields text[] NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('pending', 'blocked', 'failed', 'succeeded'))
);
ALTER TABLE access_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_history FORCE ROW LEVEL SECURITY;
CREATE POLICY history ON access_history USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, UPDATE (outcome) ON access_history TO hearts_app;
