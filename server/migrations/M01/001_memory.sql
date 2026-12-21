-- Private, owner-only Memory. User text and names are never a search index.
CREATE TABLE memory_field (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    memory_id uuid PRIMARY KEY,
    grant_id text NOT NULL REFERENCES access_grant,
    purpose text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('preference','identity','fact','derived')),
    basis text NOT NULL CHECK (basis IN ('explicit','confirmed','derived')),
    slot bytea NOT NULL,
    version_key bytea NOT NULL,
    scope_kind text NOT NULL CHECK (scope_kind IN ('base','period','task')),
    task_id text,
    effective tstzrange NOT NULL CHECK (NOT isempty(effective) AND lower_inc(effective)
                                       AND NOT upper_inc(effective) AND isfinite(lower(effective))),
    recorded_at timestamptz NOT NULL,
    sealed bytea NOT NULL,
    CHECK ((scope_kind='task') = (task_id IS NOT NULL)),
    CHECK ((scope_kind='period') = NOT upper_inf(effective)),
    CHECK ((kind='derived') = (basis='derived')),
    UNIQUE (owner_id,account_id,agent_id,version_key),
    UNIQUE (owner_id,account_id,agent_id,memory_id)
);
ALTER TABLE memory_field ENABLE ROW LEVEL SECURITY;
ALTER TABLE memory_field FORCE ROW LEVEL SECURITY;
CREATE POLICY private_fields ON memory_field USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, DELETE ON memory_field TO hearts_app;

-- OR between proofs, AND within a proof. Losing a K07 item leaves a missing input.
CREATE TABLE memory_dependency (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    memory_id uuid NOT NULL,
    proof_no integer NOT NULL CHECK (proof_no > 0),
    source_key bytea NOT NULL,
    source_kind text NOT NULL CHECK (source_kind IN ('message','k07')),
    evidence_id uuid REFERENCES evidence_item ON DELETE SET NULL,
    CHECK (source_kind='k07' OR evidence_id IS NULL),
    PRIMARY KEY (memory_id,proof_no,source_key),
    FOREIGN KEY (owner_id,account_id,agent_id,memory_id)
        REFERENCES memory_field(owner_id,account_id,agent_id,memory_id) ON DELETE CASCADE
);
ALTER TABLE memory_dependency ENABLE ROW LEVEL SECURITY;
ALTER TABLE memory_dependency FORCE ROW LEVEL SECURITY;
CREATE POLICY private_inputs ON memory_dependency USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON memory_dependency TO hearts_app;

-- Never restore these boundaries or consumed confirmations from a business backup.
CREATE TABLE prevention.memory_end (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    block_key bytea NOT NULL,
    reason text NOT NULL CHECK (reason IN ('superseded','forgotten','removed','consumed')),
    ended_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id,account_id,agent_id,block_key,reason)
);
ALTER TABLE prevention.memory_end ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.memory_end FORCE ROW LEVEL SECURITY;
CREATE POLICY private_ends ON prevention.memory_end USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON prevention.memory_end TO hearts_app;

-- Only the latest unanswered question is eligible. Never store an inferred value here.
CREATE TABLE prevention.memory_prompt (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    question bytea NOT NULL,
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id,account_id,agent_id)
);
ALTER TABLE prevention.memory_prompt ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.memory_prompt FORCE ROW LEVEL SECURITY;
CREATE POLICY private_prompts ON prevention.memory_prompt USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, DELETE ON prevention.memory_prompt TO hearts_app;

CREATE FUNCTION memory_withdraw() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM memory_field WHERE grant_id = NEW.grant_id
        OR grant_id IN (SELECT grant_id FROM access_grant WHERE parent_id=NEW.grant_id);
    RETURN NEW;
END
$$;
CREATE TRIGGER memory_on_withdraw AFTER UPDATE OF withdrawn_at ON access_grant
    FOR EACH ROW WHEN (NEW.withdrawn_at IS NOT NULL) EXECUTE FUNCTION memory_withdraw();
