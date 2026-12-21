-- One private decision per opportunity. Reconstruct the card from authorized
-- evidence at use. Never store mail, event values or a device session here.
CREATE TABLE calendar_intervention (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    opportunity_id text NOT NULL,
    binding bytea NOT NULL,
    decision text NOT NULL CHECK (decision IN ('defer','notify_now','suppress','uncertain')),
    reason text NOT NULL,
    wake_at timestamptz,
    valid_until timestamptz,
    proposal_id uuid NOT NULL DEFAULT gen_random_uuid(),
    proposal_revision bigint NOT NULL DEFAULT 0,
    material bytea,
    sources bytea,
    PRIMARY KEY (owner_id,account_id,agent_id,opportunity_id),
    FOREIGN KEY (owner_id,account_id,agent_id,opportunity_id) REFERENCES calendar_refresh,
    CHECK ((decision = 'defer') = (wake_at IS NOT NULL)),
    CHECK (decision <> 'notify_now' OR
           (proposal_revision > 0 AND material IS NOT NULL AND sources IS NOT NULL AND valid_until IS NOT NULL))
);
CREATE INDEX calendar_wake ON calendar_intervention (wake_at) WHERE wake_at IS NOT NULL;
ALTER TABLE calendar_intervention ENABLE ROW LEVEL SECURITY;
ALTER TABLE calendar_intervention FORCE ROW LEVEL SECURITY;
CREATE POLICY intervention_by_agent ON calendar_intervention USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, UPDATE ON calendar_intervention TO hearts_app;
