"""Project credit in whole US cents. All runtime work uses the caller's K03 transaction."""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from contracts import core, handoffs
from server import gates
from server.gates import Ref, require
from server.state import now


class Denied(PermissionError):
    """Abort the caller's claim transaction; no dispatch is authorized."""


class _Unfunded(Denied):
    """Budget refusal, distinct from a stale assignment or invalid authority."""


@dataclass(frozen=True, kw_only=True)
class Call:
    attempt_id: str
    task_id: str
    step_id: str
    operation_key: str
    operation_revision: int
    maximum_cents: int | None
    pool: str
    purpose: str
    use_by: datetime
    bounded: bool
    simulated: bool
    approval_id: str | None = None
    approved_at: str | None = None


def _approved_cents(cost):
    # H05/H06 zero-cost fixtures include KRW. Never infer an exchange rate.
    amount = cost['amount']
    if not _cents(amount) or (amount and cost['unit'] != 'USD-cent'):
        raise Denied('unknown maximum in US cents')
    return amount


def for_change(plan, approval, *, attempt_id, bounded, simulated):
    """C06/C07: use only already-authorized H05 and H06, not as authority."""
    handoffs.validate('H05', plan)
    core.validate('H06', approval)
    step = next((s for s in plan['steps'] if s['step_id'] == approval['step_id']), None)
    change = approval['change']
    if (not step or any(approval[k] != plan[k] for k in ('task_id', 'owner_id', 'requester_id', 'agent_id'))
            or any(approval[k] != step[k] for k in ('operation_key', 'operation_revision', 'intent'))
            or step['target']['account_id'] != change['account_id'] or step['cost'] != change['cost']):
        raise Denied('changed operation or cost')
    return Call(attempt_id=attempt_id, task_id=plan['task_id'], step_id=step['step_id'],
                operation_key=step['operation_key'], operation_revision=step['operation_revision'],
                maximum_cents=_approved_cents(step['cost']), pool='service', purpose='operation',
                use_by=min(datetime.fromisoformat(approval['approved_at']) + timedelta(minutes=10),
                           datetime.fromisoformat(approval['expires_at']), datetime.fromisoformat(approval['grant']['valid_until'])),
                bounded=bounded, simulated=simulated, approval_id=approval['approval_id'],
                approved_at=approval['approved_at'])


def _terms(call):
    return Jsonb(dict(asdict(call), use_by=call.use_by.isoformat()))


def _cents(value):
    return type(value) is int and 0 <= value < 2**63


def initialize(connection, *, first_day, owners, starting_cents, simulated):
    """Funding operator only. No app role may start or renew a period."""
    if not _cents(starting_cents) or type(simulated) is not bool:
        raise ValueError('invalid funding')
    if len(owners) != 4 or len(set(owners)) != 4:
        raise ValueError('four distinct owners required')
    with connection.transaction():
        connection.execute("""
            INSERT INTO prevention.credit(first_day, starting_cents, simulated)
            VALUES (%s, %s, %s)
        """, (first_day, starting_cents, simulated))
        connection.execute('INSERT INTO prevention.credit_member SELECT unnest(%s::text[])', (list(owners),))


def _project_lock(connection):
    connection.execute("SELECT pg_advisory_xact_lock(hashtextextended('hearts.credit', 2))")


def refresh(connection, *, evidence_revision, available_cents, deducted_cents, expires_at, owner_confirmed,
            isolated, spillover_blocked, bedrock_eligible, services_eligible):
    """Operator attestation: AWS balance net of exactly deducted_cents of settled usage.

    The operator assigns a strictly increasing revision at observation, not delivery,
    including withdrawals. A stale or duplicate observation cannot change the ledger.
    Only include eligible credits, never cash. Use the earliest evidence or credit
    expiry. If pending charges cannot be reconciled, withdraw confirmation.
    """
    if not _cents(evidence_revision) or evidence_revision == 0:
        raise ValueError('invalid evidence revision')
    with connection.transaction():
        _project_lock(connection)
        confirmed = all(flag is True for flag in (owner_confirmed, isolated, spillover_blocked,
                                                  bedrock_eligible, services_eligible))
        settled, = connection.execute('SELECT coalesce(sum(spent), 0) FROM prevention.cost_entry').fetchone()
        if not (confirmed and _cents(available_cents) and _cents(deducted_cents)
                and deducted_cents <= settled and isinstance(expires_at, datetime)
                and expires_at.utcoffset() is not None and expires_at > now()):
            available_cents = deducted_cents = expires_at = None
        return connection.execute("""
            UPDATE prevention.credit SET available = %s, deducted = %s, expires_at = %s, evidence_revision = %s
            WHERE evidence_revision < %s
        """, (available_cents, deducted_cents, expires_at, evidence_revision, evidence_revision)).rowcount == 1


