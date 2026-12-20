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


def validate(handoff: str, record: dict) -> None:
    _validator(handoff).validate(record)


def encode(handoff: str, record: dict) -> bytes:
    """Validate a producer's record before sending it on the wire."""
    validate(handoff, record)
    return json.dumps(record, allow_nan=False, ensure_ascii=False).encode()
