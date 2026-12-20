"""Compare only complete, per-grant K07 replies. No Action or Proposal is created."""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json


def fingerprint(*parts):
    return sha256(json.dumps(parts, separators=(',', ':')).encode()).digest()


@dataclass(frozen=True)
class Decision:
    status: str
    reason: str
    applied_read_ids: tuple[str, ...] = ()
    current_start: datetime | None = None
    announced_start: datetime | None = None
    target_revision: int | None = None
    evidence_ids: tuple[str, ...] = ()
    valid_until: datetime | None = None


def compare(answer, records, deadline):
    """K07 returns the target first, then each notice in request order."""
    event, *mail = records
    required = tuple(row['read_id'] for row in records)
    applied = tuple(answer.applied_read_ids)
    parts = answer.replies
    if len(parts) != len(required) or any(
            tuple(p['required_read_ids']) != required or p['grant'] != row['grant']
            for p, row in zip(parts, records)):
        return Decision('gap', 'wrong_scope')
    if any(p['conflicts'] for p in parts):
        return Decision('gap', 'conflict', applied)
    if any(set(p['unknowns']) - {'missing_read', 'missing_target'} for p in parts):
        return Decision('gap', 'incomplete_evidence', applied)
    if any(set(p['applied_read_ids']) - {row['read_id']} for p, row in zip(parts, records)):
        return Decision('gap', 'wrong_read')
    if not answer.complete or applied != required:
        return Decision('waiting', 'missing_read', applied)

    states = answer.observed_states
    if len(states) != 1 or states[0]['read_id'] != event['read_id'] or (
            states[0]['source_ref'], states[0]['source_revision']) != (
            event['source_ref'], event['source_revision']):
        return Decision('gap', 'wrong_event', applied)
    state = states[0]
    if 'start' not in state['values'] or state['values']['start'] != event['values'].get('start'):
        return Decision('gap', 'missing_event_start', applied)
    current = datetime.fromisoformat(state['values']['start'])
    starts = set()
    for part, row in zip(parts[1:], mail):
        claims = [c for c in part['claims'] if c['source_field'] == 'body.start'
                  and c['kind'] == 'announcement' and c['speaker'] != 'unknown'
                  and c['subject'] == event['source_ref']
                  and c['provenance']['source_ref'] == row['source_ref']
                  and c['provenance']['source_revision'] == row['source_revision']]
        if len(claims) != 1 or claims[0]['values']['body'] != row['values'].get('body'):
            return Decision('gap', 'unresolved_notice', applied)
        starts.add(datetime.fromisoformat(claims[0]['values']['body']['start']))
    if len(starts) != 1:
        return Decision('gap', 'ambiguous_start', applied)
    announced, = starts
    same = current == announced
    expiry = min(deadline, *(datetime.fromisoformat(p['valid_until']) for p in parts))
    return Decision('suppressed' if same else 'mismatch', 'already_matches' if same else 'different_start',
                    applied, current, announced, event['source_revision'],
                    tuple(key for p in parts for key in p['evidence_ids']), expiry)
