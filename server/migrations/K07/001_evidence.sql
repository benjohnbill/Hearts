-- One item per authorized field. An unchanged reread adds a receipt, not a Claim.
CREATE TABLE evidence_item (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    evidence_id uuid PRIMARY KEY,
    grant_id text NOT NULL REFERENCES access_grant,
    source_ref text NOT NULL,
    revision numeric(20,0) NOT NULL CHECK (revision > 0),
    subject text NOT NULL,
    field text NOT NULL,
    purpose text NOT NULL,
    identity_key bytea NOT NULL,
    family_key bytea NOT NULL,
    claim_key bytea NOT NULL,
    corrects_key bytea,
    effective tstzrange NOT NULL CHECK (NOT isempty(effective)),
    recorded_at timestamptz NOT NULL,
    sealed bytea NOT NULL,
    UNIQUE (grant_id, revision, field)
);
CREATE INDEX evidence_target ON evidence_item (owner_id, account_id, agent_id, purpose, subject);
ALTER TABLE evidence_item ENABLE ROW LEVEL SECURITY;
ALTER TABLE evidence_item FORCE ROW LEVEL SECURITY;
CREATE POLICY items_by_agent ON evidence_item USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, DELETE, UPDATE (corrects_key) ON evidence_item TO hearts_app;

CREATE TABLE evidence_read (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    purpose text NOT NULL,
    read_id text NOT NULL,
    grant_id text NOT NULL REFERENCES access_grant,
    observed_at timestamptz NOT NULL,
    applied_at timestamptz NOT NULL,
    item_ids uuid[] NOT NULL,
    partial boolean NOT NULL,
    PRIMARY KEY (owner_id,account_id,agent_id,purpose,read_id)
);
ALTER TABLE evidence_read ENABLE ROW LEVEL SECURITY;
ALTER TABLE evidence_read FORCE ROW LEVEL SECURITY;
CREATE POLICY reads_by_agent ON evidence_read USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, DELETE ON evidence_read TO hearts_app;

-- These boundaries survive a restore of public tables. No text, quoted value,
-- key material or replacement content accompanies a closed knowledge interval.
CREATE TABLE prevention.evidence_end (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    identity_key bytea NOT NULL,
    effective tstzrange NOT NULL,
    ended_at timestamptz NOT NULL,
    forgotten boolean NOT NULL,
    before_revision numeric(20,0) NOT NULL DEFAULT 0,
    PRIMARY KEY (owner_id,account_id,agent_id,identity_key,effective,forgotten,before_revision)
);
ALTER TABLE prevention.evidence_end ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.evidence_end FORCE ROW LEVEL SECURITY;
CREATE POLICY ends_by_agent ON prevention.evidence_end USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON prevention.evidence_end TO hearts_app;

CREATE FUNCTION evidence_withdraw() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM evidence_read WHERE grant_id = NEW.grant_id
        OR grant_id IN (SELECT grant_id FROM access_grant WHERE parent_id = NEW.grant_id);
    DELETE FROM evidence_item WHERE grant_id = NEW.grant_id
        OR grant_id IN (SELECT grant_id FROM access_grant WHERE parent_id = NEW.grant_id);
    RETURN NEW;
END
$$;
CREATE TRIGGER evidence_on_withdraw AFTER UPDATE OF withdrawn_at ON access_grant
    FOR EACH ROW WHEN (NEW.withdrawn_at IS NOT NULL) EXECUTE FUNCTION evidence_withdraw();
