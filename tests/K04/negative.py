from tests.K03.fixture import cluster, compose


def public_id_is_not_a_credential():
    from tests.K04.fixture import fixture
    with fixture() as (_, client):
        info = client.login()
        client.call('/v1/access/settings', headers=[('X-Device-Session', info['device_session'])], expected=403)


def oidc_is_bound_to_issuer_browser_and_single_challenge():
    from server.state import now
    from tests.K04.fixture import Client, Provider, fixture

    with fixture() as (_, client):
        provider = client.provider
        path = '/v1/access/complete'
        other = Client(client.port, provider)
        client.call('/v1/access/start', {'operation': 'sign_in'}, expected=403, origin='https://wrong.invalid')
        code = provider.code(client.start(), 'owner')
        other.call(path, code, expected=403)
        client.call(path, code)
        client.call(path, code, expected=403)
        at = int(now().timestamp())
        for changes in [dict(iss='wrong'), dict(aud='wrong'), dict(azp='wrong'), dict(nonce='wrong'),
                        dict(exp=at), dict(iat=at + 1), dict(sub=''), dict(nonce=None)]:
            bad = provider.code(other.start(), 'owner', **changes)
            assert other.call(path, bad, expected=403) == {'code': 'not_permitted'}
        for field in ('iss', 'aud', 'sub', 'iat', 'exp', 'nonce'):
            bad = provider.code(other.start(), 'owner')
            del provider.codes[bad['code']][1][field]
            other.call(path, bad, expected=403)
        genuine = provider.signer
        provider.signer = Provider().signer
        other.call(path, provider.code(other.start(), 'owner'), expected=403)
        provider.signer = genuine
        provider.outage = True
        other.call(path, provider.code(other.start(), 'owner'), expected=403)
        assert 'hearts_session' not in other.cookies
        client.call('/v1/access/settings')


def lost_device_and_rotation():
    from tests.K04.fixture import Client, fixture

    with fixture() as (_, laptop):
        phone = Client(laptop.port, laptop.provider)
        laptop.login()
        device = phone.login()['device_session']
        session = '/v1/access/session'
        settings = '/v1/access/settings'
        first = phone.credential
        phone.call(session, {'operation': 'companion'})
        second = phone.credential
        assert first != second
        both = [('Cookie', f'hearts_session=\"{first}\"'), ('X-Device-Session', second)]
        assert phone.call(settings, headers=both)['device_session'] == device
        phone.call(session, {'operation': 'rotate'})
        phone.call(settings, headers=both, expected=403)
        assert phone.call(settings, headers=both[:1])['device_session'] == device
        assert phone.call(settings)['device_session'] == device
        laptop.call(session, {'operation': 'revoke', 'device_session': device})
        phone.call(settings, headers=both[:1], expected=403)
        phone.call(settings, expected=403)
        laptop.call(settings)


def progress_rechecks_every_credential_and_current_authority():
    from unittest import TestCase
    from tests.K04.fixture import Client, fixture, schedule
    from server.gates import Ref, require
    from contracts import handoffs
    from server.state import now

    with fixture() as (registry, client):
        client.login('progress-owner')
        phone = Client(client.port, client.provider)
        device = phone.login('progress-owner')['device_session']
        first = phone.credential
        phone.call('/v1/access/session', {'operation': 'companion'})
        second = phone.credential
        headers, calendar = client.connect()['grants']
        resource = schedule(registry, client, headers, 'read-authorized')
        valid = [('Cookie', f'hearts_session=\"{first}\"'), ('X-Device-Session', second)]
        stale = registry.policies['progress'](device, 'read-authorized', 'read')
        scope, envelope = stale
        checker = registry.policies['progress_at_use']
        for suffix in ['', '/history']:
            path = resource + suffix
            result = client.call(path, headers=valid + valid)
            record = result[0] if suffix else result
            assert record['device_session'] == device and record['checkpoint'] == 'held'
            assert all(value not in str(result) for value in (first, second))
            for bad in [[], valid + [('Cookie', 'hearts_session=')], valid + [('X-Device-Session', 'bad')],
                        valid + [('Cookie', f'hearts_session={client.credential}')],
                        [('X-Device-Session', device)], [('Cookie', 'hearts_session=\"invalid')]]:
                client.call(path, headers=bad, expected=403)
        with registry.database.transaction(scope) as tx:
            for key, value in [('owner_id', 'stale'), ('grant', calendar['grant']), ('device_session', 'other')]:
                with TestCase().assertRaises(PermissionError):
                    checker(tx, device, 'read-authorized', 'read', dict(envelope, **{key: value}),
                            credentials=(first, second))
        phone.call('/v1/access/session', {'operation': 'rotate'})
        with registry.database.transaction(scope) as tx:
            with TestCase().assertRaises(PermissionError):
                checker(tx, device, 'read-authorized', 'read', envelope, credentials=(first, second))
        for suffix in ['', '/history']:
            client.call(resource + suffix, headers=valid, expected=403)
            client.call(resource + suffix, headers=valid[:1])
        client.revoke(headers)
        with registry.database.transaction(scope) as tx:
            with TestCase().assertRaises(PermissionError):
                checker(tx, device, 'read-authorized', 'read', envelope, credentials=(first,))
            with TestCase().assertRaises(PermissionError):
                require(tx, Ref('revoke', headers['grant_id']))
            # H09 has not reached its consumer. The read is already prevented.
            notices = registry.policies['pending_changes'](tx, device, credentials=(first,))
            record, authority = notices[0]
            assert record['grant_id'] == headers['grant_id']
            handoffs.receive('H09', record, session=device, authority=authority, now=now())
        for suffix in ['', '/history']:
            client.call(resource + suffix, expected=403)
        still_current = schedule(registry, client, calendar, 'calendar-authorized')
        client.call(still_current)
        client.call('/v1/access/session', {'operation': 'revoke', 'device_session': device})
        phone.call(still_current, expected=403)
        client.call(still_current + '/history')


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1:
        from tests.K04.destinations import destination_permissions
        from tests.K04.interrupted import interrupted_read
        from tests.K04.timing import aws_expiry, collection_expiry, device_expiry, total_deadline
        from tests.K04.fixture import run
        from tests.K04.withdrawal import (late_response_and_disconnect, read_admission, read_start_order,
                                          stale_read_history, withdrawal_order)
        run(public_id_is_not_a_credential, oidc_is_bound_to_issuer_browser_and_single_challenge,
            lost_device_and_rotation, progress_rechecks_every_credential_and_current_authority,
            destination_permissions, withdrawal_order, late_response_and_disconnect, read_admission, read_start_order,
            stale_read_history, interrupted_read, aws_expiry, collection_expiry, device_expiry, total_deadline)
    else:
        with cluster():
            compose('run', '--rm', '-T', 'worker', 'python', '-m', 'tests.K04.negative', 'inside')
