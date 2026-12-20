-- Only the opaque identity of an intended effect is shared across agents.
-- Restoring an old plan must never recreate an already used operation key.
CREATE TABLE prevention.intended_effect (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    instruction bytea NOT NULL,
    operation_key uuid NOT NULL DEFAULT gen_random_uuid(),
    operation_revision bigint NOT NULL DEFAULT 1 CHECK (operation_revision>0),
    material bytea NOT NULL,
    PRIMARY KEY (owner_id,account_id,instruction),
    UNIQUE (owner_id,operation_key)
);
ALTER TABLE prevention.intended_effect ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.intended_effect FORCE ROW LEVEL SECURITY;
CREATE POLICY intended_account ON prevention.intended_effect USING
    (owner_id=access_owner() AND account_id=current_setting('hearts.account_id',true));
GRANT SELECT, INSERT (instruction,material), UPDATE (operation_revision,material)
    ON prevention.intended_effect TO hearts_app;

-- One sealed snapshot of the selected draft and its evidence, never the
-- raw mail, a session credential, or an approval. A retry cannot insert it again.
CREATE TABLE delegated_task (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    task_id text NOT NULL,
    proposal_id uuid NOT NULL,
    revision bigint NOT NULL,
    dependencies text[] NOT NULL,
    delegated_at timestamptz NOT NULL,
    sealed bytea,
    PRIMARY KEY (owner_id,task_id),
    UNIQUE (owner_id,proposal_id,revision)
);
ALTER TABLE delegated_task ENABLE ROW LEVEL SECURITY;
ALTER TABLE delegated_task FORCE ROW LEVEL SECURITY;
CREATE POLICY private_plan ON delegated_task USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, UPDATE (sealed) ON delegated_task TO hearts_app;

CREATE FUNCTION retire_plan() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    -- As in K06, wait for a claimed step before taking the snapshot that
    -- retires its wake. A concurrent K03 advance may publish a successor.
    PERFORM 1 FROM step_state WHERE wake_at IS NOT NULL AND task_id IN
        (SELECT task_id FROM delegated_task WHERE NEW.grant_id=ANY(dependencies)) FOR UPDATE;
    WITH retired AS (
        UPDATE delegated_task SET sealed=NULL WHERE NEW.grant_id=ANY(dependencies)
        RETURNING task_id
    )
    UPDATE step_state SET wake_at=NULL WHERE wake_at IS NOT NULL AND task_id IN (SELECT task_id FROM retired);
    RETURN NEW;
END
$$;
CREATE TRIGGER plan_on_withdraw AFTER UPDATE OF withdrawn_at ON access_grant
    FOR EACH ROW WHEN (NEW.withdrawn_at IS NOT NULL) EXECUTE FUNCTION retire_plan();
