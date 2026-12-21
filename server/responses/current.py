"""Resolve an opaque reference, then recheck the applied evidence under the account lock."""
from contextlib import contextmanager
import json
from uuid import UUID

from contracts import core
from server.access import sessions
from server.calendar.decision.module import _keys, _state
from server.calendar.decision.proposal import intervention, proposal
from server.calendar.evidence.compare import compare
from server.calendar.evidence.module import Refresh
from server.evidence.access import resolve
from server.state import now


class Missing(Exception):
    pass


class Stale(Exception):
    pass


@contextmanager
def scoped(registry, creds, key):
    with registry.policies['authenticated'](creds) as (index, _):
        try:
            identity = UUID(key)
        except ValueError:
            raise Missing from None
        route = index.connection.execute('''SELECT account_id,agent_id FROM proposal_route
            WHERE proposal_id=%s''', (identity,)).fetchone()
        if not route or str(identity) != key:
            raise Missing
    with sessions.scoped(registry.database, creds, *route) as (tx, device):
        yield tx, device


def current(registry, tx, device, creds, key):
    card, dependencies, _, _ = verified(registry, tx, device, creds, key)
    return card, dependencies


def verified(registry, tx, device, creds, key):
    """Keep the exact comparison available to in-transaction policy checks only."""
    # Use the grant order bound to the displayed revision, never a caller's list.
    row = tx.connection.execute('''SELECT r.opportunity_id,r.generation,r.refresh_id,
            r.binding,r.delivery,r.reads,i.processing_grants
        FROM calendar_intervention i JOIN calendar_refresh r
          USING (owner_id,account_id,agent_id,opportunity_id)
        WHERE i.proposal_id=%s AND i.binding=r.binding AND (i.decision='notify_now'
          OR (i.decision='defer' AND i.reason='user'))
          AND r.status IN ('waiting','mismatch','duplicate') FOR UPDATE OF i,r''', (UUID(key),)).fetchone()
    if not row:
        raise Stale
    opportunity, generation, refresh_id, binding, delivery, reads, grants = row
    if not grants or len(grants) < 2 or len(grants) != len(reads) or None in grants:
        raise PermissionError
    scope = tx.scope
    request = Refresh(scope.account_id, scope.agent_id, opportunity, generation,
                      refresh_id, grants[0], tuple(grants[1:]))
    state = _state(tx, request)
    if request.binding != binding or state.valid_until <= now():
        raise Stale

    # H01 was already admitted on the collecting device. A second authorized
    # phone can view the result, but must use its own session for K07 and H03.
    records = []
    dependencies = []
    limit = state.valid_until
    for index, (grant, read) in enumerate(zip(grants, reads, strict=True)):
        access = resolve(registry, tx, device, creds, grant)
        if access.operation != ('body' if index else 'calendar') or access.terms['purpose'] != 'compare':
            raise PermissionError
        dependencies.extend((grant, access.authority['parent_id']))
        if index == 0:
            target = access
        saved = tx.connection.execute('''SELECT sealed,next_check FROM google_read_state
            WHERE collection_id=%s AND processing_id=%s AND NOT deleted
              AND gap IS NULL AND history_gap IS NULL AND next_check>%s''',
            (access.authority['parent_id'], grant, now())).fetchone()
        if not saved or not saved[0]:
            raise Stale
        record = json.loads(registry.google.vault.decrypt(bytes(saved[0])))
        if (record['delivery_id'] != delivery or record['read_id'] != read or record['gaps']
                or record['source_ref'] != access.source or record['account_id'] != scope.account_id
                or record['owner_id'] != scope.owner_id or record['agent_id'] != scope.agent_id
                or not core.same_terms('Grant', record['grant'], access.terms)):
            raise Stale
        limit = min(access.until, saved[1], limit)
        records.append(record)
    snapshot = registry.policies['calendar_decision'].snapshot
    answer = snapshot._query(tx, device, creds, request, target, records)
    result = compare(answer, records, limit)
    if (result.status != 'mismatch' or result.valid_until <= now()
            or answer.observed_states[0]['values'] != records[0]['values']):
        raise Stale
    material, sources = _keys(result, records)
    if sources != state.sources or (state.decision == 'notify_now' and material != state.material):
        raise Stale
    change = proposal(records[0], result)
    if not change:
        raise Stale
    edit = tx.connection.execute('''SELECT sealed FROM proposal_edit
        WHERE proposal_id=%s AND sources=%s''', (UUID(key), sources)).fetchone()
    if edit:
        change['change']['after'] = json.loads(registry.google.vault.decrypt(bytes(edit[0])))
        change['reason'] = '사용자가 수정한 일정 변경안이에요. 아직 캘린더에 반영되지 않았어요.'
    card = intervention(scope, device, request, target.terms, 'notify_now', records=records,
                        proposal_id=key, proposal_revision=state.revision,
                        valid_until=result.valid_until.isoformat(), **change)
    return card, dependencies, result, records
