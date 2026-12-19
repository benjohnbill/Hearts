# D 실행과 복구

2026-12-19 · [Excel 원본](d-execution-recovery.xlsx)의 `D 실행과 복구` 시트 A1:D11을 검색하기 위한 사본이다. 첫 열은 시트 행 번호이며 조사 가이드의 D 질문 번호가 아니다. 추천 기술은 채택 결정이 아니다.

| 행 | 기술 | 문제 분석 | 추천 기술 스택 | 해결 방법 |
|---|---|---|---|---|
| 2 | Computer Use | 사이트마다 DOM과 화면 구조가 다르고 조작 중에도 변경됨 | Playwright, MCP, Vision | 접근성 트리 기반 탐색, 대상 재검증, 사용자 인계 |
| 3 | Durable Execution | 서버 종료 시 진행 상황과 실행 결과 소실 | SQLite, PostgreSQL, Temporal | Checkpoint, 상태 전이, 재시작 시 미완료 작업 복구 |
| 4 | Idempotency | 외부 작업 성공 후 응답이 유실되면 중복 실행 가능 | UUID, Unique Constraint, Idempotency Key | 논리 작업별 고유 키 발급, 실행 이력 저장, 원본 재조회 |
| 5 | Concurrency | 사용자와 여러 Agent가 같은 자원을 동시에 수정 | Optimistic Lock, ETag, PostgreSQL | 버전 비교, 조건부 갱신, 작업 선점 |
| 6 | Human-in-the-loop | 승인 이후 실행 조건이 달라질 수 있음 | FastAPI, Pydantic, Approval State Machine | 승인 내용 고정, 일회성 소비, 만료 및 재승인 |
| 7 | Partial Failure | 여러 작업 중 일부만 성공할 수 있음 | Saga Pattern, Transactional Outbox | 단계별 결과 저장, 선택적 재시도, 보상 작업 |
| 8 | Orchestration | 여러 업무의 의존성, 우선순위, 대기 관리 | Task Queue, Python graphlib, Temporal | 의존성 그래프, 작업 스케줄링, 독립 실행 |
| 9 | Execution Isolation | 사용자 간 쿠키, 파일, 인증 정보 노출 가능성 | BrowserContext, Container, PostgreSQL RLS | 계정별 실행 환경 분리, 접근 제어, 종료 후 정리 |
| 10 | Scalability | 동시 요청 증가에 따른 지연과 운영비 상승 | Worker Pool, PostgreSQL Queue, k6, OpenTelemetry | 동시 실행 제한, 부하 분산, 처리량 측정 |
| 11 | Result Verification | 도구 실행 성공과 실제 업무 완료가 다를 수 있음 | Verification Layer, API 재조회, 결과 비교 | 기대 상태와 실제 원본 대조, 증빙 기반 완료 판정 |
