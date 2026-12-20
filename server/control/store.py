"""Task control uses the requester session and the existing K10 serialization point."""
from contextlib import contextmanager, nullcontext
from copy import copy
from datetime import UTC, datetime
from hashlib import sha256
import json

from psycopg.types.json import Jsonb

from contracts import core, handoffs
from server import gates
from server.access import grants, sessions
from server.state import Database, TERMINAL, Transaction, now


def claim(database, scope, **assignment):
    """Lease via K03 only after retiring vetoed work, including restored wakes.

    Keep K03's scheduling semantics and trace accounting. An isolated view
    shares this transaction, never mutating a worker or another request.
    """
    with database.transaction(scope) as tx:
        gates.require(tx)
        tx.connection.execute("""UPDATE step_state s SET wake_at=NULL WHERE wake_at IS NOT NULL
            AND EXISTS (SELECT 1 FROM prevention.record WHERE
              (kind='stop' AND subject=s.task_id) OR
              (kind='cancel' AND subject=s.progress->>'operation_key'))""")
        view = copy(database)
        view.transaction = lambda _: nullcontext(tx)
        step = Database.claim(view, scope, **assignment)
        if step:
            # A concurrent cancellation in another scope must not return a lease.
            gates.require_active(tx, step['task_id'], step['operation_key'])
        return step


def routes(tx, task):
    return tx.connection.execute('''SELECT account_id,agent_id,grant_id FROM control_route WHERE task_id=%s
        UNION SELECT account_id,agent_id,grant_id FROM access_step WHERE task_id=%s''', (task, task)).fetchall()


def bind_task(tx, task, grant_ids):
    """Called inside the delegation transaction, including before any H07 exists."""
    if not task.strip() or not grant_ids or tx.scope.requester_id != tx.scope.owner_id:
        raise PermissionError
    for grant_id in set(grant_ids):
        grants.current(tx, grant_id)
        tx.connection.execute('''INSERT INTO control_route (task_id,grant_id)
            VALUES (%s,%s) ON CONFLICT DO NOTHING''', (task, grant_id))
    if set(routes(tx, task)) != {(tx.scope.account_id or '', tx.scope.agent_id, g) for g in grant_ids}:
        raise PermissionError


@contextmanager
def authorized(registry, creds, task):
    with registry.policies['authenticated'](creds) as (index, device):
        bindings = routes(index, task)
        if not bindings:
            raise PermissionError
        # A Task can span several accounts. Pin each in a stable order, in
        # one transaction. The owner-wide session lock is already held.
        scopes = sorted({(a, b) for a, b, _ in bindings})
        def select(account, agent):
            scope = index.scope._replace(account_id=account or None, agent_id=agent)
            registry.database.set_scope(index.connection, scope)
            return Transaction(index.connection, scope)

        for account, agent in scopes:
            gates.require(select(account, agent))
        if set(routes(index, task)) != set(bindings):
            raise PermissionError
        yield index, device, scopes, select
        registry.database.set_scope(index.connection, index.scope)
        sessions.recheck(index, device, creds)


def stop_envelope(tx, task, device):
    # This authority only permits the authenticated requester to veto their
    # own Task. No source access is needed, including on a replacement phone.
    expires, = tx.connection.execute("""SELECT expires_at
        FROM access_device WHERE device_id=%s""", (device,)).fetchone()
    grant = dict(consent_version=1, purpose='stop_task', audience=tx.scope.owner_id,
                 channel='app', allowed_fields=[], destination='control',
                 valid_from=now().isoformat(), valid_until=expires.isoformat())
    return dict(contract_version='1.2.0', required_extensions=[], owner_id=tx.scope.owner_id,
                requester_id=tx.scope.requester_id, device_session=device, roles=['owner'],
                agent_id=tx.scope.agent_id, task_id=task, grant=grant)


def valid_stop(tx, task, device, body):
    if body['agent_id'] != tx.scope.agent_id:
        return False
    expected = stop_envelope(tx, task, device)['grant']
    terms = body['grant']
    expected['valid_from'] = terms['valid_from']
    if (core.same_terms('Grant', terms, expected)
            and datetime.fromisoformat(terms['valid_from']) <= now() < datetime.fromisoformat(terms['valid_until'])):
        return True
    # Also accept the K01 envelope from a previously viewed H07. Matching
    # withdrawn terms authorizes no reads, only a stop by the Task requester.
    for account, agent, generation in routes(tx, task):
        if (account, agent) == (tx.scope.account_id or '', tx.scope.agent_id):
            row = tx.connection.execute('SELECT terms,revision FROM access_grant WHERE grant_id=%s',
                                        (generation,)).fetchone()
            if row and core.same_terms('Grant', terms, dict(row[0], consent_version=row[1])):
                return True
    return False


def confirmation(tx, task):
    row = tx.connection.execute("""SELECT recorded_at FROM prevention.record
        WHERE kind='stop' AND subject=%s""", (task,)).fetchone()
    if row:
        return dict(scope=dict(task_id=task), recorded_at=row[0].astimezone(UTC).isoformat())


