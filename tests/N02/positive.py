from android import ClientAPI, authority, examples, find, install, now, phone, screen, tap

from replay import bound_session, confirmation, metadata, progress, status_only

install()
with ClientAPI(now, authority) as api:
    api.publish(examples['H03'])
    with phone(api):
        find('결정할 일', '합성 예시')
        tap('일정 시간 변경')
        find('demo-calendar/cal-42', '14:00–15:00', '16:00–17:00', 'mail-2', '0 KRW', '일정 쓰기', scroll=True)
        assert api.requests and all(req.method == 'GET' for req in api.requests)
        assert not any('변경안 승인' in node['text'] for node in screen())
with ClientAPI(now, authority) as api:
    api.publish(dict(examples['H03'], grant=authority['grants'][1], missing_permissions=[]))
    with phone(api):
        tap('일정 시간 변경')
        tap('변경안 승인')
        find('승인 응답을 보냈어요')
        posts = [r for r in api.requests if r.method == 'POST']
        assert [(r.path, r.status) for r in posts] == [('/v1/proposals/p42/responses', 200)]
        expected = examples['H04']
        assert api.responses == {posts[0].response_id: (
            ((expected['proposal_id'], expected['proposal_revision']), expected['response'], expected['scope']),
            expected['respondent_id'], expected['responded_at'], None, None, None)}
print('Android: view 0 responses, explicit approval 1 matching K01 receipt')
progress()
metadata()
status_only()
bound_session(mismatch=False)
confirmation(valid=True)
