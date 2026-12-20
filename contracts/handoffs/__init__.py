"""Producer and receiver validation of the v1 handoffs; not execution authority."""
import json
from datetime import datetime
from functools import cache
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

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


@_FORMATS.checks('iana-time-zone', raises=(ValueError, ZoneInfoNotFoundError))
def _zone(value):
    return not isinstance(value, str) or bool(ZoneInfo(value))


def _covers(allowed, values):
    for field, value in values.items():
        if field in allowed:
            continue
        if not isinstance(value, dict) or any(f'{field}.{key}' not in allowed for key in value):
            return False
    return True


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
        if not _covers(record['grant']['allowed_fields'], values):
            raise ValidationError('read exceeds declared scope')
    if kind == 'H02Reply' and record['required_extensions']:
        for group in ('claims', 'observed_states'):
            if any(not _covers(record['grant']['allowed_fields'], item['values']) for item in record[group]):
                raise ValidationError('evidence exceeds declared scope')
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


def receive(kind: str, record: dict, *, session: str, authority: dict, now: datetime) -> dict:
    """Return the authorized record to forward, not unverified sender metadata."""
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

    def read_fields(item, values):
        source(item)
        key = item['owner_id'], item['account_id'], item['source_ref']
        permitted = authority.get('source_fields', {}).get(key)
        if permitted is None or not _covers(permitted, values) or not _covers(grant['allowed_fields'], values):
            raise PermissionError('source fields not permitted')

    match kind:
        case 'H01' | 'DesktopObservation':
            values = ({'attachment_missing': record['desktop']['attachment_missing']}
                      if kind == 'DesktopObservation' else record.get('values', {}))
            read_fields(record, values)
            for item in record['correction_evidence']:
                source(item)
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
                    read_fields(claim['provenance'], claim['values'])
                for state in record['observed_states']:
                    read_fields(state, state['values'])
        case 'H05':
            for step in record['steps']:
                source(step['target'])
                if any(dest not in authority['destinations'] for dest in step['destinations']):
                    raise PermissionError('destination not permitted')
                args = step['arguments']
                fields(args['fields'] if step['action'] == 'calendar.read' else args)
        case 'H08':
            # The receiver resolves D's permitted findings for this revision, not
            # the private proof. A sender cannot opt out by dropping the marker.
            identity = tuple(record[k] for k in ('task_id', 'step_id', 'operation_key',
                                                 'attempt_id', 'state_revision'))
            attested = authority.get('result_disclosures', {}).get(identity)
            if 'observation' in record:
                # Source and ObservedState fields are required; v1 annotations
                # outside them are neither evidence nor a change in evidence.
                observed = record['observation']
                keys = ('owner_id', 'account_id', 'source_ref', 'source_revision',
                        'read_id', 'observed_at', 'values')
                if len(observed) != len(keys):
                    record = dict(record, observation={k: observed[k] for k in keys})
            findings = ('expected_result', 'verified_at', 'verdict', 'request_outcome',
                        'actor_evidence', 'effect_count_evidence', 'unknown_reasons', 'remaining_steps')
            if (not attested or any(k not in attested or record[k] != attested[k] for k in findings)
                    or any(record.get(k) != attested.get(k) for k in ('restricted_proof', 'receipt_ref', 'observation'))):
                raise PermissionError('unsupported or undisclosable result')
            if 'observation' in record:
                read_fields(record['observation'], record['observation']['values'])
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
    return record
