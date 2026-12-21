"""The prevention record, withdrawal, revision and H09 pending notice commit together."""
from contracts import handoffs
from server.access import grants, sessions
from server.gates import Ref, require
from server.state import Transaction, now


def revoke(tx, generation):
    require(tx)
    row = tx.connection.execute('''
        UPDATE access_grant SET withdrawn_at = %s, sealed = NULL
        WHERE grant_id = %s AND withdrawn_at IS NULL
        RETURNING source_ref, terms->>'destination', operation
    ''', (now(), generation)).fetchone()
    if not row:
        raise PermissionError
    if row[2] == 'supplied':
        tx.connection.execute('DELETE FROM access_item WHERE grant_id = %s', (generation,))
    revision = sessions.withdraw(tx, Ref('revoke', generation), *row)
    return dict(revision=revision, revoked=generation, provider_cancellation='unconfirmed')


def disconnect(database, tx, confirmed):
    """The account lock covers all agents. Reject a changed impact preview atomically."""
    agents = tx.connection.execute('SELECT agent_id FROM access_route WHERE account_id = %s',
                                   (tx.scope.account_id,)).fetchall()
    affected = set()
    revisions = []
    for agent, in agents:
        scope = tx.scope._replace(agent_id=agent)
        database.set_scope(tx.connection, scope)
        scoped = Transaction(tx.connection, scope)
        affected.update(item['grant_id'] for item in grants.all_current(scoped))
        for generation, in tx.connection.execute('SELECT grant_id FROM access_grant WHERE withdrawn_at IS NULL'):
            revisions.append(revoke(scoped, generation)['revision'])
    database.set_scope(tx.connection, tx.scope)
    if not revisions or affected != set(confirmed):
        raise PermissionError
    return dict(account_id=tx.scope.account_id, revisions=revisions,
                provider_cancellation='unconfirmed', cleanup='pending')


def pending_changes(tx, device, *, credentials):
    sessions.recheck(tx, device, credentials)
    owner = tx.scope.owner_id
    until, = tx.connection.execute('SELECT expires_at FROM access_device WHERE device_id = %s', (device,)).fetchone()
    notices = []
    for revision, generation, source, destination, category, timestamp in tx.connection.execute('''
        SELECT revision, subject, source_ref, destination, category, effective_at
        FROM access_change WHERE NOT delivered ORDER BY revision
    '''):
        # The control Grant permits only the notice, not the revoked data.
        grant = dict(consent_version=revision, purpose='notify_revocation', audience='control',
                     channel='internal', allowed_fields=[], destination='control',
                     valid_from=timestamp.isoformat(), valid_until=until.isoformat())
        subject = dict(owner_id=owner, account_id=tx.scope.account_id, source_ref=source, source_revision=revision)
        identity = dict(owner_id=owner, requester_id=owner, agent_id=tx.scope.agent_id, roles=['owner'])
        affected = dict(subject=subject, destination=destination, consent_version=revision,
                        scope=[category], changes=['revoke'], evidence_ids=[])
        authority = dict(identity, device_sessions=[device], grants=[grant], accounts=[tx.scope.account_id],
                         purposes={'H09': ['notify_revocation']}, grant_changes={generation: affected})
        record = dict(identity, handoff='H09', contract_version='1.2.0', required_extensions=[], grant=grant,
                      device_session=device, initiator_id=owner, grant_id=generation, subject=subject,
                      destination=destination, consent_version=revision, effective_at=timestamp.isoformat(),
                      change='revoke', scope=[category], invalidated_evidence_ids=[])
        handoffs.validate('H09', record)
        notices.append((record, authority))
    return notices


def acknowledge_change(tx, device, revision, *, credentials):
    sessions.recheck(tx, device, credentials)
    if not tx.connection.execute('UPDATE access_change SET delivered = true WHERE revision = %s', (revision,)).rowcount:
        raise PermissionError