def summary(connection, *, user_days, completions):
    """Operator Q10 report for the period. Denominators come from independent observations."""
    if not _cents(user_days) or not _cents(completions):
        raise ValueError('invalid observation count')
    spent = dict(model=0, service=0, shared=0)
    reserved = 0
    with connection.transaction():
        _project_lock(connection)
        credit = connection.execute('SELECT simulated, expires_at FROM prevention.credit').fetchone()
        funding = 'unknown'
        if credit and credit[1] and now() < credit[1]:
            funding = 'simulated' if credit[0] else 'verified'
        for pool, confirmed, outstanding in connection.execute("""
            SELECT pool, coalesce(sum(spent), 0), coalesce(sum(maximum) FILTER (WHERE spent IS NULL), 0)
            FROM prevention.cost_entry GROUP BY pool
        """):
            spent[pool] = confirmed
            reserved += outstanding
    total = sum(spent.values())
    return {'funding': funding, 'cash_cents': 0,
            'spent_cents': spent, 'reserved_cents': reserved,
            'per_user_day_cents': total / user_days if user_days else None,
            'per_completion_cents': total / completions if completions else None}


def _lock(tx, refs):
    require(tx, *refs)
    # One project, not one budget per Connected account. Read in a fresh
    # statement after acquiring the lock so READ COMMITTED sees the winner.
    _project_lock(tx.connection)
    return now().astimezone(ZoneInfo('Asia/Seoul'))


