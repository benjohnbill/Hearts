"""Provider-independent, source-scoped reads. A gap is never a deletion."""
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class Gap(Exception):
    """Only non-content reason codes cross the adapter boundary."""


class Quota(Gap):
    def __init__(self, retry_after):
        super().__init__('quota')
        self.retry_after = retry_after


@dataclass(frozen=True)
class Revision:
    source: str
    number: int
    values: dict
    deleted: bool = False


def instant(value):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is not None:
            return stamp
    except (TypeError, ValueError):
        pass
    raise Gap('invalid_time')


def zone(value):
    try:
        if isinstance(value, str) and value and ZoneInfo(value):
            return value
    except (ZoneInfoNotFoundError, ValueError):
        pass
    raise Gap('missing_zone')


def latest(items, source):
    """Only adapters with ordered revision numbers may call this. Never sort ETags."""
    by_number = {}
    for item in items:
        if item.source != source or type(item.number) is not int or item.number < 1:
            raise Gap('unexpected_revision')
        if by_number.setdefault(item.number, item) != item:
            raise Gap('conflicting_revision')
    if not by_number:
        raise Gap('missing_revision')
    result = by_number[max(by_number)]
    if not result.deleted and any(r.deleted for r in by_number.values()):
        raise Gap('deleted_source')
    return result


def pages(fetch, key):
    """Empty pages still carry cursors. Bound both cycles and fresh-token floods."""
    cursor = None
    seen = set()
    for _ in range(1000):
        page = fetch(cursor)
        if not isinstance(page, dict) or page.get('error'):
            raise Gap('invalid_page')
        yield page
        if key not in page:
            raise Gap('missing_cursor')
        cursor = page[key]
        if cursor is None or cursor == '':
            return
        if not isinstance(cursor, str) or len(cursor) > 4096 or cursor in seen:
            raise Gap('invalid_cursor')
        seen.add(cursor)
    raise Gap('page_limit')
