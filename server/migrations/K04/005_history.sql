ALTER TABLE access_history ADD COLUMN reply_deadline timestamptz;
GRANT UPDATE (reply_deadline) ON access_history TO hearts_app;
ALTER TABLE access_history DROP CONSTRAINT access_history_outcome_check;
ALTER TABLE access_history ADD CHECK (
    outcome IN ('prepared', 'blocked', 'unknown', 'pending', 'failed', 'succeeded')
);
-- Retire old preparations. A previously consumed intent has no reliable start evidence.
UPDATE access_history SET outcome = CASE WHEN admission IS NULL THEN 'unknown' ELSE 'blocked' END,
                          admission = NULL
WHERE outcome = 'pending';
