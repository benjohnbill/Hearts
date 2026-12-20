"""Offline adapter for reviewed Google Workspace CLI captures.

The injected runner replays argv against synthetic responses. No subprocess,
credentials or live route: the CLI cannot own K04's first network write.
Source revisions and the sender's IANA zone must be evidenced, not inferred
from an ETag, the viewing device's zone or a numeric UTC offset.
"""
from .records import Gap, Revision, instant, latest, pages, zone


class WorkspaceCLI:
    def __init__(self, replay):
        self.replay = replay

    def _read(self, service, action, **params):
        command = ('gwscli', service, action)
        schema = self.replay((*command, '--schema'))
        # Fail closed on changed discovery or unreviewed input flags.
        if not isinstance(schema, dict) or not isinstance(schema.get('properties'), dict):
            raise Gap('unknown_command')
        flags = []
        for key, value in params.items():
            if value is None:
                continue
            if key not in schema['properties'] or not isinstance(value, str) or not value.strip():
                raise Gap('unknown_argument')
            flags.append(f'--{key}={value}')
        reply = self.replay((*command, *flags))
        if not isinstance(reply, dict) or reply.get('error') or reply.get('requiresConfirmation'):
            raise Gap('unavailable')
        # The CLI may omit nextPageToken on the final page.
        return {'nextPageToken': None, **reply}

    def mail(self, query, source, *, author_zone, bodies):
        """Full thread access is a prerequisite. Never downgrade to a broader tool."""
        if bodies is not True:
            raise PermissionError
        found, seen = [], set()
        for page in pages(lambda p: self._read('gmail', 'search_threads', query=query, pageToken=p),
                          'nextPageToken'):
            if not isinstance(page.get('threads'), list):
                raise Gap('missing_threads')
            for thread in page['threads']:
                ref = thread.get('id') if isinstance(thread, dict) else None
                if not isinstance(ref, str) or not ref:
                    raise Gap('missing_thread')
                if ref in seen:
                    continue
                seen.add(ref)
                detail = self._read('gmail', 'get_thread', threadId=ref, messageFormat='PLAIN_TEXT')
                messages = detail.get('messages')
                counts = [obj['messageCount'] for obj in (thread, detail) if 'messageCount' in obj]
                if (detail.get('id') != ref or not isinstance(messages, list) or not messages or not counts
                        or any(type(count) is not int or count != len(messages) for count in counts)
                        or detail.get('nextPageToken')):
                    raise Gap('partial_thread')
                for message in messages:
                    if not isinstance(message, dict) or not message.get('id') or message.get('threadId', ref) != ref:
                        raise Gap('missing_message')
                    if message['id'] != source:
                        continue
                    number = str(message.get('historyId', ''))
                    if not number.isdecimal() or len(number) > 20 or not isinstance(message.get('plaintextBody'), str):
                        raise Gap('missing_message_fields')
                    found.append(Revision(source, int(number), {
                        'headers': {'author_zone': zone(author_zone(message))},
                        'body': message['plaintextBody'],
                    }))
        return latest(found, source)

    def event(self, calendar, occurrence, *, revision):
        """The caller supplies the ordered source revision from the capture, never an ETag."""
        source = f'{calendar}/{occurrence}'
        found = []
        for page in pages(lambda p: self._read('calendar', 'list_events', calendarId=calendar, pageToken=p),
                          'nextPageToken'):
            items = page.get('items')
            if not isinstance(items, list):
                raise Gap('missing_events')
            for item in items:
                if not isinstance(item, dict) or not item.get('id'):
                    raise Gap('missing_event')
                if item['id'] != occurrence:
                    continue
                if item.get('status') == 'cancelled':
                    found.append(Revision(source, revision(item), {}, deleted=True))
                    continue
                start, end = item.get('start'), item.get('end')
                if not isinstance(start, dict) or not isinstance(end, dict):
                    raise Gap('missing_interval')
                if instant(start.get('dateTime')) >= instant(end.get('dateTime')):
                    raise Gap('invalid_interval')
                found.append(Revision(source, revision(item), dict(
                    start=start['dateTime'], end=end['dateTime'], time_zone=zone(start.get('timeZone')))))
        return latest(found, source)
