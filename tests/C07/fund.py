"""Operator setup runs alone, outside the worker process."""
from datetime import timedelta

import psycopg

from server import cost
from server.access.google import digest
from server.state import now


with psycopg.connect() as operator:
    cost.initialize(operator, first_day=now().date(), starting_cents=9000, simulated=True,
                    owners=(digest('google:demo-user'), 'two', 'three', 'four'))
    assert cost.refresh(operator, evidence_revision=1, available_cents=9000, deducted_cents=0,
                        expires_at=now() + timedelta(days=1), owner_confirmed=True,
                        isolated=True, spillover_blocked=True, bedrock_eligible=True, services_eligible=True)
