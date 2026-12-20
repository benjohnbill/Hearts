"""Producer and receiver validation of the v1 handoffs; not execution authority."""
import json
from datetime import datetime
from functools import cache
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, ValidationError
from referencing import Registry, Resource

from contracts import core

_PATH = Path(__file__).with_name('schema.json')
_SCHEMA = json.loads(_PATH.read_text())
_CORE = Path(core.__file__).with_name('schema.json')
_REGISTRY = Registry().with_resource(_CORE.as_uri(), Resource.from_contents(json.loads(_CORE.read_text())))
_FORMATS = FormatChecker()


@_FORMATS.checks('date-time', raises=ValueError)
def _time(value):
    return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None


@cache
def _validator(kind):
    if kind not in ('H01', 'H02', 'H02Reply', 'H05', 'H08', 'H09', 'H10', 'DesktopObservation', 'Delivery'):
        raise ValidationError('unknown handoff')
    return Draft202012Validator({**_SCHEMA, '$id': _PATH.as_uri(), '$ref': f'#/$defs/{kind}'},
                                registry=_REGISTRY, format_checker=_FORMATS)


def validate(kind: str, record: dict) -> None:
    _validator(kind).validate(record)
    if kind == 'H01' and record['fields_read']:
        values = record['values']
        if len(values) != len(record['fields_read']) or any(key not in values for key in record['fields_read']):
            raise ValidationError('values must match the fields actually read')
        if any(key not in record['grant']['allowed_fields'] for key in values):
            raise ValidationError('read exceeds declared scope')
    if kind == 'H05':
        graph = {}
        for step in record['steps']:
            if step['step_id'] in graph:
                raise ValidationError('duplicate step')
            graph[step['step_id']] = step['depends_on']
            if step['action'] == 'calendar.change':
                args = step['arguments']
                if datetime.fromisoformat(args['start']) >= datetime.fromisoformat(args['end']):
                    raise ValidationError('invalid calendar interval')
        if any(parent not in graph for deps in graph.values() for parent in deps):
            raise ValidationError('missing step')
        try:
            TopologicalSorter(graph).prepare()
        except CycleError as error:
            raise ValidationError('cyclic depends_on') from error


def encode(kind: str, record: dict) -> bytes:
    validate(kind, record)
    return json.dumps(record, allow_nan=False, ensure_ascii=False).encode()


def receive(kind: str, record: dict, *, session: str, authority: dict, now: datetime) -> None:
    """Check an untrusted record against current authority resolved by the receiver."""
    validate(kind, record)
    grant = record['grant']
    if (session != record['device_session'] or session not in authority['device_sessions']
            or any(record[k] != authority[k] for k in ('requester_id', 'owner_id', 'agent_id', 'roles'))
            or not any(core.same_terms('Grant', grant, current) for current in authority['grants'])
            or not datetime.fromisoformat(grant['valid_from']) <= now < datetime.fromisoformat(grant['valid_until'])):
        raise PermissionError('outside current authority')
    if grant['purpose'] not in authority['purposes'].get(kind, ()):
        raise PermissionError('purpose not permitted')

    def source(item):
        if item['owner_id'] != authority['owner_id'] or item['account_id'] not in authority['accounts']:
            raise PermissionError('source not permitted')

    def fields(names):
        if any(name not in grant['allowed_fields'] for name in names):
            raise PermissionError('fields not permitted')

    match kind:
        case 'H01' | 'DesktopObservation':
            source(record)
            for item in record['correction_evidence']:
                source(item)
            fields(record['fields_read'])
            if record['consent_version'] != grant['consent_version']:
                raise PermissionError('stale consent')
            if kind == 'DesktopObservation':
                selected = authority['desktop']
                if (record['account_id'] != selected['account_id']
                        or any(record['desktop'][key] != selected[key] for key in ('window_id', 'input_id'))):
                    raise PermissionError('selection changed')
        case 'H02' | 'H02Reply':
            source(record['target'])
            if kind == 'H02Reply':
                for claim in record['claims']:
                    source(claim['provenance'])
                    fields(claim['values'])
                for state in record['observed_states']:
                    source(state)
                    fields(state['values'])
        case 'H05':
            for step in record['steps']:
                source(step['target'])
                if any(dest not in authority['destinations'] for dest in step['destinations']):
                    raise PermissionError('destination not permitted')
                args = step['arguments']
                fields(args['fields'] if step['action'] == 'calendar.read' else args)
        case 'H08':
            if 'restricted_proof' in record:
                # D attests only the result. A marker or success response is not proof.
                identity = tuple(record[k] for k in ('task_id', 'step_id', 'operation_key',
                                                     'attempt_id', 'state_revision'))
                attested = authority.get('restricted_verdicts', {}).get(identity)
                if not attested or any(record[k] != attested[k] for k in ('expected_result', 'verified_at', 'verdict')):
                    raise PermissionError('unconfirmed restricted verdict')
            if 'observation' in record:
                source(record['observation'])
                fields(record['observation']['values'])
        case 'H09':
            if record['initiator_id'] != authority['requester_id']:
                raise PermissionError('unauthenticated initiator')
            source(record['subject'])
            # The envelope admits the notice, not a change to an arbitrary grant.
            affected = authority.get('grant_changes', {}).get(record['grant_id'])
            if (not affected or not core.same_terms('Source', affected['subject'], record['subject'])
                    or record['destination'] != affected['destination']
                    or record['consent_version'] != affected['consent_version']
                    or record['change'] not in affected['changes']
                    or any(scope not in affected['scope'] for scope in record['scope'])
                    or any(key not in affected['evidence_ids'] for key in record['invalidated_evidence_ids'])):
                raise PermissionError('unauthorized grant change')
        case 'Delivery':
            if session != authority['delivery_session']:
                raise PermissionError('wrong device')
            for item in record['evidence']:
                source(item)
            if 'change' in record:
                change = record['change']
                if change['account_id'] not in authority['accounts']:
                    raise PermissionError('account not permitted')
                fields(change['before'])
                fields(change['after'])