def _report(tx, instant):
    day = instant.date()
    row = tx.connection.execute("""
        SELECT starting_cents, simulated, available, deducted, first_day, expires_at FROM prevention.credit
    """).fetchone()
    if not row:
        report = {'contract_version': '1.0.0', 'required_extensions': [], 'funding': 'unknown', 'cash_cents': 0}
        for pool in ('model', 'service', 'shared'):
            report[pool] = dict(limit_cents=0, spent_cents=0, reserved_cents=0,
                                remaining_cents=None, next_eligible_at=None)
        return report, None
    starting, simulated, available, deducted, first_day, expires_at = row
    totals = {pool: amounts for pool, *amounts in tx.connection.execute(
        'SELECT * FROM prevention.cost_totals(%s)', (day,))}
    spent_total = sum(amounts[2] for amounts in totals.values())
    held_total = sum(amounts[3] for amounts in totals.values())
    current = (first_day <= day < first_day + timedelta(days=30) and expires_at is not None
               and instant < expires_at and deducted <= spent_total)
    free = min(starting, available + deducted) - spent_total - held_total if current else None
    funding = ('simulated' if simulated else 'verified') if current else 'unknown'
    report = {'contract_version': '1.0.0', 'required_extensions': [], 'funding': funding, 'cash_cents': 0}
    model_cap = min(starting, 6000)
    for pool, limit, cap in (('model', model_cap // 120, model_cap), ('service', 10, 1200), ('shared', 800, 800)):
        spent, held, team_spent, team_held = totals.get(pool, (0, 0, 0, 0))
        tomorrow = datetime.combine(day + timedelta(days=1), datetime.min.time(), instant.tzinfo)
        resets = (current and pool != 'shared' and spent + held == limit and limit > 0
                  and team_spent + team_held < cap and free > 0 and tomorrow < expires_at
                  and tomorrow.date() < first_day + timedelta(days=30))
        report[pool] = {'limit_cents': limit, 'spent_cents': spent, 'reserved_cents': held,
                        'remaining_cents': max(0, min(limit - spent - held, cap - team_spent - team_held, free))
                        if current else None, 'next_eligible_at': tomorrow.isoformat() if resets else None}
    return report, free


def allowance(tx, *refs):
    if tx.scope.owner_id != tx.scope.requester_id:
        raise Denied('personal allowance')
    report, _ = _report(tx, _lock(tx, refs))
    report['affected_steps'] = []
    grants = [ref for ref in refs if ref.kind == 'revoke']
    if grants:
        for terms, day, dependencies in tx.connection.execute("""
            SELECT terms, day, dependencies FROM prevention.cost_entry
            WHERE skipped AND dependencies @> %s ORDER BY day, attempt_id
        """, (Jsonb(grants),)):
            try:
                require(tx, *(Ref(*ref) for ref in dependencies))
            except PermissionError:
                continue
            report['affected_steps'].append(dict(day=day.isoformat(), status='skipped', **terms))
    return report


def _check(tx, call, refs):
    if not any(ref.kind == 'revoke' for ref in refs):
        raise Denied('missing grant generation')
    instant = _lock(tx, refs)
    report, free = _report(tx, instant)
    if (type(call.simulated) is not bool or not isinstance(call.use_by, datetime)
            or call.use_by.utcoffset() is None or instant >= call.use_by
            or call.pool not in ('model', 'service', 'shared')
            or call.purpose not in ('exploration', 'generation', 'verification', 'operation')
            or (call.purpose == 'generation' and call.pool != 'model')
            or (call.pool == 'shared' and call.purpose == 'exploration')):
        raise Denied('invalid call')
    if call.approval_id is not None:
        if not call.approved_at or datetime.fromisoformat(call.approved_at) > instant:
            raise Denied('approval not current')
        if tx.connection.execute("""
            SELECT 1 FROM prevention.missed_change WHERE operation_key = %s
            AND (approval_id = %s OR missed_at >= %s::timestamptz)
        """, (call.operation_key, call.approval_id, call.approved_at)).fetchone():
            raise Denied('missed change requires fresh approval')
    if (report['funding'] != ('simulated' if call.simulated else 'verified')
            or not _cents(call.maximum_cents) or call.bounded is not True or free < 0):
        raise _Unfunded('unfunded or unbounded call')
    return instant.date(), report


def claim_change(tx, call: Call, *refs, claim):
    """C07: claim(tx) must conditionally update the operation and return True.

    On False commit the outer transaction to record the missed change; no claim
    or hold survives. On True recheck at dispatch. Never call a provider here.
    """
    if not call.approval_id:
        raise Denied('missing change approval')
    # Locks acquired inside a savepoint disappear on rollback. Pin both the
    # account and project in the outer transaction before making the claim.
    _lock(tx, refs)
    try:
        with tx.connection.transaction():
            if claim(tx) is not True:
                raise Denied('operation not claimed')
            _reserve(tx, call, refs)
    except _Unfunded:
        _skip(tx, call, refs)
        return False
    return True


def reserve(tx, call: Call, *refs):
    """Non-change calls only. Approved changes must use claim_change."""
    if call.approval_id is not None:
        raise Denied('conditional change claim required')
    _reserve(tx, call, refs)


def _reserve(tx, call, refs):
    day, report = _check(tx, call, refs)
    if call.maximum_cents > report[call.pool]['remaining_cents']:
        raise _Unfunded('allowance exceeded')
    if not tx.connection.execute("""
        INSERT INTO prevention.cost_entry (attempt_id, day, pool, maximum, terms, dependencies)
        VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING
    """, (call.attempt_id, day, call.pool, call.maximum_cents, _terms(call), Jsonb(sorted(refs)))).rowcount:
        raise Denied('attempt already held')


def skip(tx, call: Call, *refs):
    """Record a skipped non-change run. Changes are recorded by claim_change."""
    if call.approval_id is not None:
        raise Denied('conditional change claim required')
    _skip(tx, call, refs)


def _skip(tx, call, refs):
    instant = _lock(tx, refs)
    day = instant.date()
    if call.approval_id is not None:
        tx.connection.execute("""
            INSERT INTO prevention.missed_change (operation_key, approval_id, missed_at)
            VALUES (%s, %s, %s) ON CONFLICT DO NOTHING
        """, (call.operation_key, call.approval_id, instant))
    terms = dict(task_id=call.task_id, step_id=call.step_id, purpose=call.purpose, pool=call.pool)
    if not tx.connection.execute("""
        INSERT INTO prevention.cost_entry (attempt_id, day, pool, maximum, terms, dependencies, skipped)
        VALUES (%s, %s, %s, 0, %s, %s, true) ON CONFLICT DO NOTHING
    """, (call.attempt_id, day, call.pool, Jsonb(terms), Jsonb(sorted(refs)))).rowcount:
        raise Denied('attempt already recorded')


def dispatch(tx, call: Call, *refs, approval=None):
    """Recheck the hold after all caller authority checks. Commit before the provider call."""
    day, _ = _check(tx, call, refs)
    if approval is not None:
        core.validate('H06', approval)
        if (any(approval[k] != getattr(call, k) for k in ('approval_id', 'approved_at', 'task_id', 'step_id',
                                                          'operation_key', 'operation_revision'))
                or _approved_cents(approval['change']['cost']) != call.maximum_cents
                or Ref('session', approval['device_session']) not in refs):
            raise Denied('approval mismatch')
    elif call.approval_id is not None:
        raise Denied('missing approval')
    if not tx.connection.execute("""
        UPDATE prevention.cost_entry SET dispatched = true
        WHERE attempt_id = %s AND day = %s AND terms = %s AND dependencies = %s
          AND NOT skipped AND NOT dispatched AND spent IS NULL
    """, (call.attempt_id, day, _terms(call), Jsonb(sorted(refs)))).rowcount:
        raise Denied('no matching unused hold')
    if approval is not None:
        gates.dispatch(tx, approval, call.attempt_id, *refs)


def settle(tx, attempt_id, confirmed_cents, *refs):
    """Apply independent billing proof as hearts_reconciler, never reopen source access.

    The original generation references identify the charge; they are not used
    for a read or dispatch. Keep both account and funding locks through commit.
    """
    _lock(tx, ())
    if confirmed_cents is None:
        return
    if not _cents(confirmed_cents) or not tx.connection.execute("""
        UPDATE prevention.cost_entry SET spent = %s
        WHERE attempt_id = %s AND spent IS NULL AND %s BETWEEN 0 AND maximum AND dependencies = %s
    """, (confirmed_cents, attempt_id, confirmed_cents, Jsonb(sorted(refs)))).rowcount:
        raise Denied('no matching hold')
