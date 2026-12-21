# Hearts #118 · ② Memory와 피드백

[공통 안내](README.md)와 [연동 기준](integration.md)을 확인하세요. ②는 불만과 동의를 구분하고, 다음 세션에 남는 설정과 철회 결과를 ①·③이 사용할 수 있게 합니다.

## 어떤 작업을 이어받는가

| main에 반영된 이력 | 의미 | 확인할 코드 |
|---|---|---|
| [38c6f6c](https://github.com/benjohnbill/Hearts/commit/38c6f6ce6ad80427e661d5648908c7df385e744a) · M01 | 허용된 기억과 선호의 조회·삭제·복구 | [Memory](../../../server/memory/module.py) · [저장소](../../../server/memory/store.py) |
| [060b6bc](https://github.com/benjohnbill/Hearts/commit/060b6bc6ca1efefbc85a2e9b3cf9dfa8ccc15ba0) · D13 | 제안에 대한 불만과 향후 요청의 구분 | [분류](../../../server/memory/feedback.py) |
| [fa9bbc3](https://github.com/benjohnbill/Hearts/commit/fa9bbc3a43b4bfe8ef1b7f3a2753b66bac571b6e) · D13 | 범위 확인, 선호 저장·조회·해제와 표시 전 재검사 | [API](../../../server/memory/alerts.py) · [판정](../../../server/memory/interview.py) |

위 표는 도입 이력입니다. 최신 변경은 조회 도구와 [현재 D13 명세](../../../server/memory/D13.md)에서 확인하세요. 이 역할에는 M02 공유 기능이 포함되지 않습니다.

## 연결과 검증

1. **①에 전달** — `explanation_requested`는 C16이 당시 판단 근거를 조회하도록 요청하는 신호입니다. 설명을 위해 선호를 바꾸지 마세요. [C03](../../../server/calendar/decision/module.py)의 `interview_opted_in`과 `interview_exception`을 확인하고, 신뢰할 수 있는 면접 분류가 없는 공지는 기존 대기 규칙을 유지하세요.
2. **③에 전달** — [현재 API](../../../server/memory/D13.md)의 본인 확인과 해제, `meeting_proposal_block` 연결을 확인하세요. 선호를 즉시 표시 승인으로 해석하지 마세요. D04가 실제 발송·횟수·중복을 관리합니다.
3. **다음 수요일 비교** — [합성 예제](../../../tests/M01/alerts.py)를 참고하세요. 최초 설정, 응답, 재로그인 후 설정, 동일 조건의 면접과 일반 메일의 결과를 각각 기록하세요. 무응답·거절·이번만·계정 변경·권한 철회·해제와 별도로 명시적 동의를 비교하세요. 조건이 맞아도 실제 기기에서 관측하지 않은 표시 횟수는 미검증으로 둡니다.

[#120](https://github.com/benjohnbill/Hearts/issues/120)의 정책 기록과 통합 검증을 구분하세요. 서버는 기본적으로 동의 선택지를 제공하며 사용자별 동의는 꺼져 있습니다. 서버 정책과 동의 여부를 따로 확인하세요.
