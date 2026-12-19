# A 연결과 관찰 · 기술 정리

2026-12-19 · 근거는 Google 공식 문서(✅)와 해석(💡)을 나눠 표시함. 추천 스택은 팀 합의 전 제안.

## 한 줄 요약
A는 에이전트의 눈이다. 목표는 "사용자가 허락한 곳에서, 바뀐 것을 빠짐없이, 한 번만, 제때 알아채기"다.

---

## 1. 연결 (어디까지 읽어도 되나) · A01, A02, A07, A21

**문제 분석**
- ✅ 사용자는 요청 권한 중 일부만 허용할 수 있다. 받은 범위만큼만 기능을 켜야 한다.
- ✅ Testing 상태의 외부 앱은 갱신 토큰이 7일 뒤 만료된다. 철회, 6개월 미사용, 비밀번호 변경(Gmail 범위)으로도 끊긴다.
- ✅ gmail.readonly, gmail.metadata는 제한(restricted) 범위다. 서버에 저장하거나 전송하면 보안 평가가 필요하다.
- ✅ 2027-02-01부터 외부 AI 에이전트는 Workspace MCP 서버나 gwscli로 접근해야 한다.

**추천 기술 스택**
- Google OAuth 2.0 (google-auth-oauthlib)
- 범위: calendar.events.readonly부터 시작, 메일은 gmail.metadata
- 토큰 보관: 로컬 개발은 환경변수/OS 보안 저장소, 파일에 직접 적지 않음

**해결 방법**
- 필요한 순간에 권한을 추가로 요청한다(점진적 승인).
- 받은 범위를 저장하고, 범위가 없거나 토큰이 끊기면 새 조회를 막는다.
- 철회 시: 알림 채널 stop, 대기 작업 취소, 기존 파생 데이터 처리는 B와 합의.
- 테스트 계정만 쓰고 매주 재연결을 일정에 넣는다.

---

## 2. 변화 감지 (어떻게 알아채나) · A04

**문제 분석**
- ✅ Calendar 알림은 본문 없이 "바뀜" 신호만 온다. 내용은 다시 조회해야 한다.
- ✅ 알림은 보장되지 않고 일부 유실된다. 채널은 자동 갱신되지 않는다. 수신 주소는 유효 인증서의 HTTPS여야 한다.
- ✅ Gmail 알림은 Pub/Sub로 오고 historyId만 담긴다. watch는 최소 7일마다 다시 호출해야 하고, 사용자당 초당 1건을 넘으면 버려진다.
- ✅ 사용자 기기에서 돌리는 앱은 주기 조회를 권장한다.
- ❓ MCP에서 watch 알림을 쓸 수 있는지는 문서에 없다.
- 💡 주기 조회는 지연과 헛호출이, 알림만 쓰면 유실이 문제다.

**추천 기술 스택**
- 1단계: 주기 조회 + 가상 시계 시뮬레이터 (Python 표준 라이브러리)
- 2단계: Calendar push(watch) + HTTPS 수신 서버, Gmail은 Cloud Pub/Sub

**해결 방법**
- 혼합 방식: 알림이 오면 즉시 재조회, 알림이 없어도 정해진 주기로 재조회.
- A04 실험으로 주기 / 알림 후 조회 / 혼합의 누락 수, 발견 지연 p95, 호출 수를 같은 조건에서 비교해 결정한다.

---

## 3. 증분 동기화 (놓친 것 되찾기) · A05, A11

**문제 분석**
- ✅ Calendar는 syncToken으로 바뀐 것만 받는다. 여러 페이지면 마지막 페이지의 토큰만 저장해야 한다.
- ✅ 토큰이 무효가 되면 410이 오고, 저장 데이터를 지우고 전체 동기화해야 한다.
- ✅ Gmail은 history.list로 증분 조회한다. 기록 보관 기간을 벗어나면 404가 오고 전체 동기화해야 한다.
- 💡 절전·오프라인 복귀도 같은 문제다.

**추천 기술 스택**
- google-api-python-client (Calendar events.list의 syncToken, Gmail history.list)
- 상태 저장: SQLite (토큰, 마지막 성공 시각)

**해결 방법**
- 마지막 페이지까지 다 받은 뒤에만 토큰을 저장한다(중간에 죽으면 처음부터 다시).
- 410/404는 "전체 재동기화" 경로로 보낸다.
- 실험: 페이지 수신 중 종료 후 재시작, 토큰 만료 후 재동기화 비용 측정.

