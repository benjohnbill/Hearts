-- Login uses the challenge digest as a temporary scope, not a claimed owner.
CREATE FUNCTION access_owner() RETURNS text LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('hearts.owner_id', true), '')
    WHERE current_setting('hearts.requester_id', true) = current_setting('hearts.owner_id', true)
$$;

CREATE TABLE access_flow (
    binding text PRIMARY KEY DEFAULT current_setting('hearts.owner_id'),
    nonce text NOT NULL,
    choice jsonb NOT NULL,
    expires_at timestamptz NOT NULL
);
ALTER TABLE access_flow ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_flow FORCE ROW LEVEL SECURITY;
CREATE POLICY bound_flow ON access_flow USING (binding = access_owner());
GRANT SELECT, INSERT, DELETE ON access_flow TO hearts_app;

CREATE TABLE access_device (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    device_id text NOT NULL,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    PRIMARY KEY (owner_id, device_id)
);
ALTER TABLE access_device ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_device FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_device ON access_device USING (owner_id = access_owner());
GRANT SELECT, INSERT, UPDATE (revoked_at) ON access_device TO hearts_app;

CREATE TABLE access_credential (
    digest text PRIMARY KEY,
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    device_id text NOT NULL,
    generation text NOT NULL UNIQUE,
    FOREIGN KEY (owner_id, device_id) REFERENCES access_device
);
ALTER TABLE access_credential ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_credential FORCE ROW LEVEL SECURITY;
CREATE POLICY presented ON access_credential FOR SELECT USING (
    digest = nullif(current_setting('hearts.session_digest', true), '')
    AND (nullif(current_setting('hearts.owner_id', true), '') IS NULL OR owner_id = access_owner())
);
CREATE POLICY issued ON access_credential FOR INSERT WITH CHECK (owner_id = access_owner());
GRANT SELECT, INSERT ON access_credential TO hearts_app;

CREATE TABLE access_change (
    revision bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    subject text NOT NULL, source_ref text NOT NULL, destination text NOT NULL,
    category text NOT NULL, effective_at timestamptz NOT NULL,
    delivered boolean NOT NULL DEFAULT false
);
ALTER TABLE access_change ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_change FORCE ROW LEVEL SECURITY;
CREATE POLICY changes ON access_change USING (owner_id = access_owner()
    AND account_id = current_setting('hearts.account_id', true)
    AND agent_id = current_setting('hearts.agent_id', true));
GRANT SELECT, INSERT, UPDATE (delivered) ON access_change TO hearts_app;
