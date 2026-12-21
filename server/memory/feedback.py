"""Trusted owner turns only. A model hint, quotation or bare assent never writes Memory."""
from datetime import timedelta
import json
import re
from uuid import uuid4
from zoneinfo import ZoneInfo

from cryptography.fernet import InvalidToken

from server.evidence.store import identity
from server.state import now
from . import store

LANG = {'한국어': 'ko', '영어': 'en', '일본어': 'ja'}
COMMAND = re.compile(r'(앞으로|이번 주만|이번만) (?:이 계정 )?일정 요약[은을] '
                     r'(한국어|영어|일본어)로 (?:해 ?줘|해 ?주세요|바꿔 ?줘)[.!]?')
COMPLAINT = re.compile(r'(?:왜 이렇게 늦게 알려 ?(?:줘|줬어|주세요)|알림이 너무 늦었어)[?!.]* *(.*)')
IMMEDIATE = re.compile(r'(?:앞으로|다음엔|다음에는?|다음부터는?|항상|매번)? *(?:이 계정의? *)?'
                       r'(?:회의 중(?:에도?|이라도)? *)?(?:면접 *(?:시간|일정)? *'
                       r'(?:변경(?:은|을|만|이 있으면)?|이? *바뀌면) *)?'
                       r'(?:회의 중(?:에도?|이라도)? *)?(?:바로|즉시) *알려 ?(?:줘|주세요)[.!?]*')


def alert_intent(text):
    """An owner turn may request an explanation and a future change together."""
    text = ' '.join(text.split())
    complaint = COMPLAINT.fullmatch(text)
    clause = complaint[1] if complaint else text
    if IMMEDIATE.fullmatch(clause):
        action = 'confirm' if '면접' in clause and '회의 중' in clause else 'clarify'
    elif clause.rstrip('.!?') in ('다음엔', '다음에는', '다음부터', '다음부터는'):
        action = 'clarify'
    elif clause.rstrip('.!?') in ('이번만이야', '이번만', '아니', '아니요', '싫어', '그대로 둬') or not text:
        action = 'unchanged'
    elif complaint:
        action = 'explain'
    else:
        action = 'unrecognized'
    return action, bool(complaint)


def direct(db, vault, grant, event, text, task, zone):
    db.execute('DELETE FROM prevention.memory_prompt')
    text = ' '.join(text.split())
    complaint = COMPLAINT.fullmatch(text)
    clause = complaint[1] if complaint else text
    match = COMMAND.fullmatch(clause)
    if not match:
        action, _ = alert_intent(text)
        if action == 'confirm':
            # The generic Memory path cannot issue a proposal-bound confirmation.
            return 'clarify'
        return 'unchanged' if action == 'unrecognized' else action
    duration, language = match.groups()
    scope = {'앞으로': 'base', '이번 주만': 'period', '이번만': 'task'}[duration]
    if scope == 'task' and not task:
        return 'clarify'
    end = None
    if scope == 'period':
        if not zone:
            return 'clarify'
        local = now().astimezone(ZoneInfo(zone))
        end = (local + timedelta(days=7-local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    field = store.Field('self', 'summary.lang', LANG[language], event, 'preference', scope=scope, until=end)
    return store.write(db, vault, grant, field, [[event]], task=task if scope == 'task' else None, replace=True)


def propose(db, vault, binding, language, originals):
    # Stateless challenge returned only to the trusted conversation adapter.
    if language not in LANG.values() or not originals or len(set(originals)) != len(originals):
        raise ValueError('invalid candidate')
    for ref in originals:
        store.message(ref)
    stamp = now()
    payload = dict(binding=binding, language=language, originals=list(originals),
                   issued=stamp.timestamp(), expires=(stamp + timedelta(minutes=5)).timestamp(), id=str(uuid4()))
    db.execute('DELETE FROM prevention.memory_prompt')
    db.execute('INSERT INTO prevention.memory_prompt (question,expires_at) VALUES (%s,%s)',
               (identity('memory.question', payload['id']), stamp + timedelta(minutes=5)))
    return vault.encrypt(json.dumps(payload).encode())


def respond(db, vault, grant, binding, challenge, event, answer):
    try:
        payload = json.loads(vault.decrypt(challenge))
    except (InvalidToken, TypeError, ValueError):
        raise PermissionError from None
    if payload['binding'] != binding or not payload['issued'] <= now().timestamp() < payload['expires']:
        raise PermissionError
    if not db.execute('DELETE FROM prevention.memory_prompt WHERE question=%s AND expires_at>%s',
                      (identity('memory.question', payload['id']), now())).rowcount:
        return 'unchanged'
    if answer not in ('네', '응', '네, 그렇게 해줘'):
        return 'unchanged'
    if not store.mark(db, identity('memory.answer', event), 'consumed'):
        return 'unchanged'
    field = store.Field('self', 'summary.lang', payload['language'], event, 'preference', 'confirmed')
    return store.write(db, vault, grant, field, [[*payload['originals'], event]], replace=True)
