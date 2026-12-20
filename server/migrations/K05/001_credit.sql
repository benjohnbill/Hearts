-- A logical restore must not restore a previously spent balance.
CREATE TABLE prevention.credit_member (
    owner_id text PRIMARY KEY CHECK (btrim(owner_id) <> '')
);
ALTER TABLE prevention.credit_member ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.credit_member FORCE ROW LEVEL SECURITY;
CREATE POLICY own_membership ON prevention.credit_member FOR SELECT TO hearts_app
    USING (owner_id = current_setting('hearts.owner_id', true));
GRANT SELECT ON prevention.credit_member TO hearts_app;

CREATE TABLE prevention.credit (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    first_day date NOT NULL,
    starting_cents bigint NOT NULL CHECK (starting_cents >= 0),
    simulated boolean NOT NULL,
    available bigint CHECK (available >= 0),
    deducted bigint CHECK (deducted >= 0),
    expires_at timestamptz
);
ALTER TABLE prevention.credit ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.credit FORCE ROW LEVEL SECURITY;
CREATE POLICY member_credit ON prevention.credit FOR SELECT TO hearts_app
    USING (EXISTS (SELECT FROM prevention.credit_member));
GRANT SELECT ON prevention.credit TO hearts_app;

CREATE TABLE prevention.cost_entry (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    requester_id text NOT NULL DEFAULT current_setting('hearts.requester_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    attempt_id text NOT NULL CHECK (btrim(attempt_id) <> ''),
    day date NOT NULL,
    pool text NOT NULL CHECK (pool IN ('model', 'service', 'shared')),
    maximum integer NOT NULL CHECK (maximum BETWEEN 0 AND 800),
    terms jsonb NOT NULL,
    dependencies jsonb NOT NULL,
    dispatched boolean NOT NULL DEFAULT false,
    skipped boolean NOT NULL DEFAULT false CHECK (NOT skipped OR maximum = 0 AND NOT dispatched),
    spent integer CHECK (spent BETWEEN 0 AND maximum),
    PRIMARY KEY (owner_id, attempt_id)
);
ALTER TABLE prevention.cost_entry ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.cost_entry FORCE ROW LEVEL SECURITY;
CREATE POLICY private_entry ON prevention.cost_entry TO hearts_app USING (
    owner_id = current_setting('hearts.owner_id', true)
    AND requester_id = current_setting('hearts.requester_id', true)
    AND agent_id = current_setting('hearts.agent_id', true)
    AND account_id = current_setting('hearts.account_id', true)
);
GRANT SELECT, INSERT (attempt_id, day, pool, maximum, terms, dependencies, skipped), UPDATE (dispatched)
    ON prevention.cost_entry TO hearts_app;
GRANT UPDATE (spent) ON prevention.cost_entry TO hearts_reconciler;
CREATE POLICY one_way_entry ON prevention.cost_entry AS RESTRICTIVE FOR UPDATE TO hearts_app
    USING (NOT skipped AND spent IS NULL)
    WITH CHECK (dispatched OR spent IS NOT NULL);

-- No account, agent or other owner's entries are returned to the caller.
CREATE FUNCTION prevention.cost_totals(today date)
RETURNS TABLE (pool text, spent bigint, reserved bigint, team_spent bigint, team_reserved bigint)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT pool, coalesce(sum(spent) FILTER (WHERE applicable), 0),
           coalesce(sum(maximum) FILTER (WHERE applicable AND spent IS NULL), 0),
           coalesce(sum(spent), 0), coalesce(sum(maximum) FILTER (WHERE spent IS NULL), 0)
    FROM (
        SELECT pool, spent, maximum, pool = 'shared' OR
            (owner_id = current_setting('hearts.owner_id', true) AND day = today) AS applicable
        FROM prevention.cost_entry
    ) entries
    GROUP BY pool
$$;
REVOKE ALL ON FUNCTION prevention.cost_totals(date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION prevention.cost_totals(date) TO hearts_app;
