"""Compare all pages of the current, authorized replay range. Never guess an end."""
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from server.google.read.module import Read
from server.google.read.records import Gap, instant, pages
from server.google.read.wire import collect
from server.state import now

from . import wire


@dataclass(frozen=True)
class Review:
    reason: str
    question: str | None = None


def occurrence(change, current):
    if current.deleted:
        return Review('deleted')
    fields = current.values
    if fields.get('attendees_complete') is not True:
        return Review('partial_attendees')
    attendees = fields.get('attendees')
    if not isinstance(attendees, list):
        return Review('partial_attendees')
    labels = [a['name'] for a in attendees if isinstance(a, dict) and isinstance(a.get('name'), str)]
    if len(set(labels)) != len(labels):
        return Review('ambiguous_recipient', '동명이인 중 누구에게 알릴까요? 참석자 계정을 확인해 주세요.')
    if any(not isinstance(a, str) or not a.strip() for a in attendees) or len(set(attendees)) != len(attendees):
        return Review('invalid_attendees')
    if attendees != change['recipients']:
        return Review('attendees_changed')
    if attendees:
        if change['effects'] != ['일정 시간 변경', '참석자 통지']:
            return Review('needs_notification_approval')
    elif change['effects'] != ['일정 시간 변경']:
        return Review('effects_changed')
    if (current.source != change['target'] or current.number != change['target_revision']
            or fields['time_zone'] != change['time_zone']
            or any(instant(fields[k]) != instant(change['before'][k]) for k in ('start', 'end'))
            or fields['recurrence'] != change.get('occurrence')):
        return Review('target_changed')


def check_mail(fetch, remote, known, permitted, zone, since):
    original = {}
    other = {}
    baseline = None
    for page in pages(fetch, 'next'):
        read_id = page.get('read_id')
        observed = instant(page.get('observed_at'))
        if (page.get('account_id') != remote or not isinstance(read_id, str) or not read_id.strip()
                or not since <= observed <= now() or baseline and baseline != (read_id, observed)
                or page.get('coverage') != ('partial' if page.get('next') else 'complete')
                or not isinstance(page.get('items'), list)):
            raise Gap('incomplete_range')
        baseline = read_id, observed
        for item in page['items']:
            if not isinstance(item, dict) or item.get('deleted', False) is not False:
                raise Gap('invalid_notice')
            source, version = item.get('source_ref'), item.get('source_revision')
            if not isinstance(source, str) or source not in permitted:
                raise Gap('notice_scope')
            body = item.get('body')
            if type(version) is not int or version < 1 or not isinstance(body, dict):
                raise Gap('invalid_notice')
            if source in known:
                if (version, body) != known[source]:
                    raise Gap('notice_changed')
                original[source] = (version, body)
            elif other.setdefault(source, (version, body)) != (version, body):
                raise Gap('notice_conflict')
    if original != known:
        raise Gap('missing_notice')
    if not other:
        return None
    if len(other) == 1:
        _, correction = next(iter(other.values()))
        parent = correction.get('corrects')
        if isinstance(parent, str) and parent in known and 'end' not in correction:
            start = instant(correction.get('start')).astimezone(ZoneInfo(zone))
            if start != instant(known[parent][1]['start']):
                return Review('needs_end', f"공지에서 시작 시간이 {start:%H:%M}로 바뀌었어요. "
                              "종료 시간은 언제인가요? 변경하려면 다시 승인해 주세요.")
    return Review('notice_conflict', '서로 다른 공지가 있어요. 어느 공지를 기준으로 할까요?')


def inspect(registry, creds, snapshot, change, recheck):
    def fetch(index):
        binding = snapshot.bindings[index]
        read = Read(registry, binding, creds, *snapshot.pairs[index])
        def page(cursor):
            recheck()
            return snapshot.transport.request(binding, cursor, read.send)
        return page

    since = now()
    remote = snapshot.bindings[0].remote
    try:
        wire.check_access(snapshot.endpoint, remote)
        event, _, observed = collect(snapshot.bindings[0], fetch(0))
        if not since <= observed <= now():
            raise Gap('stale_target')
        problem = occurrence(change, event)
        if problem:
            return problem
        # K02 serves a single complete mailbox range including empty pages.
        # Additional sources must have their own current K04 collection and
        # processing grants before any correction can be interpreted.
        issue = check_mail(fetch(1), remote, snapshot.notices, {b.source for b in snapshot.bindings[1:]},
                           change['time_zone'], since)
        wire.check_access(snapshot.endpoint, remote)
        return issue
    except Gap as error:
        return Review(str(error))