---

## 4. 중복과 역순 · A06

**문제 분석**
- ✅ Calendar 알림 번호는 커지지만 연속적이지 않다. 번호가 비었다고 누락으로 볼 수 없다.
- ✅ 삭제된 일정은 status=cancelled로 온다.
- 💡 매번 최신을 다시 읽으므로, "옛 버전이 최신을 덮는" 문제는 주로 우리 저장 방식에서 생긴다.

**추천 기술 스택**
- SQLite 업서트 + 버전 비교 (updated 시각 / etag)
- 시험: pytest, 사건 순서를 바꿔 실패를 찾는 Hypothesis

**해결 방법**
- 저장할 때 들어온 버전이 저장된 버전보다 새것일 때만 덮어쓴다.
- 삭제는 표시(묘비)로 남겨 과거 데이터가 부활하지 않게 한다.
- 실험: 버전 2 → 1 → 2 → 삭제 순으로 재생해 최종 상태 확인.

---

## 5. 같은 일 묶기 · A03

**문제 분석**
- ✅ 일정 id는 고유, 반복 일정은 회차마다 id가 다르고 iCalUID를 공유한다.
- ❓ 메일과 일정을 잇는 공식 필드는 없다.

**추천 기술 스택**
- 우리 스키마: user_id, account_id, source_id, event_id, version, occurred_at, received_at, scope (가이드 13절 기준)

**해결 방법**
- 원본 ID와 별도로 업무 ID를 만든다. 메일↔일정 연결은 B·C와 함께 규칙/모델로 정한다.

---

## 6. 연결 상태와 관찰 공백 · A14, A24, A12

**문제 분석**
- ✅ 알림이 유실될 수 있으니 "알림 없음"은 "변경 없음"이 아니다.
- ✅ Standard 등급은 GA MCP 서버 기준 프로젝트당 제품별 하루 5,000 요청, 초과 시 지연된다.
- 💡 5분 주기 조회면 사용자당 하루 288회 → 제품당 약 17명 (직접 계산).

**추천 기술 스택**
- 상태 테이블: 마지막 성공 조회 시각, 오류 종류, 재인증 필요 여부

**해결 방법**
- 마지막 성공 시각을 기록하고 사용자에게 보여 준다. 공백을 "변경 없음"으로 처리하지 않는다.
- 호출 수 예산을 정하고 A04 실험 결과로 주기를 정한다.

---

## 7. 공통 추적 (A의 팀 공통 책임) · A22, A15

**문제 분석**
- 💡 네 사람이 각자 다른 형식으로 시각·비용을 남기면 합산이 안 된다. 어느 단계에서 틀렸는지도 찾을 수 없다.

**추천 기술 스택**
- 처음: 한 사건당 한 줄 JSONL 파일
- 나중: OpenTelemetry Python (가이드 제안, 필요할 때)

**해결 방법**
- 필드 초안: trace_id, step, version, occurred_at, received_at, cost, outcome
- 원문, 토큰, 메일 본문은 기록하지 않는다.
- 팀에 먼저 공유해 합의한다.

---

## 지금 할 일
1. A04~06 합성 실험 (실제 계정 없이 가상 시계로)
2. 공통 추적 필드 팀 공유
3. 코치 질문: 1월 데모를 REST로 할지, 처음부터 MCP로 할지

## 팀이 정할 것
- 메인 언어 (위 스택은 Python 기준 제안)
- MCP 도구 목록에서 알림·증분 동기화 지원 여부 직접 확인

## 출처 (Google 공식 문서)
- Calendar 증분 동기화: https://developers.google.com/workspace/calendar/api/guides/sync
- Calendar 푸시 알림: https://developers.google.com/workspace/calendar/api/guides/push
- Calendar 이벤트 필드: https://developers.google.com/workspace/calendar/api/v3/reference/events
- Gmail 푸시 알림: https://developers.google.com/workspace/gmail/api/guides/push
- Gmail 동기화: https://developers.google.com/workspace/gmail/api/guides/sync
- Gmail 권한 범위: https://developers.google.com/workspace/gmail/api/auth/scopes
- OAuth 2.0: https://developers.google.com/identity/protocols/oauth2
- Workspace 에이전트 접근 규칙: https://developers.google.com/workspace/tools-safety
