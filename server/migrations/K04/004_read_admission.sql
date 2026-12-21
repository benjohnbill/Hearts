-- Existing pending requests may have reached the provider. Never replay them.
ALTER TABLE access_history ADD COLUMN admission text;
GRANT UPDATE (admission) ON access_history TO hearts_app;

-- Old processing grants lack evidence of the original inputs. Do not infer it.
ALTER TABLE access_grant ADD COLUMN dependencies jsonb;
