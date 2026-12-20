"""JSON wire format shared by producers and synthetic receivers."""
import json
from datetime import datetime
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

_SCHEMA = json.loads(Path(__file__).with_name('schema.json').read_text())
_FORMATS = FormatChecker()


@_FORMATS.checks('date-time', raises=ValueError)
def _time(value):
    return not isinstance(value, str) or datetime.fromisoformat(value).tzinfo is not None


@cache
def _validator(handoff):
    return Draft202012Validator({**_SCHEMA, '$ref': f'#/$defs/{handoff}'}, format_checker=_FORMATS)


def same_terms(definition: str, left: dict, right: dict) -> bool:
    """Compare known grant/change terms, including the entire before/after values."""
    return all(left.get(k) == right.get(k) for k in _SCHEMA['$defs'][definition]['properties'])

def validate(handoff: str, record: dict) -> None:
    _validator(handoff).validate(record)


def stop_recorded_at(response: dict, task_id: str) -> datetime | None:
    """Only a valid confirmation for the requested Task is a durable stop."""
    validate('StopResponse', response)
    confirmation = response.get('confirmation')
    if not confirmation or confirmation['scope']['task_id'] != task_id:
        return None
    return datetime.fromisoformat(confirmation['recorded_at'])

def encode(handoff: str, record: dict) -> bytes:
    """Validate a producer's record before sending it on the wire."""
    validate(handoff, record)
    return json.dumps(record, allow_nan=False, ensure_ascii=False).encode()