def stop(index, device, scopes, select, task, body):
    core.validate('Stop', body)
    if (body['task_id'] != task or body['device_session'] != device or body['roles'] != ['owner']
            or any(body[k] != getattr(index.scope, k) for k in ('owner_id', 'requester_id'))
            or not any(valid_stop(select(*scope), task, device, body) for scope in scopes)):
        raise PermissionError
    gates._lock(index, 'task', task)
    if sorted({(a, b) for a, b, _ in routes(index, task)}) != scopes:
        raise ValueError('task routes changed')
    prior = confirmation(index, task)
    if not prior:
        gates.stop(index, task)
    saved = confirmation(index, task)
    if not saved:
        raise PermissionError
    for scope in scopes:
        tx = select(*scope)
        # Wait for any K03 advance already holding a lease row. A second
        # statement sees its committed successor at READ COMMITTED.
        tx.connection.execute('SELECT 1 FROM step_state WHERE task_id=%s AND wake_at IS NOT NULL FOR UPDATE',
                              (task,)).fetchall()
        tx.connection.execute('UPDATE step_state SET wake_at=NULL WHERE task_id=%s AND wake_at IS NOT NULL', (task,))
    response = dict(outcome='duplicate' if prior else 'received', confirmation=saved)
    core.validate('StopResponse', response)
    return response


def read(registry, index, device, scopes, select, task, *, evidence=False):
    stopped = confirmation(index, task)
    steps, findings, deadlines = [], [], []
    status = dict(task_id=task, stop=stopped, stopped=bool(stopped), steps=steps, restricted=False)
    for scope in scopes:
        tx = select(*scope)
        if 'stop_request' not in status:
            status['stop_request'] = stop_envelope(tx, task, device)
        permitted = {}
        for account, agent, key in routes(tx, task):
            if (account, agent) != scope:
                continue
            try:
                grant = grants.current(tx, key, device=device)['grant']
            except PermissionError:
                status['restricted'] = True
                continue
            deadlines.append(datetime.fromisoformat(grant['valid_until']))
            permitted[key] = grant
        for step, generation in tx.connection.execute('''SELECT step_id,grant_id FROM access_step
                WHERE task_id=%s AND account_id=%s AND agent_id=%s ORDER BY step_id''', (task, *scope)):
            if generation not in permitted:
                continue
            if evidence:
                findings.extend(row[0] for row in tx.connection.execute('''SELECT finding FROM control_result
                    WHERE task_id=%s AND step_id=%s ORDER BY state_revision''', (task, step)))
            else:
                envelope = dict(contract_version='1.2.0', required_extensions=[], device_session=device,
                                roles=['owner'], grant=permitted[generation], requester_id=tx.scope.requester_id,
                                owner_id=tx.scope.owner_id, agent_id=tx.scope.agent_id)
                steps.extend(tx.progress(task, step, envelope))
        supplement = registry.policies.get('plan_status')
        if not evidence and supplement and all(key in permitted for key, in tx.connection.execute(
                'SELECT grant_id FROM control_route WHERE task_id=%s AND account_id=%s AND agent_id=%s',
                (task, *scope))):
            status.update(supplement(tx, task))
    if deadlines and now() >= min(deadlines):
        raise PermissionError
    if evidence:
        if not deadlines:
            raise PermissionError
        return dict(task_id=task, results=findings, restricted=status['restricted'])
    status['unfinished'] = [s['step_id'] for s in steps if s['state'] not in TERMINAL]
    return status


def record_result(tx, record, *, session, authority):
    """Internal receiver only. Resolve H08 disclosures independently of the sender."""
    result = handoffs.receive('H08', record, session=session, authority=authority, now=now())
    tx._check(result)
    task, step, rev = (result[k] for k in ('task_id', 'step_id', 'state_revision'))
    bound = tx.connection.execute('''SELECT a.grant_id,s.progress FROM access_step a
        JOIN step_state s USING (owner_id,account_id,agent_id,task_id,step_id)
        WHERE task_id=%s AND step_id=%s AND state_revision=%s''', (task, step, rev)).fetchone()
    if not bound or any(result[k] != bound[1].get(k) for k in ('attempt_id', 'operation_key')):
        raise PermissionError
    if not core.same_terms('Grant', result['grant'], grants.current(tx, bound[0], device=session)['grant']):
        raise PermissionError
    finding = {k: result[k] for k in ('step_id', 'state_revision', 'verified_at', 'verdict', 'request_outcome',
                                      'expected_result', 'remaining_steps', 'unknown_reasons')}
    for field, key in [('actor_evidence', 'actor_id'), ('effect_count_evidence', 'count')]:
        item = result[field]
        finding[field] = {key: item[key], 'evidence_id': item['evidence_id']} if item else None
    attested = {k: result.get(k) for k in ('attempt_id', 'operation_key', 'receipt_ref',
                                           'observation', 'restricted_proof')}
    digest = sha256(json.dumps([finding, attested], sort_keys=True).encode()).digest()
    finding['basis'] = [k for k in ('observation', 'receipt_ref', 'restricted_proof') if k in result]
    if not tx.connection.execute('''INSERT INTO control_result (task_id,step_id,state_revision,finding,fingerprint)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''', (task, step, rev, Jsonb(finding), digest)).rowcount:
        saved, = tx.connection.execute('''SELECT fingerprint FROM control_result
            WHERE task_id=%s AND step_id=%s AND state_revision=%s''', (task, step, rev)).fetchone()
        if saved != digest:
            raise ValueError('conflicting result')


def report(tx, task, issue):
    row = tx.connection.execute('''INSERT INTO control_issue (task_id,report_id,category,recorded_at)
        VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING''', (task, issue.report_id, issue.category, now()))
    category, stamp = tx.connection.execute('''SELECT category,recorded_at FROM control_issue
        WHERE task_id=%s AND report_id=%s''', (task, issue.report_id)).fetchone()
    if category != issue.category:
        raise ValueError('conflicting report')
    return dict(report_id=str(issue.report_id), recorded_at=stamp.isoformat(),
                outcome='received' if row.rowcount else 'duplicate')
