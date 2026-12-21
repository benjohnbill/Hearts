# Hearts #118 · ① 판단과 설명

②가 구현한 D13을 활용해 보류·즉시 제안의 판단 근거를 보존하고, ③이 선택한 제안 판본의 이유를 확인할 수 있도록 C16을 연결해 주세요.

[공통 안내](README.md)와 [D13·C16 연동 기준](integration.md)을 먼저 확인하세요. 아래 예시는 fa9bbc3 기준입니다. 최신 커밋에서 달라진 부분은 실제 코드와 대조하세요.

## ①이 구현할 순서

### 1. 복구 경로와 설명 경로를 구분하세요

- [C08 #42](https://github.com/benjohnbill/Hearts/issues/42)과 [C09 #45](https://github.com/benjohnbill/Hearts/issues/45)가 아직 없다면 C08부터 진행하세요. C08은 `server/verification`, `tests/C08`, `server/migrations/C08`에서 허용된 원본 재조회로 미시도·반영·최종 미반영·불명을 구분합니다. 응답 유실만으로 재발송하지 마세요. 불명 상태에서는 같은 작업의 잠금을 유지합니다.
- C09는 `server/restart`, `tests/C09`, `server/migrations/C09`에서 재시작 전 중지·철회·할당·체크포인트를 재검사합니다. 재시작으로 추가 발송이 생기지 않았다는 근거를 ③의 D04에 넘기세요. C16의 설명 계약과 원래 판단 기록 설계는 병행할 수 있습니다.

### 2. 기존 C03의 예외 판정을 사용하세요

[등록된 UserCalendar](../../../server/responses/policy.py)가 [C03의 decide](../../../server/calendar/decision/module.py)를 호출합니다. 아래는 기존 경로를 호출하는 예시입니다. 동일한 판정기를 새로 만들지 마세요.

```python
from server.evidence.store import Notice

# 서버 어댑터가 대상, 주최자, 인용 여부와 면접 분류를 확인한 합성 사례
notice = Notice(event["source_ref"], "organizer", category="interview")
api = registry.policies
api["apply_observation"](creds, mail, grant_id=refresh.mail[0], notice=notice)
api["apply_observation"](creds, event, grant_id=refresh.calendar)
decision = api["calendar_decision"].decide(
    creds, refresh, in_meeting=True, meeting_end=meeting_end
)
```

- 예시는 C02가 반환한 `event, mail` 한 쌍과 시간대가 있는 `meeting_end`를 사용합니다. 실제 입력에서 면접이라는 증거가 없으면 [K07 Notice](../../../server/evidence/store.py)의 `category=None`을 유지하세요. 제목, 사용자 요청이나 에이전트 이름만으로 면접을 확정하지 마세요. 신뢰할 수 있는 분류 공급 여부를 확인해 보고하세요.
- C03은 이미 `interview_opted_in(tx)`과 `interview_exception(tx, result, records)`을 호출합니다. 후자는 허가된 C02·K07 결과에서 시작 시각 불일치, 동일한 계정·비서, 모든 관련 공지의 대상과 판본, 주최자·비인용·면접 분류를 검사합니다. 기존 사용자 보류를 풀거나 `in_meeting=False`로 바꾸지 마세요.
- `None`이면 이번 호출에 새로 보낼 결정이 없습니다. `defer`이면 원래 대기 사유와 깨울 시각을 기록하세요. `notify_now`이면 현재 제안 후보를 ③에 넘기세요. 표시 직전 ③이 `meeting_proposal_block`으로 다시 확인합니다. C03의 판단을 기기 표시 성공으로 집계하지 마세요.

### 3. C16에서 원래 이유를 보존하세요

[C03의 _save](../../../server/calendar/decision/module.py)는 같은 기회 행을 갱신합니다. 나중에 현재 행만 조회하면 최초 대기 이유가 사라질 수 있습니다. 최초 인지 시각, 당시 회의 종료 예정 시각, 확인된 기한 유무, 대기·예외 판단 근거와 원본 판본을 보존하세요. 실제 재확인 시각은 재조회가 이뤄진 뒤 따로 기록하세요. 제안이 생기기 전에는 기회 ID로 연결하고, 이후 해당 제안 ID와 판본을 명시적으로 연결하세요.

[C04의 scoped·verified](../../../server/responses/current.py)는 현재 제안의 권한과 유효성을 검사합니다. 과거 설명은 [K07 query·at_use](../../../server/evidence/module.py)로 당시 알 수 있었던 원본을 현재도 사용할 수 있는지 확인하세요. 현재 제안이 만료되거나 바뀌어 D13이 409를 반환하면 새 판본에 질문을 자동 이관하지 마세요. 과거 기록을 열 수 있는 권한과 별도 경로가 없다면 이유를 확인할 수 없다고 답하세요.

## ① 핵심 검증 세 가지

1. **기본 대기와 복구** — 11:10 보류 후 워커를 재시작하고 11:20 중복을 넣으세요. 11:50 양쪽 원본을 다시 읽고 불일치가 남을 때 현재 제안 1건, 재시작에 의한 추가 발송 0건을 확인하세요. 사용자가 11:40에 먼저 수정한 대조군은 제안 0건입니다.
2. **과거 설명** — 전달 후 회의를 바꿔도 최초 이유를 유지하세요. 권한 철회 시 세부 내용은 숨기고 유사한 공지가 둘이면 대상을 되물으세요. 반복 질문으로 새 Task·승인·알림·선호 변경이 생기지 않아야 합니다.
3. **다음 주 비교** — 기능 활성화와 명시적 동의를 모두 충족한 새 면접만 회의 중 즉시 후보 1건입니다. 무응답·거절·이번만은 초기값을 그대로 유지합니다. 미분류 공지, 다른 계정·비서, 해제 후에는 예외 적용 0건입니다. ③이 아직 없으면 후보 수까지만 보고하세요.
