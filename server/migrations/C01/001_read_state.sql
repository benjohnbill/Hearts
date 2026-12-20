-- Each grant generation is already scoped to one source, account, purpose and field set.
CREATE TABLE google_read_state (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    collection_id text NOT NULL REFERENCES access_grant(grant_id),
    processing_id text NOT NULL REFERENCES access_grant(grant_id),
    epoch bigint NOT NULL DEFAULT 0,
    next_check timestamptz,
    last_complete timestamptz,
    last_revision numeric(20,0),
    deleted boolean NOT NULL DEFAULT false,
    gap text,
    history_gap text,
    sealed bytea,
    PRIMARY KEY (collection_id, processing_id)
);
ALTER TABLE google_read_state ENABLE ROW LEVEL SECURITY;
ALTER TABLE google_read_state FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped_reads ON google_read_state USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, UPDATE, DELETE ON google_read_state TO hearts_app;

-- A withdrawal is effective in the same transaction, even if no reader is running.
CREATE FUNCTION google_forget_read() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM google_read_state WHERE collection_id = NEW.grant_id OR processing_id = NEW.grant_id;
    RETURN NEW;
END
$$;
CREATE TRIGGER google_forget_read AFTER UPDATE OF withdrawn_at ON access_grant
    FOR EACH ROW WHEN (NEW.withdrawn_at IS NOT NULL) EXECUTE FUNCTION google_forget_read();
