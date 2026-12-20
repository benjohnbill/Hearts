-- Like the K10 operation veto, this survives reassignment and business restore.
-- No Task, account or target details belong in the owner-wide gate.
CREATE TABLE prevention.missed_change (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    operation_key text NOT NULL CHECK (btrim(operation_key) <> ''),
    approval_id text NOT NULL CHECK (btrim(approval_id) <> ''),
    missed_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id, operation_key, approval_id)
);
ALTER TABLE prevention.missed_change ENABLE ROW LEVEL SECURITY;
ALTER TABLE prevention.missed_change FORCE ROW LEVEL SECURITY;
CREATE POLICY missed_owner ON prevention.missed_change TO hearts_app USING (
    owner_id = nullif(current_setting('hearts.owner_id', true), '')
);
GRANT SELECT, INSERT (operation_key, approval_id, missed_at) ON prevention.missed_change TO hearts_app;
