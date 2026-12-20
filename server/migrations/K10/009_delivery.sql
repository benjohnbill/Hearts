REVOKE EXECUTE ON FUNCTION prevention.transfer_wake FROM hearts_app;
GRANT EXECUTE ON FUNCTION prevention.transfer_wake TO hearts_presenter;

-- An earlier acknowledgement may predate a delayed wake. Reopen removal only.
UPDATE prevention.delivery SET removed = false WHERE withdrawn AND removed AND outcome = 'unknown';
