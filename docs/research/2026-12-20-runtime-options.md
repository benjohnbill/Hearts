---
scope: A–D · 제품의 기술 조합, AWS와 User device의 분담, 실패·복구 시험과 대안 비교
authority: 제품 동작은 PRD.md와 통합 SPEC을 따른다. 구현 기준은 ADR 0005와 ADR 0006을 따른다. 비교 대안은 채택한 기술이 아니다.
status: 2026-12-20 · 공개 문서 조사와 시험 제안. 실기기·계정·모델·비용은 미검증이다.
---

# Runtime options · 어떤 조합으로 앱을 닫아도 일을 이어 갈까

**PC 웹과 두 네이티브 앱은 각각 같은 Task를 다시 열 수 있어야 한다.** 진행 상태는 AWS에서 Python과 PostgreSQL로 관리한다. 메일을 읽어도 된다는 답만으로는 잠든 사이 서버가 메일을 읽어도 되는지 알 수 없다. [PRD-04·09](../../PRD.md#기기-브라우저와-직접-인계--prd-03--prd-04)에 따라 허용된 원격 단계는 계속하고, 해당 User device가 필요한 단계만 기다린다.

아래 숫자는 [제품 결정 1–19번](2026-12-19-integration.md)의 번호다. `PRD-` 번호 및 [구현 결정 1–14번](../../SPEC.md#implementation-planning)과 다르다. [ADR 0005](../adr/0005-native-apps-and-implementation.md)는 네이티브 앱과 구현 분담 원칙을, [ADR 0006](../adr/0006-implementation-baseline.md)은 PC 웹을 포함한 나머지 구현 기준을 기록한다. 현재 [비용 조건](#budget)으로 AWS 상시 운영과 모델 호출이 가능하다는 증거는 없다.

## Stack

| Part | 구현 기준 | 별도로 확인할 일 |
|---|---|---|
| PC 웹 · 필수 | 모바일과 별개로 `apps/web`에 [TypeScript와 React](https://react.dev/learn/typescript)로 목록·대화·판본 비교를 구현한다. API 계약과 인수 시험은 두 앱과 공유한다. | PC 웹 자체를 검증한 뒤 PC 웹과 iOS, PC 웹과 Android를 각각 연결해 시험한다. PC 설치 프로그램 없이도 두 경로를 사용할 수 있어야 한다. |
| 모바일 · 필수 | iOS는 Swift와 [SwiftUI](https://developer.apple.com/swiftui/), Android는 Kotlin과 [Jetpack Compose](https://developer.android.com/compose)로 각각 구현한다. API 계약, 디자인 규칙과 인수 시험을 공유한다. | 두 앱은 별도로 빌드·서명·설치한다. Xcode와 Android Studio, 서명 자격과 실기기를 확인한다. 알림 표시 전 거절, 보안 입력, 음성·위치·파일 권한과 화면 읽기를 OS별로 시험한다. |
| API · 실행 | AWS [EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-lifecycle.html) 한 대에 Python [FastAPI](https://fastapi.tiangolo.com/) 제어 API와 PostgreSQL을 두고 다른 EC2에서 Python 실행 프로세스를 돌린다. 로컬에서는 Docker Compose와 [가상 시계](a-connection-observation.md)로 시험한다. | 실행 서버가 멈춘 동안 상태 조회·중지 접수·기존 증빙 확인·신고를 시험한다. 저장하지 못한 중지는 접수 미확인이다. 실행기가 최신 중지·철회·시도 내역을 확인하지 못하면 전송하지 않는다. 외부 사이트 탐색이나 생성 코드는 격리한다. |
| 상태 · 파일 | 실행 서버와 별개로 PostgreSQL에 동의·권한, Memory와 Provenance, 단계·중지·승인·시도, 다음 확인 시각과 예약액을 둔다. [S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html) 비공개 객체로 허용한 대용량 Artifact·음성 메모의 판본을 분리한다. | DB에는 파일 참조와 열람 범위를 둔다. 실시간 조회는 열람자 권한으로, 공개·그룹 공유는 허용한 판본만 서비스에서 제공한다. 삭제된 내용을 분리할 수 없는 판본은 옛 링크에서도 차단한다. 객체 삭제와 DB 처리는 동시에 끝났다고 가정하지 않는다. |
| 로그인 · 연결 | 제품 로그인은 [Google OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect)로 신원을 확인하고 기기별로 철회할 수 있는 제품 세션을 발급한다. 개인용·업무용 Connected account는 각각 별도 OAuth로 연결한다. | 로그인으로 메일 접근을 열지 않는다. AWS 처리를 허용한 연결만 갱신 자격을 서버에 암호화해 보관하고 해당 연결 담당만 사용한다. User device 전용 자격은 설치한 쪽에 둔다. 토큰은 대화·공통 추적·모델·브라우저에 넘기지 않는다. |
| Google · 모델 | [공식 `gwscli`](https://developers.google.com/workspace/guides/workspace-cli)로 허용된 작업만 호출하는 경로를 먼저 시험한다. 원본 판본·시각·권한은 규칙으로 대조한다. 모호한 문장 해석·생성이 필요하고 허용될 때만 AWS에서 프로젝트 전용 OpenAI API를 호출한다. | 도구가 요구하는 권한과 실제 요청을 [연동 검토](2026-12-20-service-paths.md)와 대조한다. 목적별 반출·보관·비용이 막히면 규칙, 기기 내 처리 또는 직접 확인으로 나눈다. 해석 결과는 Claim 후보이지 권한이나 완료 증거가 아니다. |
| 알림 | [iOS APNs](https://developer.apple.com/documentation/usernotifications/pushing-background-updates-to-your-app)와 [Android FCM](https://firebase.google.com/docs/cloud-messaging/customize-messages/set-message-type)으로 내용 없는 참조만 보낸다. 표시 직전에 기기에서 허용 여부와 최신 판본을 확인한 뒤 중립적인 문구만 보여 준다. | 표시 전 확인이 불가능하면 목록만 쓴다. 실제 알림 성공으로 세지 않는다. 전송 요청, 기기 수신, 실제 노출, 사용자가 열어 본 시점을 구분한다. |

### Tools

- **Google 계정 분리.** [공식 CLI의 인증 제약](https://developers.google.com/workspace/guides/workspace-cli#authentication)상 기본 로그인은 OS 사용자당 계정 하나다. 공용 로그인 전환으로 두 계정을 처리하지 않는다. AI 에이전트용으로 설정한 OAuth 클라이언트에서 받은 짧은 수명의 접근 토큰을 해당 Connected account의 격리된 호출에만 준다. 토큰이 없거나 만료되면 중지하고 다른 자격으로 대체하지 않는다. CLI가 동적으로 제공하는 권한·인자·결과 형식은 S12에서 대조한다. 추가 사용자 확인이 필요하면 직접 인계한다.

- **PC 설치 범위.** PC 웹의 일회 창 공유·파일 선택과 달리 탭을 닫은 뒤에도 허용한 창·파일을 관찰하거나 설치 앱을 조작하려면 별도 프로그램을 쓴다. Windows는 C#과 [UI Automation](https://learn.microsoft.com/en-us/dotnet/framework/ui-automation/ui-automation-overview), macOS는 Swift와 [ScreenCaptureKit](https://developer.apple.com/documentation/screencapturekit)·[접근성 API](https://developer.apple.com/documentation/applicationservices/axuielement)를 사용한다. 관찰 표시·즉시 중지와 선택 범위 유지가 입증된 앱에서만 켠다. 화면을 읽었다고 조작까지 지원하는 것은 아니다. PC 웹에서 시작하고 휴대폰에서 승인하는 시험에는 PC 설치를 요구하지 않는다.
- **원격 브라우저.** 공식 연결이 없을 때는 약관과 사용자가 허용한 웹 경로를 별도 일회용 EC2에서 Python Playwright로 시험한다. Task·비서·Connected account가 바뀌면 파일·쿠키·권한을 이어 쓰지 않는다. 서비스 DB·내부망 접근을 막고 목적지와 반출 항목을 검사한다. [Playwright의 개발용 이미지](https://playwright.dev/python/docs/docker)만으로 신뢰하지 않는 사이트를 격리했다고 보지 않는다. 정리 실패 시 재사용 금지다. 추가 인증은 [직접 인계](2026-12-20-service-paths.md#handback-and-spec)하고 관찰·입력을 끈다. 목적지나 전송 횟수를 통제할 수 없으면 자동 제출하지 않는다.
- **[제품별 고유 경험](../../PRD.md#제품별-고유-경험과-완료-기준).** 문서·표·슬라이드·매체·코드 생성기는 열리는 Artifact 판본을 돌려준다. 여행 화면·지도·아바타는 앱이 저장된 구성과 허용한 동작을 다시 그린다. 시범에서 추출한 Skill은 사용자가 입력·예외·승인 단계를 검토하고 저장한다. 화면 편집은 외부 변경이 아니고 Skill 저장은 Routine 등록이 아니다. 실시간 음성은 기본적으로 전사문만 남긴다. 음성 메모 원음은 별도 선택이고 통화 녹음은 기본으로 끈다.
- **외부 경로.** 전용 주소·메신저·회의·개발 세션·전화·예약·결제마다 입력, 인증 인계, 결과를 다시 읽을 방법을 붙인다. 서로 다른 사용자의 비서 간 요청은 상호 등록과 공개 범위를, 전화는 매 발신 전 조건과 비용을, 결제는 매번 직전 승인을 확인한다. [국내 경로별 대조](2026-12-20-service-paths.md#domestic-routes--1-4)처럼 제휴·지역·계정·기기 제한으로 인계하거나 미지원·미검증이면 구분해 남긴다. 대본은 통화, 인증은 결제, 접수 ID는 개발 완료가 아니다.

## Owner choices · [제품 선택 1–4](2026-12-19-integration.md)

| Choice | 같은 Task에서 달라지는 결과 · 제안 |
|---|---|
| 1 · 기준 환경 | PC 웹과 iOS·Android 설치 앱을 각각 연결한다. 각 회차의 지정 앱에서 PC 웹과 같은 최신 Proposal을 열어 승인하고, 수락한 Task의 결과를 양쪽에서 확인한다. 모바일 앱을 설치했다고 PC의 파일·앱 조작까지 입증되는 것은 아니다. |
| 2 · Access scope | 16시 정정이 본문에만 있으면 [Gmail `gmail.metadata`](https://developers.google.com/workspace/gmail/api/auth/scopes)로는 모른다. 본문 읽기를 허용해도 일정 쓰기는 별개다. 거절하면 가능한 비교와 원본으로 가는 길을 남긴다. |
| 3 · 원격 처리 | 본문을 User device에서만 읽는다면 절전 중 서버는 16시를 알아낼 수 없다. 서버 수신만 허용하면 서버에서 규칙으로 판독할 수 있지만 외부 모델에는 보낼 수 없다. 읽기 허가와 수신처별 전송 허가를 함께 확인한다. |
| 4 · 공동 업무 | 서버가 16시를 알아도 동료에게 보낼 권한은 별개다. 승인자·수신자·채널·공개 항목이 불명확하면 해당 변경·공개만 멈춘다. 두 번째 기기에도 비공개 제목을 그대로 보내지 않는다. |

## Placement · 문서 근거와 조건부 추천

첫 실계정 검증은 국내 Google 개인용·업무용 각 1개, PC 웹, iOS와 Android 설치 앱 각각, AWS를 함께 쓴다. 업무용이라는 이름만으로 관리형 Workspace 제한을 확인했다고 보지 않는다. 아래에서 웹이나 기기만 쓰는 안은 필요한 동작이 어디서 막히는지 비교하는 대조군이다.

| Option | 앱 종료·절전 때의 차이 | 판정 제안 |
|---|---|---|
| 웹 페이지에서만 처리 | [Chrome](https://developer.chrome.com/docs/web-platform/page-lifecycle-api)은 탭을 동결하면 타이머와 요청 콜백을 멈출 수 있다. [화면 공유](https://w3c.github.io/mediacapture-screen-share/)는 호출할 때마다 사용자가 대상을 고른다. | 선택한 창의 일회 관찰과 설치된 [User device](../../GLOSSARY.md) 기능은 다르다. 탭에만 맡겨서는 PRD-04를 충족하지 못한다. |
| User device 설치만 | 창을 닫아도 별도 프로세스가 살아 있을 수 있다. 그러나 [Chrome 확장 알람](https://developer.chrome.com/docs/extensions/reference/api/alarms)은 절전을 깨우지 못하고 놓친 반복분을 복귀 때 최대 한 번 울린다. | 원문 반출을 막는 경로로 비교한다. 전원이 꺼지면 별도로 맡긴 원격 단계까지 계속할 수는 없다. 복귀 알람 횟수로 누락 건수를 추정하지 않는다. |
| 웹 + 서버, 설치 없음 | 서버에 맡긴 조회·예약·Verification은 허용한 자료와 유효한 인증이 서버에 있어야 계속된다. 예: [Google OAuth의 오프라인 접근](https://developers.google.com/identity/protocols/oauth2/web-server)은 사용자가 없어도 토큰을 갱신하는 수단이다. | 원격 동작 입증 후보. 별도 원격 브라우저에 사용자의 로그인·파일이 있다고 가정하지 않는다. 추가 인증은 사용자에게 넘기고 인계 중 자동 입력을 멈춘다. |
| 서버 + User device 설치 | 서버는 허용된 원본을 재조회하고, 설치한 쪽은 선택한 파일·창·음성을 기기 안에서 처리한다. 기기가 필요 없는 단계는 따로 진행한다. | 두 범위를 모두 입증할 때 우선 비교한다. 대가는 설치·업데이트와 중지·철회 동기화다. 3번에서 전송을 금지한 입력은 서버 대신 기기를 기다린다. |

잠금과 절전은 다르다. [Windows Modern Standby](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/modern-standby)는 제한적으로 실행 기회를 준다. 제품에서는 잠금·절전 중 그 기기가 필요한 단계는 대기한다. 응답만 끊기면 ‘기기 연결 미확인’과 마지막 확인 시각을 보인다. 회의 종료나 전원 차단으로 단정하지 않는다.

**반출 경계 제안(3·6).** 파일·선택한 화면·음성은 허용한 범위에서 기기 안에서만 검사할 수 있다. 판독기가 없으면 직접 입력을 요청한다. 파일명·추출 문장·전사문·요약도 별도 허용 없이 서버, 외부 모델, 오류 기록으로 보내지 않는다. 창·계정·입력 대상이 바뀌면 관찰을 끊고 인증 입력은 수집하지 않는다. 진행 상태조차 공유할 수 없다면 다른 기기에서 같은 Task를 이어 볼 수 있는 범위도 좁아진다.

## Execution

[전달 계약](2026-12-19-interfaces.md)과 [인수 시험](2026-12-19-acceptance.md)을 한 구현에서 연결하는 제안이다. 화면이나 대기열이 아니라 DB의 현재 권한과 단계 기록을 기준으로 재개한다.

1. **발견 · 19번.** A가 허용된 비서·계정·목적·기간에 한해 변경 신호가 오면 다시 읽고 15분마다 변경분을 대조한다. 마지막 확인 지점과 공백을 남긴다. B가 [이번 조회 범위를 모두 반영](2026-12-20-context-freshness.md)하면 C가 약속·미회신·일정 충돌·가격 차이를 판단한다. 맡기기 전의 Intervention opportunity는 후보로 추적하고 Task를 만들지 않는다. 미회신은 마지막 요청 24시간 뒤 다시 확인하되 기한이 수신 후 24시간 이내라면 즉시 검토한다. [기한 없는 후보](2026-12-19-integration.md#proactivity--19번-발견과-재검토)는 마지막 관련 변화 뒤 7일간 새 근거가 없으면 그 건만 따로 조회하지 않는다. 새 근거나 다시 열기로 재판단한다. Proposal·Task·Routine의 만료가 아니다.
2. **예약 · 8·9번.** C는 자발적 발견을 비공개 준비까지만 진행한다. 보류한 건은 회의 종료 시각에, 종료를 모르거나 회의 밖이면 15분 뒤에 다시 판단한다. 발견 점검·재판단·사용자가 정한 보고 시각은 별개다. [알림 기준](2026-12-19-integration.md#notifications--8번-개입과-대기)에 따라 일반 개별 알림은 모든 비서 합산 사용자당 하루 3회까지다. 지정 기기 전달 실패가 확인될 때만 허용한 대체 기기에 한 번 보낸다. [Routine](2026-12-19-integration.md#routine--9번-종료와-누락)은 설정과 회차를 분리한다. 유효한 누락 보고는 한 번으로 묶고 밀린 변경은 재생하지 않는다.
3. **앱 종료 · S10.** 단계와 다음 실행 시각을 함께 저장한다. 실행 프로세스는 선행 단계가 끝난 건을 [짧은 행 잠금](https://www.postgresql.org/docs/current/sql-select.html)으로 배정하고 담당·기한·배정 판본을 남긴다. 만료된 담당은 더 진행할 수 없다. 앱을 닫아도 허용한 서버 조회와 결과 확인은 계속한다. 파일을 읽을 설치 앱이 끊기면 해당 단계와 의존 단계만 대기한다. 복귀 시 삭제·중지·권한부터 반영한다. 배정 기한이 끝났다고 외부 변경을 다시 보내지 않는다.
4. **동시 승인 · S03–S05.** C는 현재 Proposal 수락과 Task 연결을 한 번에 저장한다. D는 같은 지시의 변경 키를 기기·비서·Task가 달라도 재사용한다. 판본과 상태를 한 트랜잭션에서 대조해 한 실행기만 시도를 확보한다. 실제 전송 직전에 [권한·철회·제어권](2026-12-20-authority-changes.md), 중지·배정 판본·최신 근거·대상·Action approval·기한과 한도를 다시 검사한다. 전송 시도 한 번에 승인을 소비한다. 확보만 하고 중단했으면 미시도와 이전 실행기 차단을 입증한 뒤에만 유효한 승인으로 첫 전송을 허용한다. 불명확하면 승인을 잠그고 5번으로 간다. 전송은 승인 후 10분 미만에만 가능하다. 도구의 자동 재전송을 금지한다.
5. **응답 유실 · S04.** DB 기록과 외부 전송은 한 번에 확정할 수 없다. 전송 전후에 장애로 순서가 불명확하면 ‘확인 중’으로 복구한다. D 요청으로 A가 원본을 다시 읽는다. B와 D가 같은 Observed state를 받고 D가 Verification을 맡는다. 같은 Connected account·캘린더·대상·날짜·시간대에서 16시 시작과 17시 종료가 맞으면 그 상태만 요구한 Task는 Verified completion이다. [Actor·외부 반영 횟수·해당 요청의 결과](2026-12-20-completion-proof.md)는 독립 증거가 없으면 미상이다. 결과가 불명확하면 새 승인이 와도 재쓰기 0건이다. 미반영 종료가 입증되고 목표가 여전히 미충족일 때만 다시 묻는다. 새 승인을 받으면 같은 변경 키에서 새 시도를 한 번만 허용한다. 이전 승인·시도 기록은 덮어쓰지 않는다.
6. **삭제·복원 · S06·S07.** B는 [삭제 요청](2026-12-19-integration.md#retention--6번의-삭제-기준) 즉시 재사용을 막고 원문과 그 근거에만 의존한 Claim을 한 트랜잭션으로 제거한다. 독립 근거만 다시 계산하되 잊기를 요청한 Memory 자체는 되살리지 않는다. 검색·파생 사본·객체는 차단한 채 정리한다. 서버 정리 목표는 24시간, 오프라인 기기는 복귀 후 열람 전까지 미확인이다. 백업은 최대 7일이며 출처 제한이 더 엄격하면 그 기준을 따른다. 복원할 DB와 별도로 원문 없는 삭제·공유 해제·권한 철회·중지·시도 기록을 보존해 먼저 대조한다. 누락 시 열람·색인·실행을 열지 않는다. 읽기 철회 뒤 재조회도 금지한다.

**격리 단위.** [B §6](b-memory-context.md)의 소유자 격리에 비서·Connected account·공유 대상별 권한을 더한다. PostgreSQL 행 보안을 API와 실행 프로세스에 모두 적용한다. Primary agent도 비공개 건은 담당·상태만 본다. [14번](2026-12-19-integration.md#evidence--14번-증빙의-열람과-보관)에 따라 승인·결과의 최소 증빙은 Task 종료 후 30일까지, 원문 없는 삭제 처리 이력은 삭제 후 30일만 둔다. 복원·중복 방지용 최소 기록은 별도이며 재노출·재실행 경로가 사라지면 폐기한다.

## Team comparison · 구현 기준과 대안

| Choice | 먼저 비교할 안과 근거 | 선택을 바꿀 관찰 |
|---|---|---|
| 서버 · A·D | Python 대신 TypeScript·[Node.js](https://nodejs.org/en/learn/getting-started/introduction-to-nodejs)를 쓰면 웹과 변경을 함께 다루기 쉽다는 가설이다. 가상 시계도 다시 작성해야 한다. [Playwright](https://playwright.dev/docs/languages)의 핵심 조작은 양쪽에 있다. | 같은 S10·S12에서 재시작 후 첫 유효 응답 지연, 교체·복귀에 드는 팀 작업 시간을 잰다. 복구·권한 결과와 지연이 나빠지지 않고 공동 변경 시간이 줄면 Node.js를 우선한다. |
| 앱 · C·D | 두 네이티브 앱의 동작을 같은 S03·S09·S11과 E06으로 대조한다. 구현 담당자는 조사 담당과 별도로 정한다. | 이전 판본 승인·거절 후 알림 노출·인증 인계 누락이 발생하면 해당 경로를 통과시키지 않는다. 음성 정정과 화면 읽기도 양쪽에서 확인한다. |
| AWS · B·D | 제어 API와 PostgreSQL을 같은 EC2에 두고 실행 호스트만 분리한다. [RDS for PostgreSQL](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_PostgreSQL.html)은 DB를 별도 관리하는 대안이다. API·DB·실행을 함께 둔 단일 호스트는 장애 시험의 대조군이다. | 실행 호스트를 끈 동안 중지를 접수하고 복구 직후 새 전송 0건을 확인한다. 독립 중지와 공용 비용 상한을 함께 입증하지 못하면 운영을 보류한다. |
| 저장소 · B·D | 반출 금지 자료를 기기에 보관해야 하면 사용자별 [SQLite](https://www.sqlite.org/whentouse.html) 파일, 공유 서버는 [PostgreSQL 행 보안](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)을 시험한다. 전자는 파일당 동시에 한 쓰기만 가능하고, 후자는 소유자·우회 권한이 없는 앱 역할로 검사한다. | 동시 승인과 삭제가 겹칠 때 쓰기 대기·복원 시간을 잰다. 같은 사용자 안의 비서 간 노출이나 [삭제한 근거의 재등장](b-memory-context.md)이 있으면 속도와 무관하게 탈락이다. |
| 연결 · A·D | 외부 AI 에이전트는 [Google의 2027-02-01 적용 예고](https://developers.google.com/workspace/guides/quota-usage-tiers)에 맞춰 `gwscli`와 공식 Workspace MCP를 비교한다. 내부 사용 조건이 확인되면 직접 REST도 비교한다. | 최소 권한, 변경분 마지막 페이지, `If-Match`와 실제 요청 수를 대조한다. CLI가 참석자 추가 경합을 막지 못하고 MCP만 막으면 바꾼다. 둘 다 막지 못하면 자동 변경 대신 직접 인계다. 도구 한 번이 여러 요청일 수 있다. |
| 모델 · B·C | 규칙만 대 모호한 건만 모델을 비교한다. 외부 전송이 불가하면 기기 내 추론과 사용자 확인을 비교한다. | 같은 정정·동명이인에서 누락·오연결·추가 질문·지연과 기기의 메모리·전력을 잰다. 규칙보다 오판을 줄이지 못하거나 처리·보관·비용 조건 밖이면 해당 판독에 쓰지 않는다. |

**사용 목적 확인.** [Google의 적용 일정](https://developers.google.com/workspace/guides/quota-usage-tiers)과 [Workspace AI Tools Addendum §2](https://workspace.google.com/terms/ai-tools/)에 따르면 적용 대상 자료는 사용자가 허용한 유효한 업무 목적 안에서만 처리해야 한다. 연결만으로 모든 메일을 분석한다고 가정하지 않는다. 본문 자동 읽기 선택 시 어떤 변화를 찾을지와 중지 경로를 알리고, 허용 범위가 불명확한 탐색은 보류한다. 조사와 평가에는 합성 자료를 쓴다.

**모델 자격 반례.** [Google Workspace 정책](https://developers.google.com/workspace/workspace-api-user-data-developer-policy)은 파생 자료에도 이전·학습 제한을 둔다. [OpenAI API](https://platform.openai.com/docs/guides/your-data)는 기본 학습 제외와 별개로 악용 감시 기록에 입력이 통상 최대 30일 남을 수 있고 예외도 있다. 보관 금지가 조건이면 실제 계약·기능별 보관과 삭제 범위 확인 전에는 해당 외부 호출을 제외한다.

## Budget

[3·6·10번](2026-12-19-integration.md#budget--10번-개발-비용)은 기술 선택의 선결 조건이다. 첫 4인·30일 상한이지 견적·지급액이 아니다. **승인된 신규 현금 지출은 0달러다.** 두 예산을 전용하지 않는다.

| Budget | 실행 전 통과 조건 · 미확인이면 차단 |
|---|---|
| 프로젝트 OpenAI API | 지급·격리·유효 기간을 확인한 혜택 잔액과 60달러 중 작은 금액을 120인일로 나눠 센트 미만을 버린다. 1인 하루 최대 0.50달러, 이월·대여 없음. 개인 로그인·OAuth 공유 금지. [조직 잔액과 구매 잔액 전환 위험](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions) 때문에 프로젝트 자격만으로 충분하지 않다. 다른 프로젝트와 동시 사용까지 포함해 유료 차감을 막을 수 있는지 미확인이라 실제 호출은 보류한다. |
| AWS·기타 | 20달러 중 서버 대기·보관·상태 확인 등 공용 8달러, 개인별 변동비 합계 12달러로 1인 하루 0.10달러다. EC2를 꺼도 [EBS 등 비용](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-instance-lifecycle.html)이 남을 수 있다. [AWS Budgets 통지](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html)는 차단 장치가 아니다. 잔여 저장·백업·전송·브라우저·알림·서명 비용까지 포함해 상한과 자동 과금 방지를 보장하지 못하면 자원부터 만들지 않는다. |

**D가 실행 전 예약하고 A–D가 [Q10](2026-12-19-acceptance.md)으로 대조한다.** 사용액·진행 중 예약액·다음 요청 최대액을 개인·공용 해당 몫과 팀 한도, 실제 가용 잔액에 맞춰 한 번에 검사하고 확보한다. 최대액 불명은 차단한다. 한도에 닿으면 새 탐색·생성부터 멈추고 확보한 범위에서 결과 확인을 우선한다. 확인할 수 없으면 이유와 직접 확인 경로를 보인다. 상태 조회·중지·기존 증빙 확인·신고는 새 유료 호출 없이 유지해야 한다. 실패·재시도 포함 원가와 실지출을 구별해 사용자·일당과 Verified completion 한 건당을 비교한다. 완료 0건이면 후자는 산출 불가다.

## Proof → SPEC · [S04·S07·S10·S12](2026-12-19-acceptance.md) 확장 제안

1. 합성 계정에서 첫 변경을 저장하고 응답을 끊는다. 독립된 서버 조회와 기기 파일 확인을 남겨 탭 종료·설치 앱 종료·잠금·절전·망 단절을 각각 재생한다. 원격 허용 회차에는 서버 조회가 진행되고, 기기 불가 구간에는 파일 확인이 대기한다. 원격 불허 회차에는 서버 본문 조회가 없어야 한다.
2. 다른 기기에서 중지한 회차와 연결을 해제한 회차를 나눈다. 복귀 시 중지·철회·현재 권한과 대상을 먼저 대조한다. 새 실행은 없어야 한다. 응답을 잃은 변경은 허용된 원본 대조 전까지 ‘확인 중’이고, 철회로 확인할 수 없으면 이유를 보인다. 옛 요청을 다시 보내지 않는다.
3. [공통 추적](2026-12-19-interfaces.md)에 원문 없이 재검토·원본 확인·알림 노출·결과 확인 시각을 구분한다. 모의 수신처별 전송 항목과 원본 반영 횟수를 대조한다.
4. A·B는 변경 신호 유실과 B의 반영 지연, C는 S11의 무알림 구간, D는 두 기기 동시 승인과 삭제 전 백업 복원·늦은 응답을 같은 가상 시계로 재생한다. S12에서 도구가 새 권한을 요구하면 대기하고 이전 버전으로 돌아가도 삭제·시도 기록을 되돌리지 않는다. 비용은 동시 예약과 지속 과금 중단 실패를 합성 입력으로 비교한다.

**선택 순서.** 같은 원본·장애 시점에서 한 요소만 바꾼다. 무단 접근·전송, 중지 뒤 실행, 삭제 자료 재노출, 중복 변경, 허위 완료나 상한 초과가 한 번이라도 있으면 탈락이다. 관찰 공백은 보류다. 남은 안에서 복구·지연·원가와 팀 작업 시간을 비교한다. [19번](2026-12-19-integration.md#proactivity--19번-발견과-재검토)은 첫 7일 사용 뒤 놓친 기회·불필요한 제안·방해를 함께 다시 본다.

[ADR 0003](../adr/0003-research-spec-build.md)에 따라 구현 당일 합성 판정과 이후 허용된 1번 환경의 실기기 복귀·계정별 지원·실청구·공개 심사·Q14 장기 관찰은 별도 증거다. 특정 경로가 막혀도 제품 범위에서 빼거나 다른 경로의 성공으로 대신하지 않는다.
