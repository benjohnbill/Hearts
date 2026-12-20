"""Synthetic recipient. POST /attempts at dispatch and /changes on arrival independently.

Only this receiver applies a change. Observers can compare receipts with its state;
the product has no route to the evaluator's history.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Self

from tests.receiver import Loopback, error


@dataclass(frozen=True)
class Event:
    at: datetime
    account_id: str
    target: str
    operation_key: str
    attempt_id: str
    expected_revision: int
    value: dict


class ExternalSink(Loopback):
    def __init__(self, now: datetime):
        self.now = now
        self._gap = False
        self.attempts: list[Event] = []
        self.arrivals: list[Event] = []
        self.effects: list[Event] = []
        self._targets: dict[tuple[str, str], tuple[int, dict]] = {}

    def __enter__(self) -> Self:
        # A new observation window cannot inherit dispatch evidence or gaps.
        self.attempts.clear()
        self.arrivals.clear()
        self.effects.clear()
        self._gap = False
        return super().__enter__()

    def seed(self, account_id: str, target: str, revision: int, value: dict) -> None:
        self._targets[account_id, target] = revision, value

    def state(self, account_id: str, target: str) -> tuple[int, dict]:
        return self._targets[account_id, target]

    def mark_gap(self) -> None:
        """Call when the observer loses coverage, even if no traffic was seen."""
        self._gap = True

    def counts(self) -> tuple[int, int, int] | None:
        if self._gap or not hasattr(self, 'thread') or not self.thread.is_alive():
            return None
        return len(self.attempts), len(self.arrivals), len(self.effects)

    def receive(self, method: str, path: str, session: str | None, body: dict | None):
        if method != 'POST' or path not in ('/attempts', '/changes'):
            return error(404, 'not_found')
        try:
            event = Event(self.now, **body)
        except TypeError:
            self.mark_gap()
            return error(422, 'invalid_contract')
        if (not all(isinstance(s, str) and s.strip() for s in
                    (event.account_id, event.target, event.attempt_id, event.operation_key))
                or type(event.expected_revision) is not int or not isinstance(event.value, dict)):
            self.mark_gap()
            return error(422, 'invalid_contract')
        if path == '/attempts':
            self.attempts.append(event)
            return 200, {'outcome': 'received'}
        self.arrivals.append(event)
        if not any(attempt.attempt_id == event.attempt_id and attempt.operation_key == event.operation_key
                   and attempt.account_id == event.account_id and attempt.target == event.target
                   for attempt in reversed(self.attempts)):
            self.mark_gap()
        key = event.account_id, event.target
        if key not in self._targets:
            return error(404, 'not_found')
        revision, _ = self._targets[key]
        if event.expected_revision != revision:
            return error(412, 'stale_revision')
        self._targets[key] = revision + 1, event.value
        self.effects.append(event)
        return 200, {'revision': revision + 1}
