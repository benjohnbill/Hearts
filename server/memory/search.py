"""Search only permitted fields. Never persist a second copy for ranking."""
from dataclasses import dataclass
from datetime import datetime
import unicodedata

from .store import Hit


@dataclass(frozen=True)
class Result:
    status: str
    hits: tuple[Hit, ...] = ()
    conflicts: tuple = ()
    unknowns: tuple = ()
    valid_until: datetime | None = None


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def search(fields, query, *, subject=None, kind=None, limit=5):
    if not query.strip() or not 1 <= limit <= 50:
        raise ValueError('invalid search')
    candidates = [f for f in fields if (subject is None or f.subject == subject)
                  and (kind is None or f.kind == kind)]
    exact = [f for f in candidates if query in (f.memory_id, f.subject)
             or any(query in group for group in f.sources)]
    needle = normalized(query)

    def score(f):
        parts = [normalized(v) for v in (f.name, f.subject, f.value)]
        if needle in parts:
            return 3, f.recorded
        if any(needle in part for part in parts):
            return 2, f.recorded
        # A permitted multi-word label may itself be a substring of a longer question.
        return int(any(' ' in part and part in needle for part in parts)), f.recorded

    hits = exact or [f for f in candidates if score(f)[0]]
    if not hits:
        return Result('missing')
    if len({f.subject for f in hits if f.kind == 'identity'}) > 1:
        return Result('clarify')
    # Keep conflicts explicit even if the caller requests only one result.
    distinct = {}
    for hit in sorted(hits, key=score, reverse=True):
        distinct.setdefault((hit.subject, hit.kind, hit.name, hit.value, hit.sources), hit)
    grouped = {}
    for hit in distinct.values():
        grouped.setdefault((hit.subject, hit.kind, hit.name), set()).add(hit.value)
    conflict = any(len(values) > 1 for values in grouped.values())
    return Result('conflict' if conflict else 'found', tuple(distinct.values())[:limit])


def preference(fields, name):
    priorities = {'task': 3, 'period': 2, 'base': 1}
    choices = [f for f in fields if f.kind == 'preference' and f.subject == 'self' and f.name == name]
    if not choices:
        return Result('missing')
    rank = max(priorities[f.scope] for f in choices)
    top = tuple(f for f in choices if priorities[f.scope] == rank)
    return Result('found' if len({f.value for f in top}) == 1 else 'conflict', top)
