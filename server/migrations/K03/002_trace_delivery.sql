-- A trace without a receipt remains available to inspect, never as a business wake.
ALTER TABLE step_state ADD COLUMN trace_pending boolean NOT NULL DEFAULT false;
GRANT UPDATE (trace_pending) ON step_state TO hearts_app;
CREATE INDEX pending_trace ON step_state ((trace->>'trace_id')) WHERE trace_pending;
