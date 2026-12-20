from android import ClientAPI, authority, examples, find, install, now, phone, screen, shell, tap

from replay import late_progress, unknown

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
print('Android: corrected start, no assumed end, zero stale responses')
unknown()
late_progress()
