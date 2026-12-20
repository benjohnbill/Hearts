import json
import os
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

from server.bootstrap import discover
from server import gates
from tests.K01.checks import examples, request
from tests.K03.examples import NOW, SCOPE
from tests.K09.wire import authority, folder
from tests.receiver.external_sink import ExternalSink


def approval(tx, task_id, operation_key, *, decision='first', at=NOW, revision=7):
    base = examples['H06']
    return dict(base, owner_id=tx.scope.owner_id, requester_id=tx.scope.requester_id, agent_id=tx.scope.agent_id,
                task_id=task_id, operation_key=operation_key, approval_id=operation_key + '-' + decision,
                approved_at=at.isoformat(), expires_at=(at + timedelta(minutes=10)).isoformat(),
                change=dict(base['change'], target_revision=revision, account_id=tx.scope.account_id))


class Terminal(TestCase):
    def test_one_fresh_approval_after_each_proven_non_application(self):
        db = discover().database
        task, operation = 'work-42', 'move-42'
        proof_at, later = NOW + timedelta(minutes=1), NOW + timedelta(minutes=2)
        clock = self.enterContext(patch.dict(os.environ))
        with db.transaction(SCOPE) as tx:
            gates.bind(tx, task, operation)
            first = approval(tx, task, operation)
            second = approval(tx, task, operation, decision='fresh', at=later, revision=8)
            gates.dispatch(tx, first, 't1')

        sink = self.enterContext(ExternalSink(NOW))
        change = first['change']
        event = dict(account_id=SCOPE.account_id, operation_key=operation, attempt_id='t1',
                     target=change['target'], expected_revision=7, value=change['after'])
        sink.seed(SCOPE.account_id, change['target'], 8, change['before'])
        self.assertEqual(request(sink.url, '/attempts', event)[0], 200)
        self.assertEqual(request(sink.url, '/changes', event)[0], 412)
        clock['HEARTS_NOW'] = proof_at.isoformat()
        proof = dict(json.loads((folder / 'accepted.json').read_text())['H08'],
                     attempt_id='t1', verdict='unmet', request_outcome='not_applied', receipt_ref='reject-t1',
                     verified_at=proof_at.isoformat(), effect_count_evidence={'count': 0, 'evidence_id': 'history-t1'},
                     unknown_reasons={'actor': 'unattributed'})
        del proof['observation']
        identity = (task, 'move', operation, 't1', proof['state_revision'])
        facts = dict(proof, no_late_effect=True)
        current = dict(authority, result_disclosures={identity: facts})
        for invalid in (dict(proof, request_outcome='applied'), dict(proof, attempt_id='another')):
            with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
                gates.confirm_non_application(tx, invalid, session='web-1', authority=current)
        with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
            gates.confirm_non_application(tx, proof, session='web-1', authority=dict(
                authority, result_disclosures={identity: dict(facts, no_late_effect=False)}))
        different = dict(proof, step_id='other-step')
        different_id = (task, 'other-step', operation, 't1', proof['state_revision'])
        with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
            gates.confirm_non_application(tx, different, session='web-1', authority=dict(
                authority, result_disclosures={different_id: dict(facts, step_id='other-step')}))
        with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
            gates.dispatch(tx, dict(second, approved_at=proof_at.isoformat()), 't2')
        with db.transaction(SCOPE) as tx:
            gates.confirm_non_application(tx, proof, session='web-1', authority=current)
        clock['HEARTS_NOW'] = later.isoformat()
        for decision, attempt in ((first, 't2'), (dict(second, approval_id=first['approval_id']), 't2'),
                                  (dict(second, approved_at=proof_at.isoformat()), 't2'), (second, 't1')):
            with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
                gates.dispatch(tx, decision, attempt)
        for block, key in ((gates.stop, task), (gates.cancel, operation)):
            with db.transaction(SCOPE) as tx:
                with tx.connection.transaction(force_rollback=True):
                    block(tx, key)
                    with self.assertRaises(PermissionError):
                        gates.dispatch(tx, second, 't2')
        with db.transaction(SCOPE) as tx:
            gates.dispatch(tx, second, 't2')
        event.update(attempt_id='t2', expected_revision=8)
        self.assertEqual(request(sink.url, '/attempts', event)[0], 200)
        self.assertEqual(request(sink.url, '/changes', event)[0], 200)
        with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
            gates.confirm_non_application(tx, proof, session='web-1', authority=current)
        with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
            gates.dispatch(tx, dict(second, approval_id='third'), 't3')
        self.assertEqual(sink.counts(), (2, 2, 1))
