-- A fresh read of unchanged values needs a new provider read ID. Store only
-- digests. Removing the checkpoint retires its read IDs in the same transaction.
CREATE TABLE google_read_receipt (
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    collection_id text NOT NULL,
    processing_id text NOT NULL,
    read_digest bytea NOT NULL,
    PRIMARY KEY (collection_id, processing_id, read_digest),
    FOREIGN KEY (collection_id, processing_id)
        REFERENCES google_read_state (collection_id, processing_id) ON DELETE CASCADE
);
ALTER TABLE google_read_receipt ENABLE ROW LEVEL SECURITY;
ALTER TABLE google_read_receipt FORCE ROW LEVEL SECURITY;
CREATE POLICY scoped_receipts ON google_read_receipt USING (access_scope(owner_id,account_id,agent_id));
GRANT INSERT, SELECT ON google_read_receipt TO hearts_app;
