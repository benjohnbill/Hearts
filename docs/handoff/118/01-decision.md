# ① 판단과 설명

## 새 AI 대화에 붙여넣기

> benjohnbill/Hearts의 [#118](https://github.com/benjohnbill/Hearts/issues/118)에서 나는 ① 판단과 설명 담당이다. GitHub의 [내 인수인계 문서](https://github.com/benjohnbill/Hearts/blob/handoff/scenario-118/docs/handoff/118/01-decision.md), 같은 폴더의 README.md와 replay.json을 읽어라. 브랜치가 보이지 않으면 저장소에서 `git fetch origin refs/heads/handoff/scenario-118:refs/remotes/origin/handoff/scenario-118` 후 `git show origin/handoff/scenario-118:docs/handoff/118/01-decision.md`로 확인해라. [C08 #42](https://github.com/benjohnbill/Hearts/issues/42) 한 건이 첫 작업이다. 원격 main과 기존 work/C08, 선행 이슈 증거, 미커밋 변경을 확인한 뒤 기준 SHA와 변경 경로, 정상·실패 실험 계획을 먼저 알려줘. 이어서 내 담당 범위에서 로컬 구현과 검증을 진행하고 관측값과 미검증 항목을 구분해 줘. 다른 담당자의 작업은 보존해라. 이 요청으로 실제 계정 연결, 외부 발송, 공개 게시, 병합이나 배포를 진행하지 마라.

[공통 시작 방법 및 제출 양식](README.md) · [수요일 합성 시나리오](replay.json) · [원본 이슈](https://github.com/benjohnbill/Hearts/issues/42)

새 브랜치가 필요하고 공통 기준 `f599d3d`가 확인되면 저장소 루트에서 다음을 실행한다. 이미 작업이 있으면 기존 브랜치를 확인하고 이어받는다.

```sh
git worktree add -b work/C08 ../Hearts-C08 f599d3d6f85310733e919a06389d72f65804645d
cd ../Hearts-C08
```

## 첫 실험 · 보냈는지 모를 때 한 번 더 보내는가

[C07의 응답 유실 사례](../../../tests/C07/scenarios.py)에서 `lost`를 찾는다. 요청이 도착해 변경은 일어났지만 응답이 끊어진 뒤 워커를 재시작한다. 재시작 후 허용된 조회로만 조사하고 복구 전후 외부 수신기의 도착·변경 횟수를 비교한다. 첫 변경 1건, 복구로 추가된 발송과 변경 각 0건이 목표다. 통합 본편의 읽기 전용 회차와 분리된 C08 전용 모의 실험이다.

- **먼저 읽을 코드** — [C07의 _claim, _record, _send](../../../server/dispatch/module.py), [작업자와 잠금](../../../server/dispatch/assignment.py), [K10의 시도 테스트](../../../tests/K10/attempts.py), [독립 수신기](../../../tests/receiver/external_sink), [복구 규칙](../../../SPEC.md#one-instruction-one-intended-effect).
- **C08 변경 범위** — `server/verification`, `server/migrations/C08`, `tests/C08`. K10의 기록과 `operation_key`, `attempt_id`를 재사용한다. 모듈 등록 방식은 [bootstrap](../../../server/bootstrap/__init__.py)을 확인한다.

| 관측 결과 | 복구가 할 일 |
| --- | --- |
| 미시도 확정 | 이전 워커가 보낼 수 없으며 기존 승인 시간과 모든 조건이 유효한 경우만 최초 시도를 허용한다. |
| 반영 확인 | 결과를 기록한다. 추가 발송은 0건이다. |
| 최종 미반영 확정 | 늦은 반영 가능성이 사라져야 한다. 목표가 미달이면 새 승인을 요구한다. |
| 불명 | 다른 Task에서도 같은 작업의 잠금을 유지한다. 타임아웃으로 재시도하지 않는다. |

예약 직후 중단, 반영 전후 응답 유실, 읽기 한도 소진도 시험한다. 13:09 발송을 13:11에 읽기 권한으로 검증하는 사례에서 쓰기 승인은 만료된 상태다. 목표 달성, 해당 요청의 결과, Actor, 실제 반영 횟수를 각각 판정한다. 달력 값이 같아도 누가 바꿨는지 모를 수 있다.

```sh
make case ID=C07
# C08의 정상·실패 테스트를 모두 구현한 뒤
make check
make case ID=C08
```

## 후속 인계

1. [C09 #45](https://github.com/benjohnbill/Hearts/issues/45)는 C08 통합 후 `work/C09`에서 진행한다. `server/restart`, `server/migrations/C09`, `tests/C09`가 범위다. [중지 경로](../../../server/control/module.py)를 확인하고 워커 중단 중 발송 전·후 중지에서 기존 발송 0·1건, 복구 추가 발송 모두 0건을 확인한다. 체크포인트, 권한 철회, 작업자 변경, 잘못 닫힌 작업의 이력 복원, 명시적 중지 유지도 검증한다. `make case ID=C09` 결과와 미확정 상태를 ③의 D04로 넘긴다.
2. [C16 #119](https://github.com/benjohnbill/Hearts/issues/119)의 응답 설계는 병렬로 준비한다. [C03의 _save](../../../server/calendar/decision/module.py)는 동일 기회 행의 사유와 깨울 시각을 갱신한다. 최신 행만 보면 보류 당시 사실을 잃을 수 있다. [K07의 query, at_use](../../../server/evidence/module.py)와 [C04](../../../server/responses/current.py)를 따라 어느 근거가 남는지 먼저 비교한다.
3. **③과 합의할 응답 초안** — 질문이 가리키는 계정·제안·판본, 인지 시각 11:10, 당시 회의 종료 예정 11:50, 그 전 확정 기한 유무, 실제 재확인 시각, 확인 불가 항목을 구분한다. 형식은 미확정이다. 지금 볼 수 있는 원래 결정 근거만 표시한다. 애매한 두 공지는 되묻고, 근거가 사라지면 추측하지 않는다. 회의가 나중에 수정돼도 과거 이유가 바뀌지 않아야 한다. 반복 질문으로 Task, 승인, 알림, 쓰기, 선호 변경은 모두 0건이다.
