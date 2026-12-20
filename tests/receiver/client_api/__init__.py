"""Synthetic client receiver. Use with ClientAPI(now, authority) as api; pass api.url to clients.

The evaluator provisions authority independently of the records. X-Device-Session
selects one admitted synthetic device by default. For production-shaped transport,
pass credentials={opaque_value: public_device_id}; only this mapping resolves the
header or hearts_session cookie. Neither mode is product authentication.
"""
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import unquote

from jsonschema import ValidationError

from contracts.core import same_terms, validate
from tests.receiver import Loopback, error


@dataclass(frozen=True)
class Request:
    method: str
    path: str
    status: int
    response_id: str | None


class ClientAPI(Loopback):
    def __init__(self, now: datetime, authority: dict, *, credentials: dict[str, str] | None = None):
        self._credentials = credentials
        self.now = now
        self.authority = authority
        self.requests: list[Request] = []
        self.proposals: dict[str, dict] = {}
        self.steps: dict[tuple[str, str], dict[int, dict]] = {}
        self.responses: dict[str, tuple] = {}
        self.applied: set[tuple] = set()
        self.closed: set[tuple] = set()
        self.approvals: dict[tuple[str, str], dict] = {}

    def _session(self, headers):
        if self._credentials is None:
            return super()._session(headers)
        supplied = headers.get_all('X-Device-Session', [])
        for cookie in headers.get_all('Cookie', []):
            for part in cookie.split(';'):
                name, _, value = part.strip().partition('=')
                if name == 'hearts_session':
                    supplied.append(value)
        return tuple(supplied)

    def _resolve(self, session):
        if self._credentials is None:
            return session
        device = None
        for value in session if isinstance(session, tuple) else (session,):
            if not value or value in self.authority['device_sessions']:
                return None
            resolved = self._credentials.get(value)
            if not resolved or (device is not None and resolved != device):
                return None
            device = resolved
        return device

    def _allowed(self, record):
        if not self._authorized(record):
            return False
        if record['handoff'] not in ('H03', 'H06'):
            return True
        if 'change' in record:
            change = record['change']
            if (change['account_id'] not in self.authority['accounts']
                    or any(field not in record['grant']['allowed_fields'] for side in ('before', 'after')
                           for field in change[side])):
                return False
        return all(s['owner_id'] == record['owner_id'] and s['account_id'] in self.authority['accounts']
                   for s in record['evidence'])

    def _authorized(self, record):
        grant = record['grant']
        return (all(record[k] == self.authority[k] for k in ('requester_id', 'owner_id', 'agent_id', 'roles'))
                and record['device_session'] in self.authority['device_sessions']
                and any(same_terms('Grant', grant, approved) for approved in self.authority['grants'])
                and datetime.fromisoformat(grant['valid_from']) <= self.now < datetime.fromisoformat(grant['valid_until']))

    def publish(self, record: dict) -> None:
        kind = record.get('handoff')
        if kind not in ('H03', 'H06', 'H07'):
            raise ValueError('expected an intervention, approval or progress record')
        validate(kind, record)
        if not self._allowed(record):
            raise PermissionError('outside current authority')
        if kind == 'H06':
            self.approvals[record['task_id'], record['step_id']] = deepcopy(record)
            return
        if kind == 'H07':
            revisions = self.steps.setdefault((record['task_id'], record['step_id']), {})
            revision = record['state_revision']
            if revision in revisions and revisions[revision] != record:
                raise ValueError('conflicting progress')
            revisions[revision] = deepcopy(record)
            return
        if 'proposal_id' not in record:
            return  # No client card for an intervention without a Proposal.
        previous = self.proposals.get(record['proposal_id'])
        if not previous or record['proposal_revision'] > previous['proposal_revision']:
            self.proposals[record['proposal_id']] = deepcopy(record)

    def _open(self, proposal):
        revision = proposal['proposal_id'], proposal['proposal_revision']
        return (proposal['decision'] != 'suppress' and revision not in self.closed
                and ('expires_at' not in proposal or self.now < datetime.fromisoformat(proposal['expires_at'])))

    def _current(self, approval):
        start = datetime.fromisoformat(approval['approved_at'])
        expiry = min(start + timedelta(minutes=10), datetime.fromisoformat(approval['expires_at']))
        if not start <= self.now < expiry or approval['approver_id'] != self.authority['requester_id']:
            return False
        if 'proposal_id' not in approval:
            return True
        proposal = self.proposals.get(approval['proposal_id'])
        return (proposal is not None and self._allowed(proposal) and not proposal.get('questions')
                and all(approval[k] == proposal.get(k) for k in ('proposal_revision', 'evidence'))
                and same_terms('Change', approval['change'], proposal.get('change', {}))
                and self._open(proposal))

    def receive(self, method: str, path: str, session: str | tuple[str, ...] | None, body: dict | None):
        try:
            status, result = self._route(method, path, self._resolve(session), body)
        except ValidationError:
            status, result = error(422, 'invalid_contract')
        response_id = body.get('response_id') if body and status == 200 else None
        self.requests.append(Request(method, path, status, response_id))
        return status, result

    def _route(self, method, path, session, body):
        if session not in self.authority['device_sessions']:
            return error(403, 'not_permitted')
        parts = [unquote(part) for part in path.split('/')]
        if parts[:3] == ['', 'v1', 'tasks'] and len(parts) >= 5:
            task = parts[3]
            if method == 'POST' and parts[4:] == ['stop']:
                validate('Stop', body)
                if (not self._authorized(body) or body['device_session'] != session or body['task_id'] != task
                        or not any(key[0] == task for key in self.steps)):
                    return error(403, 'not_permitted')
                return 200, {'outcome': 'received'}
            if method == 'GET' and parts[4] == 'steps' and len(parts) >= 6:
                if parts[6:] == ['approval']:
                    approval = self.approvals.get((task, parts[5]))
                    if not approval or not self._allowed(approval):
                        return error(404, 'not_found')
                    if not self._current(approval):
                        return error(409, 'stale_revision')
                    return 200, dict(approval, device_session=session)
                states = self.steps.get((task, parts[5]))
                if not states or not self._allowed(states[max(states)]):
                    return error(404, 'not_found')
                if len(parts) == 6:
                    return 200, dict(states[max(states)], device_session=session)
                if parts[6:] == ['history']:
                    return 200, [dict(row, device_session=session) for _, row in sorted(states.items())
                                 if self._allowed(row)]
            return error(404, 'not_found')
        if parts[:3] != ['', 'v1', 'proposals'] or len(parts) < 4:
            return error(404, 'not_found')
        proposal = self.proposals.get(parts[3])
        if not proposal or not self._allowed(proposal):
            return error(404, 'not_found')
        if method == 'GET' and len(parts) == 4:
            if not self._open(proposal):
                return error(409, 'stale_revision')
            return 200, dict(proposal, device_session=session)
        if method == 'POST' and parts[4:] == ['responses']:
            validate('H04', body)
            if (not self._authorized(body) or body['device_session'] != session
                    or not same_terms('Grant', body['grant'], proposal['grant'])
                    or body['respondent_id'] != self.authority['requester_id']):
                return error(403, 'not_permitted')
            if (body['proposal_id'] != parts[3] or body['proposal_revision'] != proposal['proposal_revision']
                    or (body['response'] == 'approve' and proposal.get('questions'))):
                return error(409, 'stale_revision')
            revision = body['proposal_id'], body['proposal_revision']
            choice = revision, body['response'], body['scope']
            # Bind the receipt to the original decision, not optional wire metadata.
            decision = (choice, body['respondent_id'], body['responded_at'], body.get('correction'),
                        body.get('wake_at'), body.get('confirmed'))
            previous = self.responses.get(body['response_id'])
            if previous == decision:
                return 200, {'response_id': body['response_id'], 'outcome': 'duplicate'}
            if previous or not self._open(proposal):
                return error(409, 'stale_revision')
            duplicate = choice in self.applied
            self.responses[body['response_id']] = decision
            self.applied.add(choice)
            if body['response'] in ('reject_once', 'block_topic', 'edit', 'later'):
                self.closed.add(revision)
            return 200, {'response_id': body['response_id'], 'outcome': 'duplicate' if duplicate else 'received'}
        return error(404, 'not_found')
