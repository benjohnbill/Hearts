-- Legacy rows were writable by any application session. Keep the attempts
-- locked until C08 reattests; no receipt belongs in the prevention store.
TRUNCATE prevention.terminal;
ALTER TABLE prevention.terminal DROP COLUMN proof_ref;
REVOKE INSERT ON prevention.terminal FROM hearts_app;
DROP POLICY owner_outcome ON prevention.terminal;
CREATE POLICY owner_outcome ON prevention.terminal FOR SELECT TO hearts_app USING (
    owner_id = nullif(current_setting('hearts.owner_id', true), '')
);
CREATE POLICY original_attempt ON prevention.terminal FOR INSERT TO hearts_reconciler WITH CHECK (
    owner_id = nullif(current_setting('hearts.owner_id', true), '')
    AND EXISTS (
        SELECT FROM prevention.record r JOIN public.operation_gate g ON g.binding_id = r.binding_id
        WHERE r.kind = 'send' AND r.subject = terminal.operation_key AND g.operation_key = r.subject
            AND r.attempt_id = terminal.attempt_id AND r.recorded_at <= terminal.recorded_at
    )
);
GRANT INSERT (operation_key, attempt_id, recorded_at) ON prevention.terminal TO hearts_reconciler;
