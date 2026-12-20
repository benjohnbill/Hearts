-- Earlier rows cannot establish the requester and assigned agent. Quarantine
-- them until C05 supplies an authorized binding. Owner-wide vetoes stay intact.
ALTER TABLE operation_gate
    ADD COLUMN requester_id text NOT NULL DEFAULT '',
    ADD COLUMN agent_id text NOT NULL DEFAULT '',
    DROP CONSTRAINT operation_gate_pkey;
ALTER TABLE operation_gate
    ALTER COLUMN requester_id SET DEFAULT current_setting('hearts.requester_id'),
    ALTER COLUMN agent_id SET DEFAULT current_setting('hearts.agent_id'),
    ADD PRIMARY KEY (owner_id, account_id, requester_id, agent_id, task_id, operation_key);
ALTER POLICY operation_scope ON operation_gate USING (
    owner_id = nullif(current_setting('hearts.owner_id', true), '')
    AND account_id = current_setting('hearts.account_id', true)
    AND requester_id = nullif(current_setting('hearts.requester_id', true), '')
    AND agent_id = nullif(current_setting('hearts.agent_id', true), '')
);
