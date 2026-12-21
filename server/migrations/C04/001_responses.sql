-- Bind each displayed revision to C02's actual K07 processing generations.
-- Reauthorizing the same sources cannot make a previous answer current.
ALTER TABLE calendar_intervention ADD COLUMN processing_grants text[];
CREATE FUNCTION bind_proposal_grants() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.decision='notify_now' THEN
        NEW.processing_grants := ARRAY(
            SELECT e.grant_id FROM calendar_refresh r
            CROSS JOIN LATERAL unnest(r.reads) WITH ORDINALITY AS ids(id,n)
            LEFT JOIN evidence_read e ON e.read_id=ids.id AND e.purpose='compare'
                AND (e.owner_id,e.account_id,e.agent_id)=(r.owner_id,r.account_id,r.agent_id)
            WHERE (r.owner_id,r.account_id,r.agent_id,r.opportunity_id,r.binding)
                =(NEW.owner_id,NEW.account_id,NEW.agent_id,NEW.opportunity_id,NEW.binding)
            ORDER BY ids.n);
        IF TG_OP='UPDATE' AND OLD.processing_grants IS NOT NULL
           AND NEW.processing_grants IS DISTINCT FROM OLD.processing_grants THEN
            NEW.proposal_revision := GREATEST(NEW.proposal_revision,OLD.proposal_revision+1);
        END IF;
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER proposal_generation BEFORE INSERT OR UPDATE ON calendar_intervention
    FOR EACH ROW EXECUTE FUNCTION bind_proposal_grants();
-- Backfill existing C03 decisions before serving an upgraded database.
UPDATE calendar_intervention SET decision=decision WHERE decision='notify_now';

-- As with access_step, a routing hint is never evidence or authority.
CREATE TABLE proposal_route (
    owner_id text NOT NULL,
    proposal_id uuid NOT NULL,
    account_id text NOT NULL,
    agent_id text NOT NULL,
    PRIMARY KEY (owner_id,proposal_id)
);
INSERT INTO proposal_route SELECT owner_id,proposal_id,account_id,agent_id FROM calendar_intervention;
ALTER TABLE proposal_route ENABLE ROW LEVEL SECURITY;
ALTER TABLE proposal_route FORCE ROW LEVEL SECURITY;
CREATE POLICY own_routes ON proposal_route USING (owner_id = access_owner())
    WITH CHECK (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON proposal_route TO hearts_app;

CREATE FUNCTION route_proposal() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO proposal_route VALUES (NEW.owner_id, NEW.proposal_id, NEW.account_id, NEW.agent_id);
    RETURN NEW;
END
$$;
CREATE TRIGGER index_proposal AFTER INSERT ON calendar_intervention
    FOR EACH ROW EXECUTE FUNCTION route_proposal();

-- An acknowledgment is not a Task or an Action approval. Keep previous
-- decisions across logical restores, without a session, title or mail body.
CREATE TABLE prevention.response_receipt (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    response_key bytea NOT NULL,
    signature bytea NOT NULL,
    PRIMARY KEY (owner_id,response_key)
);
ALTER TABLE prevention.response_receipt ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.response_receipt FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped_receipt ON prevention.response_receipt
    USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON prevention.response_receipt TO hearts_app;

CREATE TABLE prevention.proposal_response (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    proposal_id uuid NOT NULL,
    revision bigint NOT NULL CHECK (revision > 0),
    response_key bytea NOT NULL,
    scope text NOT NULL,
    responded_at timestamptz NOT NULL,
    choice text NOT NULL CHECK (choice IN ('accept','approve','reject_once','later','edit','block_topic')),
    recorded_at timestamptz NOT NULL,
    wake_at timestamptz,
    PRIMARY KEY (owner_id,response_key),
    FOREIGN KEY (owner_id,response_key) REFERENCES prevention.response_receipt,
    UNIQUE (owner_id,account_id,agent_id,proposal_id,revision),
    CHECK ((choice = 'later') = (wake_at IS NOT NULL))
);
ALTER TABLE prevention.proposal_response ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.proposal_response FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped_response ON prevention.proposal_response
    USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT ON prevention.proposal_response TO hearts_app;

-- The only draft content here is the owner's encrypted time correction.
-- It cannot follow a change of evidence or survive a grant withdrawal.
CREATE TABLE proposal_edit (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    proposal_id uuid NOT NULL,
    sources bytea NOT NULL,
    grants text[] NOT NULL,
    sealed bytea NOT NULL,
    PRIMARY KEY(owner_id,account_id,agent_id,proposal_id)
);
ALTER TABLE proposal_edit ENABLE ROW LEVEL SECURITY;
ALTER TABLE proposal_edit FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped_edit ON proposal_edit USING (access_scope(owner_id,account_id,agent_id));
GRANT SELECT, INSERT, UPDATE, DELETE ON proposal_edit TO hearts_app;
CREATE FUNCTION discard_proposal_edit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_TABLE_NAME='access_grant' THEN
        DELETE FROM proposal_edit WHERE NEW.grant_id=ANY(grants);
    ELSE
        DELETE FROM proposal_edit WHERE proposal_id=NEW.proposal_id
            AND (NEW.decision='suppress' OR sources IS DISTINCT FROM NEW.sources
                 OR NEW.processing_grants IS DISTINCT FROM OLD.processing_grants);
    END IF;
    RETURN NEW;
END
$$;
CREATE TRIGGER edit_on_withdraw AFTER UPDATE OF withdrawn_at ON access_grant
    FOR EACH ROW WHEN (NEW.withdrawn_at IS NOT NULL) EXECUTE FUNCTION discard_proposal_edit();
CREATE TRIGGER edit_on_replacement AFTER UPDATE ON calendar_intervention
    FOR EACH ROW EXECUTE FUNCTION discard_proposal_edit();
