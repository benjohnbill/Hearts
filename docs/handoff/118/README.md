# Hearts #118 · 면접 시간이 바뀌었는데, 왜 이제 알려줘?

팀원의 AI에 Hearts 저장소를 열고 **“#118 ① 담당이야. 내 작업을 이어서 진행해 줘.”**처럼 역할을 알려 주세요. 아래 역할 중 하나만 고르면 됩니다. 기존 작업을 이어가는 데 채팅 기록이나 별도 첨부 파일이 필요하지 않습니다.

| 역할 | 시작할 문서 | 이슈와 전달할 결과 |
|---|---|---|
| ① 판단과 설명 | [01-decision.md](01-decision.md) | [C08](https://github.com/benjohnbill/Hearts/issues/42) → [C09](https://github.com/benjohnbill/Hearts/issues/45), [C16](https://github.com/benjohnbill/Hearts/issues/119) · 복구 결과와 원래 판단의 설명 |
| ② Memory와 피드백 | [02-memory.md](02-memory.md) | [M01](https://github.com/benjohnbill/Hearts/issues/21) → [D13](https://github.com/benjohnbill/Hearts/issues/120) · 동의 범위, 해제, 회의 중 알림 판정 |
| ③ Android와 알림 | [03-android.md](03-android.md) | [D02](https://github.com/benjohnbill/Hearts/issues/37) → [D04](https://github.com/benjohnbill/Hearts/issues/56) · 표시 전 재검사와 기기 수신 결과 |

## AI가 작업을 시작할 때

1. [AGENTS.md](../../../AGENTS.md)를 따르세요. [#118](https://github.com/benjohnbill/Hearts/issues/118)과 담당 이슈의 최신 조건, 변경 요청과 담당 범위를 확인하세요. 같은 작업에서 이미 실행했다면 다음 명령은 생략하세요. 작업 역할에 따라 예시의 역할 번호를 1, 2, 3 중에서 선택하세요.

   ```sh
   python3 -I -B docs/handoff/118/context.py 1 --refresh
   ```

2. 출력에서 조회 기준 SHA, 현재 브랜치, 미커밋 변경, 관련 파일 차이와 ②의 직전 이력을 확인하세요. `git show <SHA> -- <경로>`로 필요한 변경만 읽으세요. 예를 들어 최신 `main`의 [D13 명세](../../../server/memory/D13.md)는 `git show origin/main:server/memory/D13.md`로 확인합니다. 다른 사람이 작성한 변경과 로컬 파일을 보존하세요. 이 도구는 브랜치를 전환하거나 병합하지 않습니다.
3. [공통 연동 기준](integration.md), 담당 문서, [시나리오](replay.json)를 읽고 현재 코드에 연결하세요. 과거 예시와 실행 결과를 이번 결과로 인용하지 마세요. 구현이 요청됐다면 이미 동작하는 코드를 재사용하고 변경 부위의 핵심 시나리오만 확인하세요. 상태 질문에는 조회 결과로 답하세요.
4. 마지막에 변경한 코드와 관측 결과, 남은 의존성을 알려 주세요. 타 담당자의 작업이 준비되지 않았다면 대역으로 확인한 부분을 구분하세요. 이 안내 자체는 푸시·외부 게시·이슈 종료·배포·실계정 사용을 승인하지 않습니다.

## 자동 조회 범위

[context.py](context.py)는 Python 3.9 이상과 Git으로 동작합니다. `--refresh`는 공식 Hearts 원격의 `main`을 fetch하고, 사용 가능한 경우 GitHub CLI로 같은 SHA의 Actions 상태를 읽습니다. 옵션을 생략하면 로컬 Git 참조만 읽습니다. 이력은 관련 경로별 최근 10개 커밋으로 제한합니다. 본인 작업 브랜치의 미커밋 변경, 다른 팀원의 미푸시 작업과 채팅 내용은 GitHub에 전송하지 않습니다.

- **터미널이 없는 AI**는 GitHub에서 [main 이력](https://github.com/benjohnbill/Hearts/commits/main/), [② 코드 이력](https://github.com/benjohnbill/Hearts/commits/main/server/memory/), [CI](https://github.com/benjohnbill/Hearts/actions/workflows/cases.yml?query=branch%3Amain), 담당 이슈와 소스 파일을 읽으세요.
- **오래된 브랜치**에는 이 안내가 없을 수 있습니다. 최신 [저장소 안내](https://github.com/benjohnbill/Hearts/blob/main/AGENTS.md) 또는 이 페이지를 한 번 열어 주세요. Git을 쓸 수 있으면 `git fetch origin main` 후 `git show origin/main:docs/handoff/118/README.md`로 읽을 수 있습니다.
- **오프라인 또는 권한 부족**이면 확인한 SHA와 조회하지 못한 항목을 표시하세요. 미확인은 성공이나 실패로 단정하지 마세요.

## 이후 변경을 남기는 방법

작업 이슈를 커밋 설명에 연결하세요. 예를 들어 `refs #120`을 붙이면 다음 담당자가 근거를 바로 찾을 수 있습니다. API나 정책을 바꿀 때는 해당 코드의 명세를 같이 갱신하고, 담당 범위나 공통 재현 조건이 바뀔 때만 이 폴더를 수정하세요. 최근 변경 목록과 CI 상태는 다음 작업을 시작할 때 Git과 GitHub에서 조회합니다.
