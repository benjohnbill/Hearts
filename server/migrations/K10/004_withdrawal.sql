-- A suppression decision is not an acknowledgement from the transport.
-- Earlier withdrawals have no durable acknowledgement: repeat removal only.
ALTER TABLE prevention.delivery
    ADD COLUMN in_flight boolean NOT NULL DEFAULT false,
    ADD COLUMN removed boolean NOT NULL DEFAULT false;
GRANT UPDATE (in_flight, removed) ON prevention.delivery TO hearts_app;
