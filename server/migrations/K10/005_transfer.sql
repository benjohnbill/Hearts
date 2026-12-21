-- An incoming agent cannot select the outgoing agent's row. Move only an
-- exact, independently authorized, still-unattempted wake. Return no row data.
CREATE FUNCTION prevention.transfer_wake(
    wanted_id text, wanted_device text, wanted_reference text, wanted_proposal text,
    wanted_revision bigint, current_consent bigint, wanted_key text
) RETURNS boolean LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
    WITH moved AS (
        UPDATE prevention.delivery SET
            agent_id = current_setting('hearts.agent_id'), consent_version = current_consent
        WHERE owner_id = nullif(current_setting('hearts.owner_id', true), '')
            AND requester_id = nullif(current_setting('hearts.requester_id', true), '')
            AND account_id = current_setting('hearts.account_id', true)
            AND agent_id <> nullif(current_setting('hearts.agent_id', true), '')
            AND delivery_id = wanted_id AND dedup_key = wanted_key
            AND device = wanted_device AND reference = wanted_reference
            AND proposal_id = wanted_proposal AND revision = wanted_revision
            AND outcome IS NULL AND NOT withdrawn
        RETURNING 1
    ) SELECT EXISTS (SELECT FROM moved)
$$;
REVOKE ALL ON FUNCTION prevention.transfer_wake FROM PUBLIC;
GRANT EXECUTE ON FUNCTION prevention.transfer_wake TO hearts_app;
