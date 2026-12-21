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


def direct(db, vault, grant, event, text, task, zone):
    db.execute('DELETE FROM prevention.memory_prompt')
    text = ' '.join(text.split())
    complaint = re.fullmatch(r'(?:왜 이렇게 늦게 알려줘|알림이 너무 늦었어)[?!.]* *(.*)', text)
    clause = complaint[1] if complaint else text
    match = COMMAND.fullmatch(clause)
    if not match:
        if re.fullmatch(r'(?:다음에는|다음부터는?|앞으로) 바로 알려줘[.!]?', clause):
            return 'clarify'
        return 'explain' if complaint else 'unchanged'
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
