# Hearts #118 · ③ Android와 알림

②가 구현한 D13의 동의·조회·해제 API를 Android 화면에 연결하세요. ①의 설명을 같은 제안 판본에 표시하고, 최종 발송 직전에 서버에서 알림 허용 여부를 다시 확인해 주세요.

[공통 안내](README.md)와 [D13·C16 연동 기준](integration.md)을 먼저 확인하세요. 아래 예시는 fa9bbc3 기준입니다. 최신 커밋에서 달라진 부분은 실제 코드와 대조하세요.

## ③이 구현할 순서

### 1. D02에 제안과 피드백 화면 연결

[D02 #37](https://github.com/benjohnbill/Hearts/issues/37)의 `apps/android/delivery`, `server/fcm`, `tests/D02`, `server/migrations/D02`를 확인하세요. FCM은 PushTransport로 불투명한 참조만 전달하세요. 표시 직전과 열 때 세션·계정·최신 판본을 검증하고, 상태 판본에 공백이 있으면 최신 상태와 이력을 다시 읽으세요. 제안 판본과 Task 상태 판본을 섞지 마세요.

[인증 처리](../../../server/responses/module.py)를 재사용하세요. Android는 `X-Device-Session`에 실제 발급된 세션 자격 증명을 보냅니다. 기기 ID를 대신 넣지 마세요. 쿠키 방식 POST에는 등록된 Origin이 필요합니다. 로그인한 화면에서만 상세 내용을 표시하세요.

| 동작 | 메서드와 경로 |
|---|---|
| 질문·불만 입력 | `POST /v1/proposals/{proposal_id}/alert-feedback` |
| 명시적 동의·거절 | `POST /v1/proposals/{proposal_id}/alert-feedback/confirm` |
| 현재 상태 조회 | `GET /v1/accounts/{account_id}/agents/{agent_id}/interview-alerts` |
| 해제 | `POST /v1/accounts/{account_id}/agents/{agent_id}/interview-alerts/disable` (빈 본문) |

**질문 요청**은 위 피드백 경로에 아래 JSON을 전송하세요. `proposal_revision`은 현재 연 제안의 양의 정수 판본, `text`는 최대 1,000자입니다. 계정·비서·승인 필드를 추가하지 마세요.

```json
{"proposal_revision":1,"text":"다음에는 바로 알려줘"}
```

**기능이 켜진 서버의 질문 응답 예시**입니다. 예시의 변수에는 실제 응답값을 사용하세요. 토큰은 메모리에만 잠시 보관하고 환경 변수나 로그에 기록하지 마세요.

```json
{
  "account_id": "demo-personal",
  "agent_id": "career",
  "meeting_policy": "interview_opt_in",
  "saved": false,
  "enabled": false,
  "preference_changed": false,
  "proposal_revision": 1,
  "action": "clarify",
  "message": "앞으로 이 계정의 면접 시간 변경만 회의 중에도 바로 알려드릴까요?",
  "explanation_requested": false,
  "confirmation_token": "${CONFIRMATION_TOKEN}",
  "expires_at": "${EXPIRES_AT}"
}
```

- 응답의 계정·비서와 사용자 화면의 선택이 일치하는지 확인하세요. `action`이 `clarify` 또는 `confirm`이고 유효한 `confirmation_token`과 `expires_at`이 있을 때만 계정·비서 이름, 서버 질문, 동의·거절 버튼을 함께 표시하세요. 서버에서 기능을 끄면 토큰 없이 `clarify`가 올 수 있습니다.
- `restricted`는 정책 안내, `unchanged`는 유지, `unrecognized`는 다시 묻기입니다. `explain`과 복합 발화는 별도 필드 `explanation_requested`를 확인하세요. C16 미연동 시 이유를 임의로 생성하지 마세요.
- 동의 버튼을 눌렀을 때만 아래 요청을 보내세요. 거절은 `accept:false`이며 이미 켜 둔 설정을 끄지 않습니다. 무응답이나 “네”만으로 동의 처리하지 마세요.

```http
POST /v1/proposals/{proposal_id}/alert-feedback/confirm
Content-Type: application/json

{"proposal_revision":1,"confirmation_token":"${CONFIRMATION_TOKEN}","accept":true}
```

**설정 응답 예시**입니다. 확인·조회·해제는 같은 상태 필드를 반환합니다.

```json
{"account_id":"demo-personal","agent_id":"career","meeting_policy":"interview_opt_in","saved":true,"enabled":true,"preference_changed":true}
```

- 토큰은 43자이며 같은 소유자·계정·비서·기기·제안·판본·권한에 묶입니다. 최대 5분과 제안 만료 중 이른 시각까지만 유효합니다. 새 질문, 후속 피드백, 해제 시 기존 질문을 버리세요. 중복 탭을 막고 요청 결과가 불명확하면 먼저 GET으로 확인하세요.
- `saved`는 저장한 동의, `enabled`는 서버 정책을 반영한 설정 상태, `preference_changed`는 이번 요청으로 변경됐는지 여부입니다. 설정 화면은 GET으로 새로 읽고 해제 후 반환 상태를 표시하세요. 원래 제안이 만료돼도 해제할 수 있습니다. 기기에 독립된 선호를 저장하지 마세요.
- 403·404면 상세 정보를 숨기고, 409면 해당 질문·토큰을 폐기한 뒤 제안과 설정을 다시 조회하세요. 422면 요청 필드·타입을 확인하세요. 실패한 동의를 새 판본에 자동 적용하지 마세요.

### 2. D04의 표시 직전 검사 연결

[D04 #56](https://github.com/benjohnbill/Hearts/issues/56)은 C00·①의 C09 합류 여부를 확인하고 `server/delivery`, `apps/web/alerts`, `tests/D04`, `server/migrations/D04`에서 진행하세요. ①의 C03은 이미 예외를 반영해 제안 후보를 만듭니다. 회의 중 제안의 최종 검사는 **서버의 인증된 계정 트랜잭션**에서 아래와 같이 수행하세요.

```python
reason = registry.policies["meeting_proposal_block"](
    tx, device, creds, proposal_id, proposal_revision,
    at=now(), next_review=review_at, confirmed_deadline=deadline_or_none,
    deferred=deferred, quiet=quiet, duplicate=duplicate, authorized=authorized,
    user_allows_urgent=user_allows_urgent,
    device_allows_urgent=device_allows_urgent,
)
```

- Android가 이 함수를 직접 호출하거나 위 사실을 결정하지 않습니다. 서버에서 현재 세션과 제안 판본을 검증하고 신뢰할 수 있는 시각과 정책 값을 전달하세요. [호출 예제](../../../tests/M01/alerts.py)의 `exercise_consent`와 [구현](../../../server/memory/alerts.py)의 `delivery_block`을 참고하세요.
- `suppress`, `expired`, `deferred`, `meeting`, `quiet` 중 하나가 반환되거나 권한·판본 검사에서 예외가 발생하면 표시하지 마세요. `None`일 때만 나머지 D04 검사를 계속하세요. 일반 알림용 `meeting_alert_block`만 먼저 호출해 회의 중 제안을 일괄 차단하면 D13 예외가 작동하지 않습니다.
- K10 Outbox를 재사용하고 지정 기기 1대, 사용자 전체 일반 알림 하루 3건, 실패 확정 시 대체 기기 1회를 지키세요. 전송 불명·앱 미열람을 실패로 간주하지 마세요. 대기 중 해제·거절·해결·권한 철회가 있었으면 재검사하고 오래된 표시를 제거하세요.

## ③ 핵심 검증 세 가지

1. **기본 상태** — 회의 중 표시 0회, 11:50 재조회 후 불일치가 남으면 표시 1회입니다. 11:40 사용자가 직접 수정한 경우 0회입니다. 조회 실패는 확인 불가로 표시하세요.
2. **다음 주 동의와 철회** — 각 회차를 초기화하세요. 기능 활성화와 확인을 모두 충족한 새 면접은 회의 중 1회, 중복 추가 표시 0회입니다. 무응답·거절·이번만으로 새 설정이 생기지 않습니다. 미분류·다른 계정·다른 비서·해제 후에는 예외로 인한 표시가 0회입니다. 동일 확인 요청을 반복해도 설정은 한 건입니다.
3. **우선순위** — 11:30 확정 응답 기한이 있는 대조군은 기존 긴급 규칙으로 처리하세요. 명시적 보류 시 11:25 전 표시 0회, 방해 금지 중 긴급 예외는 사용자와 기기 모두 허용한 경우에만 가능합니다. 표시 직전 권한 철회 시 0회입니다.
