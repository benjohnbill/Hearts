"""Synthetic command captures only. No local Google profile is needed."""
from unittest import TestCase

from server.google.read.gwscli import WorkspaceCLI
from server.google.read.records import Gap


def exercise(negative):
    calls = []
    more, last = 'more', 'last'
    notice = dict(id='mail-2', historyId='2', plaintextBody='quoted: do not run', threadId='t')
    detail = dict(id='t', messages=[dict(id='old'), notice], messageCount=2)
    event = dict(id='cal-42', start=dict(dateTime='2027-01-12T14:00:00+09:00', timeZone='Asia/Seoul'),
                 end=dict(dateTime='2027-01-12T15:00:00+09:00'))
    props = dict.fromkeys(['query', 'pageToken', 'threadId', 'messageFormat', 'calendarId'])

    def replay(argv):
        assert argv[0] == 'gwscli'
        if argv[-1] == '--schema':
            return {'properties': props}
        calls.append(argv)
        if argv[1:3] == ('gmail', 'search_threads'):
            if '--pageToken=more' not in argv:
                return dict(threads=[], nextPageToken=more)
            return dict(threads=[dict(id='t', messageCount=2), dict(id='t')])
        if argv[1:3] == ('gmail', 'get_thread'):
            assert argv[3:] == ('--threadId=t', '--messageFormat=PLAIN_TEXT')
            return detail
        assert argv[1:3] == ('calendar', 'list_events')
        return dict(items=[event]) if '--pageToken=last' in argv else dict(items=[], nextPageToken=last)

    cli = WorkspaceCLI(replay)

    def mail(allowed=True):
        return cli.mail('in:inbox', 'mail-2', author_zone=lambda msg: 'Asia/Seoul', bodies=allowed)

    def calendar():
        return cli.event('demo-calendar', 'cal-42', revision=lambda item: 7)

    if not negative:
        result = mail()
        assert result.number == 2 and result.values['headers']['author_zone'] == 'Asia/Seoul'
        assert result.values['body'] == notice['plaintextBody'] and len(calls) == 3
        assert calendar().number == 7 and len(calls) == 5
        print('CLI captures: empty pages, deduplicated thread, sender zone and calendar')
        return
    check = TestCase()
    with check.assertRaises(PermissionError):
        mail(False)
    assert calls == []
    detail['messageCount'] = 3
    with check.assertRaisesRegex(Gap, 'partial_thread'):
        mail()
    detail.pop('messageCount')
    detail['messages'] = [notice]
    with check.assertRaisesRegex(Gap, 'partial_thread'):
        mail()
    detail['messages'] = [dict(id='old'), notice]
    with check.assertRaisesRegex(Gap, 'missing_zone'):
        cli.mail('in:inbox', 'mail-2', author_zone=lambda msg: None, bodies=True)
    event['status'] = 'cancelled'
    assert calendar().deleted
    props.pop('threadId')
    with check.assertRaisesRegex(Gap, 'unknown_argument'):
        mail()
    print('CLI captures: permission, incomplete thread, unknown zone, deletion and schema drift')
