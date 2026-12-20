-- Never replay old wakes on logical restore. No message body, credential or destination URL.
CREATE TABLE prevention.delivery (
    requester_id text NOT NULL DEFAULT current_setting('hearts.requester_id'),
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    delivery_id text NOT NULL,
    device text NOT NULL,
    reference text NOT NULL,
    proposal_id text NOT NULL,
    revision bigint NOT NULL,
    consent_version bigint NOT NULL,
    transport text NOT NULL CHECK (btrim(transport) <> ''),
    dedup_key text NOT NULL CHECK (btrim(dedup_key) <> ''),
    outcome text CHECK (outcome IN ('accepted', 'confirmed_failure', 'unknown')),
    withdrawn boolean NOT NULL DEFAULT false,
    PRIMARY KEY (owner_id, requester_id, account_id, delivery_id),
    UNIQUE (owner_id, requester_id, account_id, dedup_key)
);
ALTER TABLE prevention.delivery ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.delivery FORCE ROW LEVEL SECURITY;
CREATE POLICY private_delivery ON prevention.delivery TO hearts_app USING (
    requester_id = nullif(current_setting('hearts.requester_id', true), '')
    AND owner_id = nullif(current_setting('hearts.owner_id', true), '')
    AND account_id = current_setting('hearts.account_id', true)
    AND agent_id = nullif(current_setting('hearts.agent_id', true), '')
);
GRANT SELECT, INSERT, UPDATE (outcome, withdrawn) ON prevention.delivery TO hearts_app;
