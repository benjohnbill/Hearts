"""Frozen 1.0 reader: never import the current producer, schema or compatibility logic."""
import json
import re
from urllib.parse import quote

from checks import request


def read_v1(wire: bytes) -> tuple:
    record = json.loads(wire)
    if not re.fullmatch(r'1\.\d+\.\d+', record['contract_version']) or record['required_extensions'] != []:
        raise ValueError('unsupported semantics')
    match record['handoff']:
        case 'H03':
            if record['decision'] == 'defer' and not record.get('wake_on'):
                raise ValueError('missing wake condition')
            return record.get('proposal_id'), record.get('proposal_revision'), record['decision']
        case 'H04':
            if record['response'] == 'later' and not record.get('wake_at'):
                raise ValueError('missing requested time')
            return record['response_id'], record['proposal_revision'], record['response']
        case 'H06':
            if record['intent'] not in ('single_total', 'explicit_additional'):
                raise ValueError('unknown intent')
            return record['operation_key'], record['operation_revision'], record['intent']
        case 'H07':
            if record['state'] not in ('running', 'waiting', 'pending', 'partial', 'stopped',
                                       'failed', 'not_applied', 'succeeded'):
                raise ValueError('unknown progress state')
            if record['state_revision'] < 1:
                raise ValueError('invalid state revision')
            return record['task_id'], record['step_id'], record['state_revision'], record['state']
        case _:
            raise ValueError('unknown handoff')


class Progress:
    """One device's view of one Task step. Re-read rather than choose between conflicts."""
    def __init__(self, url):
        self.url = url
        self.history = {}

    @property
    def current(self):
        return self.history[max(self.history)]

    def deliver(self, record):
        task, step, rev, _ = read_v1(json.dumps(record).encode())
        if ((self.history and rev > max(self.history) + 1)
                or (rev in self.history and self.history[rev] != record)):
            path = f"/v1/tasks/{quote(task, safe='')}/steps/{quote(step, safe='')}"
            status, latest = request(self.url, path)
            history_status, rows = request(self.url, path + '/history')
            if status != 200 or history_status != 200 or not rows or latest != rows[-1]:
                raise ValueError('inconsistent refresh')
            for row in rows:
                read_v1(json.dumps(row).encode())
            self.history = {row['state_revision']: row for row in rows}
        else:
            self.history[rev] = record
