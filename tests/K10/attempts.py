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


class Application(TestCase):
    def test_application_cannot_copy_the_original_binding(self):
        import psycopg

        db = discover().database
        with db.transaction(SCOPE) as tx:
            gates.bind(tx, 'owned-task', 'owned-operation')
            gates.dispatch(tx, approval(tx, 'owned-task', 'owned-operation'), 'owned-attempt')
        for field in ('agent_id', 'requester_id', 'account_id'):
            scope = SCOPE._replace(**{field: 'successor'})
            with self.subTest(field=field), db.transaction(scope) as tx:
                original, = tx.connection.execute("""
                    SELECT binding_id FROM prevention.record WHERE kind = 'send' AND subject = 'owned-operation'
                """).fetchone()
                with self.assertRaises(psycopg.errors.InsufficientPrivilege), tx.connection.transaction():
                    tx.connection.execute("""
                        INSERT INTO operation_gate (task_id, operation_key, binding_id)
                        VALUES ('owned-task', 'owned-operation', %s)
                    """, (original,))
                gates.bind(tx, 'owned-task', 'owned-operation')
                current, = tx.connection.execute("""
                    SELECT binding_id FROM operation_gate WHERE operation_key = 'owned-operation'
                """).fetchone()
                self.assertNotEqual(current, original)
                with self.assertRaises(PermissionError):
                    gates.dispatch(tx, approval(tx, 'owned-task', 'owned-operation', decision='retry'), 'retry')

    def test_application_cannot_resolve_an_attempt_directly(self):
        import psycopg

        db = discover().database
        with db.transaction(SCOPE) as tx:
            gates.bind(tx, 'private', 'held')
            gates.dispatch(tx, approval(tx, 'private', 'held'), 'sent')
            for statement in ('SET LOCAL ROLE hearts_reconciler', 'SET LOCAL ROLE hearts_presenter'):
                with self.assertRaises(psycopg.errors.InsufficientPrivilege), tx.connection.transaction():
                    tx.connection.execute(statement)
        for scope in (SCOPE, SCOPE._replace(agent_id='other'), SCOPE._replace(requester_id='other'),
                      SCOPE._replace(account_id='other')):
            with self.subTest(scope=scope), db.transaction(scope) as tx:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege), tx.connection.transaction():
                    tx.connection.execute('''
                        INSERT INTO prevention.terminal (operation_key, attempt_id, recorded_at)
                        VALUES ('held', 'sent', %s)
                    ''', (NOW,))


class Terminal(TestCase):
    def test_one_fresh_approval_after_each_proven_non_application(self):
        self.retry('move-42', receipt_ref='reject-t1')

    def test_restricted_destination_proof_needs_no_disclosed_receipt(self):
        self.retry('move-private', restricted_proof='destination_verified')

    def retry(self, operation, **evidence):
        from tests.K10.security import consumer

        db = discover().database
        db.dsn = 'host=postgres user=hearts_app'
        reconciler = consumer('hearts_reconciler')
        task = 'work-42'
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
                     attempt_id='t1', verdict='unmet', request_outcome='not_applied', operation_key=operation, **evidence,
                     verified_at=proof_at.isoformat(), effect_count_evidence={'count': 0, 'evidence_id': 'history-t1'},
                     unknown_reasons={'actor': 'unattributed'})
        del proof['observation']
        identity = (task, 'move', operation, 't1', proof['state_revision'])
        facts = dict(proof, no_late_effect=True)
        current = dict(authority, result_disclosures={identity: facts})
        with self.assertRaises(PermissionError), reconciler.database.transaction(SCOPE) as tx:
            reconciler.confirm_non_application(tx, proof)

        def confirm(result, rights):
            reconciler.policies['terminal'] = lambda tx, key: ('web-1', rights, ())
            with reconciler.database.transaction(SCOPE) as tx:
                reconciler.confirm_non_application(tx, result)

        for invalid in (dict(proof, request_outcome='applied'), dict(proof, attempt_id='another')):
            with self.assertRaises(PermissionError):
                confirm(invalid, current)
        with self.assertRaises(PermissionError):
            confirm(proof, dict(authority, result_disclosures={identity: dict(facts, no_late_effect=False)}))
        different = dict(proof, step_id='other-step')
        different_id = (task, 'other-step', operation, 't1', proof['state_revision'])
        with self.assertRaises(PermissionError):
            confirm(different, dict(authority, result_disclosures={different_id: dict(facts, step_id='other-step')}))
        with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
            gates.dispatch(tx, dict(second, approved_at=proof_at.isoformat()), 't2')
        confirm(proof, current)
        with db.transaction(SCOPE._replace(agent_id='other')) as tx:
            decision, = tx.connection.execute('''
                SELECT to_jsonb(t) FROM prevention.terminal t WHERE operation_key = %s
            ''', (operation,)).fetchone()
            self.assertEqual(set(decision), {'owner_id', 'operation_key', 'attempt_id', 'recorded_at'})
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
        with self.assertRaises(PermissionError):
            confirm(proof, current)
        with self.assertRaises(PermissionError), db.transaction(SCOPE) as tx:
            gates.dispatch(tx, dict(second, approval_id='third'), 't3')
        self.assertEqual(sink.counts(), (2, 2, 1))
