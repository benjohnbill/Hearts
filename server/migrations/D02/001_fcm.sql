-- One FCM address per signed-in device. The address routes a wake, it grants nothing.
CREATE TABLE fcm_registration (
    requester_id text NOT NULL DEFAULT current_setting('hearts.requester_id'),
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    device_session text NOT NULL CHECK (btrim(device_session) <> ''),
    address text NOT NULL CHECK (length(address) BETWEEN 1 AND 4096),
    registered_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id, device_session)
);
ALTER TABLE fcm_registration ENABLE ROW LEVEL SECURITY;
ALTER TABLE fcm_registration FORCE ROW LEVEL SECURITY;
CREATE POLICY own_registration ON fcm_registration TO hearts_app USING (
    requester_id = nullif(current_setting('hearts.requester_id', true), '')
    AND owner_id = nullif(current_setting('hearts.owner_id', true), '')
    AND owner_id = requester_id
);
GRANT SELECT, INSERT, UPDATE (address, registered_at) ON fcm_registration TO hearts_app;

-- Resolve an opaque wake reference to the scope of its delivery row. Written in
-- the transaction that enqueues the K10 delivery, readable only by the owner.
CREATE TABLE fcm_route (
    requester_id text NOT NULL DEFAULT current_setting('hearts.requester_id'),
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    reference text NOT NULL CHECK (btrim(reference) <> ''),
    delivery_id text NOT NULL,
    device_session text NOT NULL,
    account_id text NOT NULL,
    agent_id text NOT NULL,
    PRIMARY KEY (owner_id, reference)
);
ALTER TABLE fcm_route ENABLE ROW LEVEL SECURITY;
ALTER TABLE fcm_route FORCE ROW LEVEL SECURITY;
CREATE POLICY own_route ON fcm_route TO hearts_app USING (
    requester_id = nullif(current_setting('hearts.requester_id', true), '')
    AND owner_id = nullif(current_setting('hearts.owner_id', true), '')
);
GRANT SELECT, INSERT ON fcm_route TO hearts_app;

-- What the device reported. Separate from the transport outcome and from any
-- independent receiver: acceptance by FCM is not display.
CREATE TABLE fcm_receipt (
    requester_id text NOT NULL DEFAULT current_setting('hearts.requester_id'),
    owner_id text NOT NULL DEFAULT current_setting('hearts.owner_id'),
    account_id text NOT NULL DEFAULT current_setting('hearts.account_id'),
    agent_id text NOT NULL DEFAULT current_setting('hearts.agent_id'),
    reference text NOT NULL,
    device_session text NOT NULL,
    event text NOT NULL CHECK (event IN ('displayed', 'suppressed', 'opened', 'list_only', 'withdrawn')),
    recorded_at timestamptz NOT NULL,
    PRIMARY KEY (owner_id, requester_id, account_id, reference, event)
);
ALTER TABLE fcm_receipt ENABLE ROW LEVEL SECURITY;
ALTER TABLE fcm_receipt FORCE ROW LEVEL SECURITY;
CREATE POLICY own_receipt ON fcm_receipt TO hearts_app USING (
    requester_id = nullif(current_setting('hearts.requester_id', true), '')
    AND owner_id = nullif(current_setting('hearts.owner_id', true), '')
    AND account_id = current_setting('hearts.account_id', true)
    AND agent_id = nullif(current_setting('hearts.agent_id', true), '')
);
GRANT SELECT, INSERT ON fcm_receipt TO hearts_app;

-- The transport runs after the K10 outbox has checked the device under its own
-- scope and has no row scope of its own. Return only the address, never a row.
CREATE FUNCTION fcm_address(wanted_device text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT address FROM public.fcm_registration WHERE device_session = wanted_device
$$;
REVOKE ALL ON FUNCTION fcm_address FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fcm_address TO hearts_app;

-- FCM acceptance of a removal message proves nothing. Only the device's own
-- report that it removed the alert for this reference makes suppression terminal.
CREATE FUNCTION fcm_removed(wanted_device text, wanted_reference text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT EXISTS (SELECT FROM public.fcm_receipt WHERE device_session = wanted_device
                   AND reference = wanted_reference AND event = 'withdrawn')
$$;
REVOKE ALL ON FUNCTION fcm_removed FROM PUBLIC;
GRANT EXECUTE ON FUNCTION fcm_removed TO hearts_app;
