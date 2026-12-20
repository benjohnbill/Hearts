-- One current round per scoped opportunity. No mail or event values are cached.
CREATE TABLE calendar_refresh (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    opportunity_id text NOT NULL,
    target_key bytea NOT NULL,
    generation bigint NOT NULL CHECK (generation > 0),
    refresh_id text NOT NULL,
    binding bytea NOT NULL,
    requested_at timestamptz NOT NULL,
    delivery text NOT NULL,
    reads text[] NOT NULL DEFAULT '{}',
    status text NOT NULL CHECK (status IN ('reading','waiting','gap','suppressed','mismatch','duplicate')),
    reason text NOT NULL,
    last_mismatch bytea,
    PRIMARY KEY (owner_id,account_id,agent_id,opportunity_id)
);
ALTER TABLE calendar_refresh ENABLE ROW LEVEL SECURITY;
ALTER TABLE calendar_refresh FORCE ROW LEVEL SECURITY;
CREATE POLICY refresh_by_agent ON calendar_refresh USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, UPDATE ON calendar_refresh TO hearts_app;
