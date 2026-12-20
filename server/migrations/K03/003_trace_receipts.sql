-- The aggregate contains only H10 facts. Its opaque attempt is the idempotency key.
CREATE TABLE trace_receipt (
    attempt_id uuid PRIMARY KEY,
    trace_id uuid NOT NULL,
    stage text NOT NULL,
    software_version text NOT NULL,
    started_at timestamptz NOT NULL,
    ended_at timestamptz,
    outcome_class text NOT NULL,
    cost numeric,
    unit text NOT NULL
);

ALTER TABLE trace_receipt ENABLE ROW LEVEL SECURITY;
ALTER TABLE trace_receipt FORCE ROW LEVEL SECURITY;
CREATE POLICY record_receipt ON trace_receipt FOR INSERT TO hearts_app WITH CHECK (
    nullif(current_setting('hearts.requester_id', true), '') IS NOT NULL
    AND nullif(current_setting('hearts.owner_id', true), '') IS NOT NULL
    AND current_setting('hearts.account_id', true) IS NOT NULL
    AND nullif(current_setting('hearts.agent_id', true), '') IS NOT NULL
);
GRANT INSERT ON trace_receipt TO hearts_app;
