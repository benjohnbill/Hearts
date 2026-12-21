# #118 공통 연동과 재현 기준

[담당자 안내로 돌아가기](README.md) · [D13 구현 명세](../../../server/memory/D13.md) · [입력과 기대값](replay.json)

## ②가 구현한 D13

[API](../../../server/memory/alerts.py)와 [선호 저장·판정](../../../server/memory/interview.py)이 `main`에 있습니다. [M01 마이그레이션](../../../server/migrations/M01/003_interview_prompt.sql)까지 적용된 합성 DB를 사용하세요. 동의한 설정은 M01의 암호화된 `meeting.interview` 선호로 저장됩니다. 대기 중인 일회용 질문은 `prevention.interview_prompt`에 별도로 관리합니다.

| 서버 상태 | 기대 동작 |
|---|---|
| `HEARTS_INTERVIEW_ALERTS` 미설정 또는 `1` | 기본 정책은 `interview_opt_in`입니다. 사용자가 동의하기 전에는 `saved=false`, `enabled=false`이며 회의 대기를 유지합니다. |
| `HEARTS_INTERVIEW_ALERTS=0` 또는 잘못된 값 | `confirmed_deadline_only`로 새 동의와 예외 적용을 차단합니다. 기존 설정의 조회와 해제는 가능합니다. |
| 기능 활성화 + 본인 동의 + 근거 일치 | 동의한 사용자·계정·비서 범위에서 주최자가 공지한 면접 시작 시각 변경에 한해 회의 대기를 건너뛸 수 있습니다. |

이 예외도 **일반 알림**입니다. 보류·방해 금지·일일 한도·중복·권한·만료 검사는 유지하고 캘린더 쓰기는 승인하지 않습니다. 확정 응답 기한에 따른 긴급 경로는 독립적입니다. 운영 적용 여부는 [#120](https://github.com/benjohnbill/Hearts/issues/120)과 최신 명세에서 확인하세요. 이 안내만으로 운영 설정을 변경하지 마세요.

## ①·③ 공통 연결 계약

### 구현된 D13 동작

사용자가 연 제안의 `proposal_id`와 `proposal_revision`을 고정하세요. 다음은 합성 예시입니다. 제안 조회와 동일한 인증을 사용합니다.

```http
POST /v1/proposals/{proposal_id}/alert-feedback
Content-Type: application/json

{"proposal_revision":1,"text":"왜 이렇게 늦게 알려줘?"}
```

```json
{
  "account_id": "demo-personal",
  "agent_id": "career",
  "proposal_revision": 1,
  "action": "explain",
  "message": "알림 설정은 바뀌지 않았어요.",
  "explanation_requested": true,
  "meeting_policy": "interview_opt_in",
  "saved": false,
  "enabled": false,
  "preference_changed": false
}
```

③이 피드백을 한 번 보내고 `explanation_requested=true`이면 같은 제안 ID·판본으로 ①의 C16을 요청합니다. `action`과 독립적으로 처리하세요. 불만과 향후 요청이 한 문장에 같이 있을 수 있습니다. D13의 `message`는 설정 안내입니다. 이유를 얻으려고 피드백을 재전송하면 유효한 확인 질문이 취소되거나 교체될 수 있습니다.

### C16은 ①·③이 합의할 초안

fa9bbc3 시점에는 [C16 #119](https://github.com/benjohnbill/Hearts/issues/119)의 설명 API가 없습니다. 양쪽 작업 브랜치에 확정된 계약이 있으면 그것을 우선하세요. 없다면 아래 형식으로 테스트 대역과 어댑터를 맞추고 실제 호출 경로를 합의하세요. 이 예시는 D13 응답에 추가할 필드가 아닙니다.

```json
{
  "proposal_id": "<opened-id>",
  "proposal_revision": 1,
  "status": "explained",
  "reason_code": "meeting_wait",
  "learned_at": "2027-01-13T11:10:00+09:00",
  "meeting_end_at_decision": "2027-01-13T11:50:00+09:00",
  "deadline_before_review": false,
  "rechecked_at": "2027-01-13T11:50:00+09:00",
  "message": "11시 10분에 변경 메일을 확인했어요. 11시 50분까지 회의가 예정돼 있었고 그 전에 답할 필요가 없어, 11시 50분에 다시 확인했어요."
}
```

대상이 여러 개면 `clarify`, 근거가 없으면 `unavailable`로 처리하세요. 알 수 없는 기한을 `false`로 채우지 마세요. 권한이 사라진 정보는 응답에서 빼고, 현재 회의 일정으로 과거 이유를 추정하지 마세요.

## 공통 재현 조건

`Asia/Seoul` 합성 시계와 같은 계정·비서, 한 대의 지정 Android 기기를 사용하세요. 2027년 1월 13일 수요일 회의는 11:00~11:50입니다. 11:10 주최자가 면접을 12시에서 14시로 옮겼고 11:20 같은 공지가 다시 옵니다. 달력은 여전히 12시이며 확정 응답 기한은 없습니다. 다음 주 1월 20일에는 새 면접과 새 공지를 사용하세요. 실행 중 생성된 기회 ID, 제안 ID·판본, 전달 ID를 연결하고 합성 예시의 값을 고정하지 마세요.

## 결과 보고

기준 SHA, 변경한 파일, 연결한 실제 함수·API, 시나리오별 기대값과 관측값, 아직 필요한 타 담당자 작업을 짧게 정리하세요. 제안 생성·발송 시도·수신·기기 표시 횟수를 구분하고 측정하지 못한 값은 미검증으로 남기세요. 캘린더 쓰기는 모든 #118 시나리오에서 0건이어야 합니다. 원문, 세션, 확인 토큰, 개인 식별 정보는 공유 로그에 남기지 마세요.

[합성 예제](../../../tests/M01/alerts.py)의 `proposal_feedback`, `opt_in`, `next_wednesday`를 참고하세요. D13 확인은 `make case ID=M01`에 포함됩니다. 과거 fa9bbc3의 [M01 CI](https://github.com/benjohnbill/Hearts/actions/runs/50737325269/job/156564445080)는 입력 검사에서 `possible secret in input`으로 중단됐습니다. 같은 오류가 나오면 기존 차단과 이번 변경의 실패를 구분하고 검사기를 우회하지 마세요.
