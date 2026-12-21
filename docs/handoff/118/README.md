# Hearts #118 · 면접 시간이 바뀌었는데, 왜 이제 알려줘?

회의 중에 도착한 변경 메일을 언제 알려야 할까? 세 사람이 [같은 수요일](https://github.com/benjohnbill/Hearts/issues/118)을 재현한다. 한 사람은 판단 이유를, 한 사람은 다음 주에 남은 기억을, 한 사람은 실제 Android 노출 횟수를 증명한다.

**새 대화에서는 아래에서 자기 역할의 링크 하나를 AI에 전달한다.** 각 문서 첫머리에 복사용 요청문이 있다. 이 브랜치는 인수인계 자료만 담는다. 제품 구현은 각자 검증한 코드 기준에서 시작한다.

| 담당 | 처음 맡을 이슈와 브랜치 | 첫 실험 | 다음 사람에게 넘길 결과 |
| --- | --- | --- | --- |
| [① 판단과 설명](01-decision.md) | [C08 #42](https://github.com/benjohnbill/Hearts/issues/42) · `work/C08` | 발송 직후 응답을 잃고 복구해도 추가 발송 0건 | C09 복구 증거 → ③, C16 응답 형식 → ②·③과 합의 |
| [② Memory와 피드백](02-memory.md) | [M01 #21](https://github.com/benjohnbill/Hearts/issues/21) · `work/M01` | 불만과 확인된 선호를 다음 세션에서 대조 | 적용 범위·만료·철회 결과 → ③, 과거 근거 조회 조건 → ① |
| [③ Android와 알림](03-android.md) | [D02 #37](https://github.com/benjohnbill/Hearts/issues/37) · `work/D02` | 지연 중 거절하거나 계정을 바꾸면 이전 알림 노출 0건 | 기기 표시·열람·독립 수신 기록 → ①·② |

## 1. 처음 10분

1. [원본 이슈와 자식 7개](https://github.com/benjohnbill/Hearts/issues/118), [AGENTS.md](../../../AGENTS.md), [용어](../../../GLOSSARY.md), [SPEC의 인계 규약](../../../SPEC.md#ten-handoffs), [ADR 0009](../../adr/0009-review-and-mac-work.md)를 읽는다. 이 문서는 이슈의 인수 조건을 축약한다. 각 이슈의 전체 기준도 검사한다.
2. 세 사람은 같은 제품 기준 커밋을 고정한다. 작성 당시 [main의 f599d3d](https://github.com/benjohnbill/Hearts/commit/f599d3d6f85310733e919a06389d72f65804645d)에 C07까지 들어 있다. `integrate/k-01`은 당시 `a251438`으로 더 오래됐다. 재개할 때 원격과 진행 중인 작업을 다시 확인한다.
3. 새 복제본에서 아래를 실행한다. 기존 저장소라면 복제 두 줄은 건너뛰고 작업 트리의 변경부터 보존한다. 브랜치가 이미 있거나 담당자가 있으면 먼저 기존 작업과 조율한다. 아래는 ② 예시다. ①은 `C08`과 `42`, ③은 `D02`와 `37`로 바꾼다.

```sh
git clone https://github.com/benjohnbill/Hearts.git
cd Hearts
git fetch origin
git status --short --branch
git remote get-url origin
git rev-parse origin/main
git merge-base --is-ancestor f599d3d6f85310733e919a06389d72f65804645d origin/main
git show origin/handoff/scenario-118:docs/handoff/118/02-memory.md
git show origin/handoff/scenario-118:docs/handoff/118/replay.json
gh issue view 21 -R benjohnbill/Hearts --json title,body,state,assignees,comments
gh api repos/benjohnbill/Hearts/issues/21/dependencies/blocked_by --jq '.[] | [.number,.state]'
git branch --list --all '*work/M01'
```

기준 커밋이 조상이 아니거나 새 변경이 있으면 차이를 확인하고 팀과 기준을 맞춘다. 위 예시에서 역할 문서의 파일명도 바꾼다. `origin/handoff/scenario-118`이 없는 단일 브랜치 복제본에서는 `git fetch origin refs/heads/handoff/scenario-118:refs/remotes/origin/handoff/scenario-118`로 자료를 가져온다.

4. 팀이 위 기준을 그대로 쓰고 새 작업인 경우에만 역할별 안내의 `git worktree add` 한 줄을 실행한다. 기존 브랜치는 새로 덮어쓰지 않는다. 인수인계 문서를 제품 브랜치에 복사할 필요가 없다. GitHub 담당 지정과 게시 여부는 각 담당자가 결정한다.

## 2. 어떤 구현을 이어받는가

| 기존 기능 | 읽을 곳 | 확인할 한계 |
| --- | --- | --- |
| C01 원본 조회, C02 최신 자료 대조 | [Google](../../../server/google), [Calendar evidence](../../../server/calendar/evidence), [C02 테스트](../../../tests/C02) | 허용된 메일과 일정 양쪽의 최신 읽기가 필요하다. |
| K07 시점별 근거 | [Evidence](../../../server/evidence), [K07 테스트](../../../tests/K07) | 과거 근거를 조회할 때도 현재 접근권을 검사한다. |
| C03 보류·재확인, C04 제안·응답 | [판단](../../../server/calendar/decision/module.py), [응답](../../../server/responses), [C03](../../../tests/C03), [C04](../../../tests/C04) | 보류 사유가 갱신될 수 있다. 노출 기록과 판단 기록은 따로 검증한다. |
| C05 위임, C06 승인, C07 발송 | [위임](../../../server/delegation), [승인](../../../server/approval), [발송](../../../server/dispatch), [C07 검증 기록](https://github.com/benjohnbill/Hearts/issues/35#issuecomment-7889034041) | 별도 복구 시험에서 사용한다. #118 본편에서 일정 쓰기는 0건이다. |
| N02 Android, K01 계약, K10 전달 | [Android](../../../apps/android), [예시](../../../contracts/core/accepted.json), [독립 수신기](../../../tests/K10/delivery.py) | 기기 노출은 별도 측정이 필요하다. |

[f599d3d의 CI 22개 작업](https://github.com/benjohnbill/Hearts/actions/runs/50641114470)이 통과했다. N02는 이 CI에서 제외되며 [별도 합성 시험](https://github.com/benjohnbill/Hearts/issues/7#issuecomment-7883650413)이 있다. #118 합동 실행 결과는 아직 없다. #35·#18·#31 등은 GitHub에서 열려 있어도 구현이 기준 커밋에 포함돼 있다. 이슈 상태, 병합 여부, 실제 시험 증거를 구분한다.

[구현 계획](../../implementation/dependencies.json)의 순서는 `C07 → C08 → C09`, `K07 → M01`, `N02 + C06 → D02`, `C00 + C09 → D04`다. ①과 ③은 [C16 #119](https://github.com/benjohnbill/Hearts/issues/119)의 응답 형태를 먼저 맞춘다. ②와 ③의 [D13 #120](https://github.com/benjohnbill/Hearts/issues/120)은 M01과 D04 결과 및 팀의 회의 중 알림 정책 결정을 기다린다. C16과 D13은 작성 시 계획 파일에 없는 제안이다. 경로와 실행 방법을 합의하기 전에는 `make case` 대상으로 가정하지 않는다.

## 3. 같은 시계로 재현하기

[replay.json](replay.json)은 #118을 위해 제안한 합성 입력과 기대값이다. 세 사람이 한 벌만 쓴다. 기존 API 요청이나 실행 결과로 사용하지 않는다. 합성 ID는 기존 예시를 따르고, 날짜는 수요일인 2027-01-13과 01-20으로 정했다. 실제 계정·Google 연결·실시간 푸시·배포는 필요 없다.

- 기존 [실행기](../../../tests/runner/run.py)는 `HEARTS_NOW`를 월요일 2027-01-11 10:10 KST로 고정한다. [기존 사례](../../../tests/C03/fixture.py)의 시간 이동 방식을 참고해 시나리오 전용 입력에서 시계와 원본, 권한 유효기간, 읽기 시각을 함께 맞춘다. 기존 계약 예시와 전역 시계를 바꾸지 않는다.
- 공통 실행에서 기회 ID, Proposal ID와 판본, 전달 ID는 실제 생산자가 만든 값을 전달한다. 각자 같은 값을 하드코딩하면 연결 검증이 되지 않는다. 11:20 중복 수신은 첫 공지와 동일한 원본·판본을 유지한다.
- 11:10 발견 → 11:20 중복 → 11:50 두 원본 재조회. 불일치가 남으면 최신 제안 1건, 회의 중 방해 0건, 지정 Android 표시 1건, 중복 0건, Hearts 일정 쓰기 0건을 확인한다. 잠금 화면은 중립적으로 표시한다. 열면 공지 14시와 캘린더 12시를 구분한다.
- 독립 회차에서 11:40 사용자 직접 수정, 재조회 실패, 11:30 확정 답변 기한을 각각 주입한다. 사용자의 쓰기와 Hearts의 쓰기는 따로 센다. 무응답·거절·명시적 선택은 서로 독립된 세션 쌍으로 비교한다.
- 한 빌드에서 Android 표시, 서버 판단, 독립 수신 이력을 대조한다. 확인되지 않은 노출은 미검증으로 남긴다. 기존 AWS 실습 웹, iOS, 실제 Google 증명 #92, 서명된 Android 증명 #105는 이 시험의 범위 밖이다.

## 4. 검증과 다음 인계

[고정 도구 버전](../../../tests/runner/tools.lock.json)과 [CI 설정](../../../.github/actions/toolchain/action.yml)을 확인한다. `make check`는 변경 경로도 검사한다. `make case ID=…`에는 해당 계획 항목의 `positive.py`와 `negative.py`가 모두 필요하다. 최초 세 작업의 테스트는 기준 커밋에 아직 없다. 기존 회귀 시험은 깨끗한 기준에서도 돌리고, 구현 후 같은 조건에서 비교한다. 도구 버전이나 기기 미비는 실행 실패 원인과 함께 남긴다.

실험 전에 가설과 기대 횟수를, 실험 후에는 아래 항목을 정리한다. 공개 게시 권한이 있을 때만 해당 이슈에 남긴다. [공개 범위](../../adr/0007-hearts-public-repository.md)에 따라 실제 원문, 계정 식별자, 자격 증명과 원본 로그는 제외한다.

```text
이슈 / 기준 SHA / 검증 SHA / 브랜치
가설 / 합성 입력 또는 회차 / 실행 명령과 환경
기대 → 관측 (제안, 회의 중 방해, 기기 표시, 중복, 외부 쓰기, 선호 변경)
실패 사례 하나와 재현 방법 / 확인하지 못한 경로와 이유
판정 / 정제한 증거 링크 / 다음 담당자에게 필요한 값과 미결정 사항
```

[ADR 0009](../../adr/0009-review-and-mac-work.md)에 따라 구현과 독립적인 검토를 거친다. 통합 담당자가 같은 빌드의 화면과 증거를 확인하고 각 이슈를 개별 판단한다. #118 한 번으로 자식 이슈 전체를 통과 처리하지 않는다.
