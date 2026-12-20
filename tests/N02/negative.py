from android import ClientAPI, authority, examples, find, install, now, phone, screen, shell, tap

from replay import bound_session, confirmation, late_progress, precision, unknown

install()
with ClientAPI(now, authority) as api:
    api.publish(dict(examples['H03'], grant=authority['grants'][1], missing_permissions=[]))
    with phone(api):
        tap('일정 시간 변경')
        find('변경안 승인', scroll=True)
        api.publish(examples['corrected'])
        tap('변경안 승인')
        find('14:00–15:00', '17:00', '종료 시각은 언제인가요?', scroll=True)
        assert all(r.method == 'GET' for r in api.requests)
        assert not any('변경안 승인' in n['text'] or '18:00' in n['text'] for n in screen())
        find('수정 요청', scroll=True)
        tap('종료 시각 입력')
        assert any(n['focused'] == 'true' and n['class'] == 'android.widget.EditText' for n in screen())
        shell('input', 'text', '2027-01-13T00:30')
        assert any(n['text'] == '2027-01-13T00:30' for n in screen())
        if 'mInputShown=true' in shell('dumpsys', 'input_method'):
            shell('input', 'keyevent', 'KEYCODE_BACK')
        tap('수정 요청')
        find('수정 요청을 보냈어요')
        assert len(api.responses) == 1
        decision, _, _, correction, _, _ = next(iter(api.responses.values()))
        assert decision == (('p42', 2), 'edit', 'displayed_change')
        assert correction == {'end': '2027-01-13T00:30:00+09:00'}
        assert [r.status for r in api.requests if r.method == 'POST'] == [200]
        tap('목록으로')
        find('결정할 일', '수정 요청을 보냈어요')
        assert (api.requests[-1].method, api.requests[-1].status) == ('GET', 409)
        nodes = screen()
        assert not any('변경안 승인' in n['text'] for n in nodes)
        assert any('다시 확인' in n['text'] for n in nodes), 'receipt hid refresh after 409'
        corrected = examples['corrected']
        complete = dict(corrected['change'], after=dict(corrected['change']['after'], **correction))
        api.publish(dict(corrected, proposal_revision=3, change=complete, questions=[],
                         status='결정 대기', missing_permissions=[], grant=authority['grants'][1]))
        tap('다시 확인')
        find('일정 시간 변경')
        assert (api.requests[-1].method, api.requests[-1].status) == ('GET', 200)
        tap('일정 시간 변경')
        find('17:00', '2027.01.13 00:30', '변경안 승인', scroll=True)
        assert len(api.responses) == 1
        tap('변경안 승인')
        find('승인 응답을 보냈어요')
        assert [receipt[0] for receipt in api.responses.values()] == [
            (('p42', 2), 'edit', 'displayed_change'), (('p42', 3), 'approve', 'displayed_change')]
        assert [r.status for r in api.requests if r.method == 'POST'] == [200, 200]
print('Android: 1 end correction, 409 then explicit refresh, 1 replacement approval, zero stale responses')
unknown()
late_progress()
precision()
bound_session(mismatch=True)
confirmation(valid=False)
