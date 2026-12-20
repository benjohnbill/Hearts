"""K04 sign-in, source grants and separate explicit C06 approval at 13:00."""
from contextlib import contextmanager
from urllib.parse import urlsplit

from server.calendar.evidence.module import Refresh
from server.evidence.store import Notice
from server.google.read.wire import Binding, CALENDAR
from tests.C02.fixture import EVENT, clock
from tests.C06.scenarios import decide, view
from tests.K04.fixture import fixture, route
from tests.replay.transport import transport


@contextmanager
def approved(name, url):
    clock('12:50')
    with fixture() as (registry, client), transport(urlsplit(url).netloc) as proxy:
        owner = client.login('demo-user' if name != 'budget' else 'outside-budget')['owner_id']
        bindings = {}

        def connect(source):
            uri = client.start(operation='connect', agent_id='career', purpose='compare',
                               mail_source=source, calendar_source=EVENT)
            headers, event = client.call('/v1/access/complete', client.provider.code(uri, name))['grants']
            body, = client.extend(headers, 'body', subject=name)['grants']
            return body, event

        def process(grant, fields):
            bindings[grant['grant_id']] = Binding(owner, grant['account_id'], 'career', 'demo-personal',
                grant['source_ref'], grant['operation'], fields)
            until = '13:01' if name == 'early' else '13:40'
            return client.call('/v1/access/grants', dict(route(grant), operation='aws', recipient='hearts',
                purpose='compare', channel='internal',
                fields=['body.start'] if name == 'narrow' and grant['source_ref'] == 'mail-3' else list(fields),
                valid_until=f'2027-01-11T{until}:00+09:00'))['grant_id']

        mail, event = connect('mail-2')
        calendar = process(event, CALENDAR)
        original = process(mail, ('body',))
        additional = ()
        if name in ('correction', 'conflict', 'narrow', 'late_mail'):
            correction, _ = connect('mail-3')
            additional = (process(correction, ('body',)),)
        registry.policies['google_read'].configure_replay(f'http://127.0.0.1:{proxy.server_port}', bindings)
        clock('13:00')
        credentials = (client.credential,)
        request = Refresh(event['account_id'], 'career', 'opportunity-' + name, 1, 'first', calendar, (original,))
        actual, notice = registry.policies['calendar_evidence'].refresh(credentials, request).observations
        apply = registry.policies['apply_observation']
        apply(credentials, notice, grant_id=original, notice=Notice(EVENT, 'organizer'))
        apply(credentials, actual, grant_id=calendar)
        write, = client.extend(event, 'write', subject=name)['grants']
        if name in ('occurrence', 'withdraw_share'):
            from tests.C07.occurrence import seed
            approval = seed(registry, client, request, event, actual, notice, write, mail['grant_id'])
        else:
            card = registry.policies['calendar_decision'].decide(credentials, request)
            path = '/v1/proposals/' + card['proposal_id'] + '/direct'
            approval = client.call(path, decide(view(client, path, write), 'direct'))
        with registry.policies['authenticated'](credentials, **route(event)) as (tx, device):
            scope = tx.scope
        yield registry, client, scope, write, approval, additional
