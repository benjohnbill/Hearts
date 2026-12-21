# ③ Android와 알림

## 새 AI 대화에 붙여넣기

> benjohnbill/Hearts의 [#118](https://github.com/benjohnbill/Hearts/issues/118)에서 나는 ③ Android와 알림 담당이다. GitHub의 [내 인수인계 문서](https://github.com/benjohnbill/Hearts/blob/handoff/scenario-118/docs/handoff/118/03-android.md), 같은 폴더의 README.md와 replay.json을 읽어라. 브랜치가 보이지 않으면 저장소에서 `git fetch origin refs/heads/handoff/scenario-118:refs/remotes/origin/handoff/scenario-118` 후 `git show origin/handoff/scenario-118:docs/handoff/118/03-android.md`로 확인해라. [D02 #37](https://github.com/benjohnbill/Hearts/issues/37) 한 건이 첫 작업이다. 원격 main과 기존 work/D02, 선행 이슈 증거, 미커밋 변경을 확인한 뒤 기준 SHA와 변경 경로, 정상·실패 실험 계획을 먼저 알려줘. 이어서 내 담당 범위에서 로컬 구현과 검증을 진행하고 관측값과 미검증 항목을 구분해 줘. 다른 담당자의 작업은 보존해라. 이 요청으로 실제 계정 연결, 외부 발송, 공개 게시, 병합이나 배포를 진행하지 마라.

[공통 시작 방법 및 제출 양식](README.md) · [수요일 합성 시나리오](replay.json) · [원본 이슈](https://github.com/benjohnbill/Hearts/issues/37)

새 브랜치가 필요하고 공통 기준 `f599d3d`가 확인되면 저장소 루트에서 다음을 실행한다. 이미 작업이 있으면 기존 브랜치를 확인하고 이어받는다.

```sh
git worktree add -b work/D02 ../Hearts-D02 f599d3d6f85310733e919a06389d72f65804645d
cd ../Hearts-D02
```

## 첫 실험 · 늦게 도착한 알림이 이미 거절한 제안을 노출하는가

같은 사용자의 PC와 Android를 별도 세션으로 구성한다. 정상 회차는 유효한 제안을 한 번 표시한다. 다음 회차에서는 전송과 표시 사이에 PC에서 제안을 거절한다. 지연된 메시지가 와도 Android 배너·소리·진동 및 열람 시 이전 내용이 모두 0건이어야 한다. 계정 전환도 별도 실행한다.

- **먼저 읽을 코드** — [K01 H03·H04·H07 예시](../../../contracts/core/accepted.json), [Delivery 예시](../../../contracts/handoffs/accepted.json), [Android Client](../../../apps/android/app/src/main/java/app/hearts/android/Client.kt), [K10 전달 시험](../../../tests/K10/delivery.py), [Outbox](../../../server/outbox/__init__.py), [N02 환경](../../../tests/N02/android.py).
- **D02 변경 범위** — `apps/android/delivery`, `server/fcm`, `server/migrations/D02`, `tests/D02`. 기준 커밋의 delivery 모듈에는 빌드 파일과 매니페스트가 있다. 공용 앱이나 계약 연동에 추가 경로가 필요하면 먼저 해당 소유자와 합의한다.

## 구현과 검증 순서

1. `PushTransport`에 합성 FCM 데이터 메시지를 넣는다. 잠금 화면은 중립적으로 유지한다. 기기를 깨우는 데이터에는 개인 내용을 담지 않고 불투명 참조를 쓴다.
2. 표시 직전과 열람 직전에 현재 세션, 권한, 제안 ID·판본, 철회·해결·보류 상태를 다시 확인한다. 이미 열린 알림도 무효화되면 회수한다. 열린 화면에서만 14시 공지와 12시 캘린더 원본을 구분한다.
3. PC에서 시작한 Task를 휴대폰에서도 이어간다. 동일한 Task와 단계에서 더 최신인 `state_revision`만 반영한다. 순번이 비거나 같은 판본이 충돌하면 최신 상태와 이력을 조회한다. 제안 판본과 단계 상태 판본을 섞지 않는다.
4. API와 독립 수신기에 결과를 돌려준다. 서버 발송 요청, 수신기 도착, 사용자에게 표시, 열람을 각각 센다. wake 누락은 미확인이다. 목록만 보인 경우 푸시를 통과 처리하지 않는다.

```sh
make case ID=K01
make case ID=K10
# N02 환경이 준비된 경우 별도 기준 확인
make case ID=N02
# D02의 정상·실패 테스트를 모두 구현한 뒤
make check
make case ID=D02
```

N02는 API 36의 격리된 `HeartsN02` 에뮬레이터를 사용한다. [실행 조건](../../../tests/N02/android.py)과 [과거 N02 검증 기록](https://github.com/benjohnbill/Hearts/issues/7#issuecomment-7883650413)을 참고한다. 환경이 없다면 수신기 관측과 기기 미검증을 분리한다. 실제 개인 휴대폰과 실서비스 인증 정보는 필요 없다.

## 다른 역할과 합칠 때

- ①과 [C16 #119](https://github.com/benjohnbill/Hearts/issues/119)의 대상 선택과 설명 형식, 근거가 없을 때의 표시를 합의한다. “왜 늦었어?”를 전송할 때 사용자가 연 제안 판본을 식별한다.
- [D04 #56](https://github.com/benjohnbill/Hearts/issues/56)은 C00과 ①의 C09 합류 후 `work/D04`에서 진행한다. 범위는 `server/delivery`, `apps/web/alerts`, `server/migrations/D04`, `tests/D04`다. K10 Outbox에 기록하고 지정 기기 1대, 일일 일반 알림 3건 한도, 실패 확정 시 대체 기기 1회, 만료·중복·마감 전 재검사 규칙을 확인한다. [현재 정책](../../../SPEC.md#discovery-and-timing)을 따른다. `make case ID=D04`로 확인한다.
- ②의 선호가 회의 중 긴급 예외를 자동으로 허용하지 않는다. [D13 #120](https://github.com/benjohnbill/Hearts/issues/120)은 정책 확정까지 대기한다. 명시적 보류와 방해 금지 조건을 먼저 확인한다.
