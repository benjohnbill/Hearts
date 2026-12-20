-- C05 supplies only the authorized Task and operation. Only the database
-- assigns the identity that connects the private gate to an attempt.
REVOKE INSERT ON operation_gate FROM hearts_app;
GRANT INSERT (task_id, operation_key) ON operation_gate TO hearts_app;
-- Old IDs were caller-supplied. Even a single surviving copy may be a
-- reassignment or restore. Rotate the gates, preserving unsent work. Retain
-- attempts and findings for audit, but sever their untrusted association.
UPDATE operation_gate SET binding_id = DEFAULT;
ALTER TABLE operation_gate ADD UNIQUE (binding_id);
UPDATE prevention.record SET binding_id = NULL WHERE kind = 'send';
