"""Independent HTTP peer. The producer cannot choose the schema, rights or clock."""
import json
import sys
from collections import Counter
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from jsonschema import Draft202012Validator, ValidationError
from referencing import Registry, Resource

from contracts import handoffs
from tests.receiver import Loopback, error

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'K01'))
from checks import authority, now
from old_client import read_v1

calendar_fields = ['start', 'end', 'time_zone', 'attendees', 'attendees_complete', 'recurrence']
authority['grants'].extend([
    dict(authority['grants'][0], allowed_fields=calendar_fields),
    dict(authority['grants'][0], allowed_fields=['headers', 'body', *calendar_fields]),
    dict(authority['grants'][0], allowed_fields=['headers', 'body']),
    dict(authority['grants'][0], allowed_fields=['headers']),
    dict(authority['grants'][0], allowed_fields=['headers.author_zone']),
    dict(authority['grants'][0], purpose='aggregate', allowed_fields=['trace']),
    dict(authority['grants'][0], purpose='desktop_observation', channel='desktop',
         allowed_fields=['attachment_missing']),
])
# Independent D-side findings visible to this audience. No receipt contents.
verified = {
    'verified_at': '2027-01-11T11:02:00+09:00', 'verdict': 'verified',
    'request_outcome': 'unknown', 'actor_evidence': None, 'effect_count_evidence': None,
    'unknown_reasons': {'actor': 'unattributed', 'effect_count': 'no_history', 'request_outcome': 'lost_response'},
    'remaining_steps': [],
}
application = dict(verified, expected_result='current_application_received', restricted_proof='destination_verified')
authority.update(
    purposes={'H01': ['compare'], 'H02': ['compare'], 'H02Reply': ['compare'],
              'H05': ['change'], 'H08': ['compare'], 'H09': ['compare'], 'H10': ['aggregate'],
              'DesktopObservation': ['desktop_observation'], 'Delivery': ['compare']},
    desktop={'window_id': 'selected', 'input_id': 'draft', 'account_id': 'demo-personal'},
    delivery_session='phone-1', destinations=['control'],
    source_fields={
        ('demo-user', 'demo-personal', 'demo-calendar/cal-42'): calendar_fields,
        ('demo-user', 'demo-personal', 'mail-2'): ['start', 'headers', 'body'],
        ('demo-user', 'demo-personal', 'mail-3'): ['headers', 'body'],
        ('demo-user', 'demo-personal', 'restricted-mail'): ['headers.author_zone'],
        ('demo-user', 'demo-personal', 'draft-1'): ['attachment_missing'],
    },
    result_disclosures={
        ('application', 'submit', 'submit-once', 'submission-1', 2): application,
        ('application', 'submit', 'submit-once', 'submission-1', 3): dict(
            application, request_outcome='applied', unknown_reasons={},
            actor_evidence={'actor_id': 'career', 'evidence_id': 'execution-event'},
            effect_count_evidence={'count': 1, 'evidence_id': 'history-event'}),
        ('work-42', 'move', 'move-42', 't2', 9): dict(
            verified, expected_result='updated_state', observation={
                'owner_id': 'demo-user', 'account_id': 'demo-personal',
                'source_ref': 'demo-calendar/cal-42', 'source_revision': 8,
                'observed_at': '2027-01-11T11:02:00+09:00', 'read_id': 'e2',
                'values': {'start': '2027-01-12T16:00:00+09:00', 'end': '2027-01-12T17:00:00+09:00'},
            }),
        ('work-42', 'move', 'move-42', None, 1): {
            'expected_result': 'updated_state', 'verified_at': None, 'verdict': 'unknown',
            'request_outcome': 'not_started', 'actor_evidence': None, 'effect_count_evidence': None,
            'remaining_steps': ['move'],
            'unknown_reasons': {'actor': 'no_history', 'effect_count': 'no_history', 'verdict': 'no_observation'},
        },
    },
    grant_changes={'source-read': {
        'subject': {'source_ref': 'demo-calendar/cal-42', 'source_revision': 7,
                    'owner_id': 'demo-user', 'account_id': 'demo-personal'},
        'destination': 'control', 'scope': ['calendar.read'], 'changes': ['revoke'],
        'evidence_ids': ['event-reference'], 'consent_version': 2,
    }},
)

folder = Path('contracts/handoffs').resolve()
spec = json.loads((folder / 'openapi.json').read_text())
assert spec['openapi'].startswith('3.1.')
registry = Registry()
for path in (folder / 'schema.json', folder.parent / 'core/schema.json'):
    schema = json.loads(path.read_text())
    Draft202012Validator.check_schema(schema)
    registry = registry.with_resource(path.as_uri(), Resource.from_contents(schema))

routes = {'H01': 'observations',
          'H02': 'evidence/requests',
          'H02Reply': 'evidence/replies',
          'H05': 'plans',
          'H08': 'results',
          'H09': 'authority-changes',
          'H10': 'traces',
          'DesktopObservation': 'desktop/observations',
          'Delivery': 'deliveries'}

responses_checked = Counter()


def schema_for(content):
    schema = content['content']['application/json']['schema']
    return Draft202012Validator({'$id': (folder / 'openapi.json').as_uri(), **schema}, registry=registry)


class Receiver(Loopback):
    def __init__(self, consume=None):
        self.accepted = []
        self.consume = consume

    def receive(self, method, path, session, body):
        kind = next((k for k, route in routes.items() if path == '/v1/' + route), None)
        if kind is None or method != 'POST':
            return error(404, 'not_found')
        try:
            permitted = handoffs.receive(kind, body, session=session, authority=authority, now=now)
        except ValidationError:
            return error(422, 'invalid_contract')
        except PermissionError:
            return error(403, 'not_permitted')
        if self.consume is not None:
            self.consume(permitted)
        self.accepted.append(kind)
        return 200, {'outcome': 'received'}


def send(api, kind, wire, expected, session='web-1'):
    path = '/v1/' + routes[kind]
    op = spec['paths'][path]['post']
    valid = schema_for(op['requestBody']).is_valid(json.loads(wire))
    if expected == 200:
        assert valid, kind
    headers = {'Content-Type': 'application/json', 'X-Device-Session': session}
    try:
        response = urlopen(Request(api.url + path, wire, headers), timeout=2)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.status == expected, (kind, response.status, expected)
        result = json.load(response)
        responses = op['responses']
        schema_for(responses.get(str(expected), responses['default'])).validate(result)
        assert result == {200: {'outcome': 'received'}, 403: {'code': 'not_permitted'},
                          422: {'code': 'invalid_contract'}}[expected]
        responses_checked[response.status] += 1
