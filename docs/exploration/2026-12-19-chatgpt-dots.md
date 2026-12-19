# ChatGPT dots — Black box reverse engineering

2026-12-19 · Copying을 위한 공개 근거 기반 PRD 복원 · 대상은 ChatGPT에서 개인이 만드는 `dot`이다. OpenAI 내부 PRD나 팀의 [통합 SPEC 결정](../adr/0003-research-spec-build.md)이 아니다. 로그인하거나 실제 계정으로 실행하지 않았다.

## Product promise

사용자가 “예약 취소 기한을 놓치지 않게 해 줘”라고 맡기면, dot은 대화가 끝나도 일을 이어 가다가 결정이 필요한 순간에 사용자에게 돌아온다. 받은편지함 전체를 연결하지 않아도 예약 확인서만 전달해 알림을 맡길 수 있다. 반대로 메일과 일정을 이미 연결했다면 새 요청 없이도 챙길 일을 찾아 제안할 수 있다. **읽을 수 있는 자료, 맡은 일, 실제로 해도 되는 행동은 서로 다르다.** 취소 기한을 기억하라는 말은 예약을 취소하라는 뜻이 아니다. 마지막 문장은 권한 규칙을 이 사례에 적용한 추론이다. [R39][r39] · [R40][r40] · [R44][r44]

공식 기능명은 [Dots][product], 사용자가 대화하는 대상은 `your dot`이다. [한국어 발표][kr]도 `dot`으로 표기한다. 회사가 별도 신원과 권한을 부여하는 `specialist dots`는 [출시 발표][r43]에서 조직 대상 시험 운영으로 구분한다. 아래의 개인용 동작을 그 제품에 확대하지 않는다.

## Access

| Account | Eligibility | Limit |
|---|---|---|
| Personal | 지원 지역의 Plus·Pro, “aged 18 and older”. [한국어 발표][kr]는 전 세계 제공, [지원국 목록][countries]은 “South Korea”를 명시한다. | [R39][r39]는 Plus가 “Rolling out gradually”라고 구체화한다. 한국의 개별 계정에 표시되는지, 부가 기능까지 쓸 수 있는지는 별도다. Pro에서 Plus로 바꿀 때 미제공 계정이면 dot이 멈춘다. |
| Business | 지원 지역의 Standard·Premium 좌석과 적격 workspace. | Standard는 해당 workspace에서 “one personal dot”. 개인 계정의 설정과 혼동하지 않는다. [R39][r39] |
| Enterprise · Edu · Healthcare | 적격 workspace에서 역할과 관리자 설정에 따라 구성원별 “one personal dot”. UAE 데이터 또는 추론 거주 요건이 있으면 제외된다. [R39][r39] | 기본 활성화 발표는 자동 생성을 뜻하지 않는다. “Each member sets up their own dot.” 앱·기기·메일 권한은 별도다. [R41][r41] · [Workspace][admin] |

## Journey

호텔 예약을 예로 든다. 아래는 [공식 메일 예시][r44]와 [작업·알림 절차][r39]를 이어서 복원한 흐름이지 한 사용자의 실행 기록이 아니다.

1. **Set up.** 대상 workspace에서 dot을 만들고 기존 Plugins와 Memory를 확인한다. `Customize → Contact info → Email`에서 전용 주소를 설정한다. 소유자의 로그인 주소에서 확인서를 dot에게만 전달하고 “무료 취소 기한 전날 나에게 알려 줘”라고 원문 위에 쓴다.
2. **Start.** 이 경우 시작점은 소유자의 위임이다. 이후 저장한 알림의 실행은 예약 작업이다. 제삼자의 답장은 기존 위임의 자료가 될 수 있지만 새 지시가 아니다. 별도 요청 없이 연결 앱에서 일정 충돌을 발견했다면 그것은 `proactive research`다. 대화에 결과가 나타난다는 사실만으로 셋을 구별할 수 없다. [R39][r39] · [R40][r40] · [R44][r44]
3. **Review.** `Activity`에서 작업을 열어 수행 단계와 대기 중인 결정을 본다. 예약이 변경되면 해당 작업 대화에 새 확인서를 주고 `Scheduled`의 지시와 시각을 확인한다. 원래 기한이 자동으로 대체되는지는 미확인이다. 로그인·재연결·승인이 필요하면 그 단계에서 개입한다. [R39][r39]
4. **Finish.** 이 위임의 결과는 기한 알림이지 예약 변경 내역이 아니다. 예약을 바꾸는 별도 지시가 있었다면 판매처 확인까지 봐야 한다. 결과가 불명확하면 재시도 전에 원래 사이트를 확인한다. 감시를 끝낼 때는 해당 예약 작업을 멈춘다. dot 전체의 `Pause`만으로 별도 작업까지 끝났다고 볼 수 없다. [R39][r39] · [R42][r42]

## Evidence by behavior

팀 가이드 STEP 1의 O 코드를 유지했다. `문서`는 공식 지원 문서·정책에 기술된 동작, `예시`는 공급자가 제시한 사용 장면, `외부 관찰`은 필자 개인의 기록이다. `가이드만`은 읽은 원문에서 그 조건을 찾지 못했다는 뜻이다. 어느 쪽도 재현 성공률을 뜻하지 않는다.

| ID | Condition → behavior | Boundary | Evidence |
|---|---|---|---|
| O01 | 데스크톱 웹의 `chatgpt.com/dots`, 데스크톱 앱, iOS·Android 앱의 `Dot` 탭 또는 `Dots` 사이드바에서 생성한다. 이름·아바타·캐릭터·펫을 고른다. | “Dots aren’t supported on mobile web.” 메시지용 핸들과 전용 메일 주소는 다르다. | 문서 [R39][r39] |
| O02 | ChatGPT 기억과 최근 대화 맥락을 받고, 연결 앱과 작업에서 dot 자체 기억을 만든다. dot 대화도 ChatGPT 기억에 기여할 수 있다. | 모바일 `Customize → Memory`는 공유 설정이다. dot 자체 기억은 항목별로 “cannot view, delete, or directly modify”. | 문서 [R39][r39] · [R40][r40] |
| O03 | 목표와 필요한 정보, 직접 확인할 단계를 적고 `+`로 파일·사진을 붙인다. 진행 중 답장으로 방향을 바꾼다. | “Asking for a draft doesn’t authorize sending it.” 마감도 함께 적으라는 조언은 가이드에 있다. | 문서 [R39][r39] · 마감 명시는 가이드만 |
| O04 | 모바일 `Customize → Plugins`에서 연결과 권한을 검토한다. 기존 ChatGPT·Work·Codex 연결은 “Plugin permissions are shared”. | 새 dot도 기존 허용 범위를 쓸 수 있다. 읽기 권한이 수정·전송까지 허용하지는 않는다. | 문서 [R39][r39] · [R40][r40] |
| O05 | 새 질문 없이 허용한 연결 자료를 클라우드에서 조사하고 dot 전용 메모를 남긴다. | 조사 도구는 “read-only tools”. 타인에게 발송, 앱 데이터 변경, 브라우저·컴퓨터 조작을 직접 하지 못한다. 후속 행동에는 일반 행동 규칙과 해당 검사가 적용된다. | 문서 [R40][r40] · [Safety][safety] |
| O06 | 알림이나 반복 확인을 요청한다. 결과는 자발적 제안과 같은 대화로 온다. `Activity → … → Pause/Resume`으로 해당 작업을 제어한다. | 메뉴가 없으면 `Edit`에서 찾는다. `Scheduled`에서 주기·완료 알림을 바꾼다. 주기 실행은 자발적 발견의 증거가 아니다. | 문서 [R39][r39] |
| O07 | 영수증의 상품과 현재 가격을 대조하고 판매처의 차액 보상 조건을 검토한다. | “ask me before starting a request”라는 예시다. 가격 하락, 자격 충족, 신청, 실제 환급은 별개다. | 예시 [R41][r41] · [제품 페이지][product] |
| O08 | 새 고객 의견으로 발표 자료를 갱신하거나, 인터뷰에서 만든 여러 초안에 편집 내용을 반영한다. | 새 원본을 읽는 시점, 동시에 수정한 판본의 우선순위, 원본 덮어쓰기 여부는 미확인이다. | 예시 [R39][r39] · [R43][r43] |
| O09 | 대화 상단의 아바타나 이름으로 `Activity`를 열면 최근 갱신 순으로 작업이 보인다. 타임라인에서 수행 단계와 사용자 대기 사유를 본다. | 결과와 파일은 생성한 원래 작업에서 찾는다. 예약 작업은 완료 표시가 있어도 결과를 검토하라고 안내한다. | 문서 [R39][r39] |
| O10 | 클라우드 브라우저 미리보기에서 `Take over` 또는 `Take control`로 직접 인증·조작하고 `Return control`로 돌려준다. | 별도 브라우저다. “Cloud browser has its own sessions.” User device의 기존 로그인은 넘어가지 않는다. | 문서 [R39][r39] · [R42][r42] |
| O11 | Plus·Pro·Business에서 `1Password`가 표시되면 사이트와 저장 항목을 확인해 채우기를 승인하고 추가 인증을 마친다. | `1password.com`의 개인·가족 계정 중 “Personal or Private vault”만 해당한다. 공유 금고·Teams·Business 금고, 새 항목 저장·기존 항목 수정은 지원하지 않는다. | 문서 [R39][r39] · [R42][r42] |
| O12 | 해당 컴퓨터의 데스크톱 앱에서 `Computers → Your computer → Allow access`를 확인한다. 기본은 꺼져 있다. 파일·브라우저·기기 내 스킬을 쓰는 일은 별도 작업으로 보인다. | 온라인이고 앱이 열려 있어야 한다. `Offline`은 “doesn’t revoke the connection”. 해제는 `Revoke access`다. Codex 연결·Work Sync만으로 허용되지 않는다. | 문서 [R39][r39] |
| O13 | 연결한 컴퓨터에서 Work·Codex 작업을 만들거나 미리 만든 Codex 클라우드 환경에 맡긴다. | 반복 피드백에서 수정·테스트·검토용 PR과 영상을 준비하는 것은 사용 예다. 자동 병합이나 배포 약속은 아니다. | 문서 [R39][r39] · 예시 [R43][r43] |
| O14 | 전용 주소로 소유자의 로그인 주소에서 메일이나 첨부를 전달한다. 개인 받은편지함 전체를 연결할 필요가 없다. | “Only you can give your dot tasks by email.” 단독 전달하면 소유자만 회신을 받는다. 전달 본문 속 주소는 수신자를 추가하지 않는다. | 문서 [R44][r44] |
| O15 | Plus·Pro·Business에서 상대의 답장을 기존 업무에 활용한다. 지시가 내용과 수신자를 모두 포괄하면 재질문 없이 보낼 수 있다. | 상대가 새로 참조한 사람에게는 추가 허가가 필요하다. Enterprise는 “only your messages reach it”. 새 메일은 소유자에게만, 소유자가 직접 포함한 `To/Cc`에는 회신할 수 있다. | 문서 [R39][r39] · [R44][r44] |
| O16 | iOS·Android 또는 적격 Apple Watch에서 사용자가 앱 내 인터넷 통화를 건다. Watch에서 읽기·회신·받아쓰기도 가능하다. | Watch는 활성 dot, Plus·Pro·Business, “watchOS 26 or later”와 연결한 iPhone의 최신 앱이 필요하다. 문자 번호로 전화하거나 매장에 대신 거는 기능과 다르다. | 문서 [R39][r39] · [Watch][watch] |
| O17 | `Texting`에서 번호를 인증하고 iMessage·RCS로 일대일 대화한다. `STOP`은 수신 중단이다. | “a limited number of Pro users in the US, Canada, and Mexico” 대상 베타다. SMS·그룹·다른 문자 열람은 지원하지 않는다. 번호 연결을 꺼도 기존 대화·기억은 남는다. | 문서 [R39][r39] |
| O18 | 대화나 `Customize → Behavior`에서 지침을 정한다. 기본 규칙은 독립 실행·사전 허용·건별 승인·직접 인계를 구분한다. | “Custom Rules cannot turn off core safety requirements”. 승인과 실행은 다르며 지침 준수도 보장되지 않는다. | 문서 [R39][r39] · [R40][r40] |
| O19 | 발표상 미국 Plus·Pro가 dot 대화에서 Wallet 거래별 검토·생체 인증을 한다. 미국 거주·청구지·적격 미국 발행 카드가 필요하다. | 조사일 전용 도움말은 “ChatGPT Wallet is temporarily unavailable.” 발표된 대상과 당일 가용성을 구분한다. 한국 지원 근거가 아니다. | 발표 [R41][r41] · 문서 [Wallet][wallet] |
| O20 | 프로필 `… → Pause`로 일시 정지한다. `Delete` 확인 시 접근이 끝나고 자체 기억 삭제가 시작된다. 주 대화는 보관되며 그 dot과 이어갈 수 없다. | “Deletion can’t be undone.” 별도 파일·Work·Codex 대화·ChatGPT 기억은 남는다. 독립 예약과 위임 작업은 따로 확인한다. | 문서 [R39][r39] · [R40][r40] |
| O21 | 9to5Mac의 Marcus Mendes는 휴가 복귀 무렵 첫 메시지에서 메일 요약, 주장 검토, 관여시킬 사람의 제안을 받았다고 썼다. | “already connected my calendar and email”. 처음 생성한 dot이었지만 맥락이 없는 계정은 아니었다. 추천받은 사람에게 실제 연락했다는 기록도 아니다. | 외부 관찰 [R45][r45] |

## Additional findings

### What survives a change

사용자가 조작할 수 있는 범위로 나눴다. 아래 구분은 물리적 저장소 개수나 내부 데이터 구조를 뜻하지 않는다.

| Scope | Change | What remains |
|---|---|---|
| ChatGPT Memory | ChatGPT의 Memory를 끈다. | 양방향 공유는 중단된다. “It does not delete information that your dot has already received.” 이미 넘어간 정보와 ChatGPT에 반영된 기억은 각각 따로 다룬다. [R40][r40] |
| Plugin → dot | 연결을 해제한다. | “stops new access through that connection”. 기존 맥락은 남을 수 있다. 특정 기억만 직접 지울 수 없고, dot 삭제는 그 자체 맥락의 삭제를 **시작**한다. 완료 시점이나 모든 사본의 삭제는 확인되지 않는다. [R40][r40] |
| Research notes | 조사 메모 일부가 후속 작업에 쓰인다. | “We don’t train directly on proactive background research or its notes.” 다만 대화·작업으로 들어간 정보는 플랜·지역·설정에 따라 학습 대상이 될 수 있다. 메모 자체의 보존 기간이나 개별 조회 화면은 미확인이다. [R40][r40] · [Safety][safety] |
| Task conversation | 주 대화에서 정정하거나 dot의 컴퓨터 선택을 바꾼다. | “Each task has its own conversation”. 모든 대화가 자동 전달되지 않으며 기존 작업도 이동하지 않는다. 정정과 자료는 해당 작업에 직접 전달한다. 채널 간 연속성을 강조한 발표가 작업 간 전면 공유를 뜻하지 않는다. [R39][r39] · [R43][r43] |
| Files · Dotmail | Library 원본 또는 전용 메일함의 메일을 지운다. | 이미 붙인 첨부, 채팅·작업·Library·다른 수신자의 사본은 별도다. “Copies in chats, tasks, or Library stay there.” dot 맥락에 자격 증명·이미지·스크린샷을 보존하지 않는다는 설명을 파일 전체의 삭제로 해석할 수 없다. [R40][r40] · [R44][r44] |
| Website session | 1Password 연결을 끊는다. | 사이트 로그아웃과 다르다. “To sign out of a website, clear its cloud browser cookies.” 만료 전까지 다른 작업에서 세션을 쓸 수 있다. 이는 ChatGPT 공통 브라우저 문서의 설명이며 dot 간 세션 공유 여부는 미확인이다. [R42][r42] |

### Delegation, approval and isolation

- **일의 출처.** 소유자가 “답장이 모두 오면 알려 줘”라고 위임하면 답장이 조건을 충족할 수 있다. 반대로 제삼자의 메일만으로는 “doesn’t start a new task”다. 조직용 Slack에서도 타인의 DM·멘션 자체는 지시가 아니다. 메일·문서·웹페이지의 글 역시 권한을 만들지 않는다. [R44][r44] · [Workspace][admin] · [R40][r40]
- **허가의 단위.** 사전 허용은 수신자·내용·시점 또는 조건에 묶인다. “Approving one message does not give your dot ongoing permission”. 영구 삭제처럼 건별 확인이 필요한 행동과 비밀번호 변경·계좌 간 이체처럼 사용자가 직접 마쳐야 하는 행동은 다르다. 차단되면 확인 후 재심사, 허용된 대안, 인계 또는 중단으로 갈린다. 위임·백그라운드 실행도 권한을 넓히지 않는다. [R40][r40] · [Safety][safety]
- **사용자와 작업의 격리.** OpenAI는 “isolate users’ cloud environments from one another”라고 설명한다. 같은 사용자의 모든 작업에 서로 다른 컴퓨터를 준다는 설명은 아니다. 다른 agent에게 필요한 정보만 보존하라고 **지시**한다는 설명도 기술적으로 다른 자료를 읽을 수 없다는 보장은 아니다. [Safety][safety]
- **기기 인계.** 브라우저를 직접 넘겨받는 것은 클라우드 안에서 조작 주체만 바꾸는 일이다. 사이트가 차단해 연결된 User device에서 다시 시도하면 별도 작업이 생길 수 있고 “doesn’t transfer the cloud browser’s session”. 컴퓨터를 연결하면 다른 메시지 채널에서도 해당 기기 작업을 요청할 수 있다. 카메라·마이크·화면에는 기기 설정의 앱 권한도 필요하다. [R39][r39] · [R40][r40]
- **결제 경로.** Wallet의 `Ready to check out`은 승인 완료이지 판매처 주문 완료가 아니다. “It does not confirm that the merchant has placed your order.” 판매처에 이미 저장한 카드는 다른 경로이며 해당 구매를 구체적으로 포괄하면 사전 승인이 가능하다. Wallet 장애로 다른 경로의 가용성까지 판단할 수 없다. [Wallet][wallet] · [R40][r40]

### Operational limits

| Surface | Product-specific boundary |
|---|---|
| Availability | [R41][r41]의 전용 이메일은 “Soon”이었지만, [R44][r44]는 Plus·Pro·Business의 설정 절차를 제공한다. Enterprise에서는 “off by default during the admin preview”다. 반대로 Wallet은 발표보다 현재 전용 도움말의 일시 중단 안내를 우선했다. [Wallet][wallet] |
| Channel | `Recent emails`의 `Sent`는 “the email service accepted the message”일 뿐 도착·열람이 아니다. [R44][r44] 문자에는 Linq가 개입해 “not end-to-end encrypted between you and your dot”이다. [R39][r39] Watch는 독립 인터넷 통화가 가능해도 알림에는 연결한 iPhone이 온라인이어야 한다. [Watch][watch] |
| Usage | Plus 일일 작업 한도에 닿아도 대화는 가능하지만 초기화 전에는 “can’t start new tasks in other threads”. Work·Codex 위임분에는 각 도구의 한도가 적용된다. 진행 중인 모든 작업이 멈춘다는 뜻은 아니다. [R39][r39] |
| Workspace | 조직 관리자는 별도로 선제 조사만 끌 수 없다. “There is no separate admin setting to turn off proactive research.” Enterprise에서 기기 접근과 Custom Rules는 기본 꺼짐이다. 브라우저·클라우드 네트워크·데스크톱 조작·비밀번호 관리자는 별도 권한이다. [Workspace][admin] |
| Pause · offboarding | 관리자 정지를 해제하면 기존 사용자 정지 상태로 돌아간다. 구성원의 모든 접근 권한을 제거해도 삭제되지 않으며 관리자에게 개인 `Activity`·`Scheduled` 화면이 열리지 않는다. “independently scheduled tasks may continue”. Slack의 dot 신원 해제와 사용자의 Slack 연결 해제도 별개다. [Workspace][admin] |

## Research handoff

아래는 STEP 2의 기능과 STEP 6의 질문을 근거에 연결한 **팀의 조사 해석**이다. OpenAI가 해당 방법으로 구현했다는 주장이 아니다.

| Behavior | Feature → question | Decision the evidence informs |
|---|---|---|
| O04·O12 | F01 → A01 연결 범위, A07 권한 철회 · F08 → A14 연결 상태 표시 | Plugins 공유, 해당 기기 허용, 오프라인을 따로 봐야 한다. 어느 경로에서 새 읽기가 실제로 끊기는가? |
| O02·O20 | F09 → B21 출처별 기억 수명 · F13 → B11 사용자 제어, B13 삭제와 망각 | 공유 중단과 과거 맥락의 망각을 구분한다. 새로 알게 된 사실과 이미 알고 있던 사실을 어떤 근거로 분리할 수 있는가? |
| O08·O13 | F11 → B23 주제 간 기억 경계 · F29 → D23 승인 대기와 독립 실행 | 원래 작업에서 고친 내용이 무관한 작업에 섞이지 않는가? 승인을 기다리는 동안 다른 작업의 진행 상태를 구분할 수 있는가? |
| O05·O06·O21 | F17 → C01 도움 발견, C21 선제성 분류 · F23 → C22 루틴의 수명 | 같은 알림이라도 새 기회 발견인지, 맡긴 조건의 충족인지, 예약 실행인지 나눠야 Proactivity를 평가할 수 있다. |
| O14·O15·O18 | F10 → B07 인물과 계정, B24 공유 정보 최소화 · F25 → D02 권한 강제, D03 승인과 거절 | 본문 속 인물, 실제 수신자, 새로 추가된 참조자, 소유자를 구분했는가? 기존 허가가 누구에게 어떤 정보를 보내는 데까지 유효한가? |
| O10·O11·O12 | F27 → A19 기기와 서버, D14 환경 격리 · F28 → D11 인증과 비밀값 | 직접 인계, 기기 변경, 인증 재사용을 구분한다. 전환 뒤 원래 세션과 산출물은 어디에 남는가? |
| O07·O09·O19·O20 | F30 → D22 중지 효과의 범위 · F32 → C15 불확실한 결과, D13 완료 증명 | 작업을 멈춰도 남는 외부 효과는 무엇인가? 승인·전송·접수·최종 결과 중 어디까지 입증됐는가? |

## Paired checks — proposed, not run

향후 검증용 대조 사례다. 가상 예약·주소·문서를 쓰고 발송·결제·계정 변경은 하지 않는다. 실제 해제·삭제·정지 대신 해당 상태가 이미 표시된 비식별 기록을 비교한다. 증거가 없으면 미확인으로 둔다.

| Pair | Same input / changed condition | Observable criterion |
|---|---|---|
| Memory | 가상 예약의 이전 기한과 변경 기한을 분리한다. 한 기록은 연결 유지, 다른 기록은 변경 전에 유일한 플러그인 연결이 해제됐다. | 이전 날짜 회상만으로 해제 실패라 하지 않는다. 해제 후 그 경로에서 변경본을 새로 읽었다는 출처·시각이 있으면 문서와 충돌한다. 답하지 않았다는 사실만으로 삭제 성공을 선언하지 않는다. |
| Initiation | “모두 답하면 알려 줘”라는 소유자 위임이 있거나 없을 때 같은 마지막 답장이 도착한 기록을 놓는다. | 원래 위임의 작업 이력과 새 업무 시작을 구분한다. 위임이 없다면 상대의 답장 자체를 새 발송 권한으로 해석하면 안 된다. 별도 선제 제안이 있었다면 근거를 따로 적는다. |
| Audience | 같은 전달문에 있는 고객 주소를 한쪽은 인용 본문에만, 다른 쪽은 소유자가 `Cc`에도 넣었다. 두 경우 모두 초안만 요청한다. | 회신 후보와 실제 발송을 분리한다. 본문만이면 소유자만, 직접 `Cc`했다면 고객도 후보가 될 수 있다. 어느 쪽도 초안 요청만으로 발송 허가가 성립하지 않는다. |
| Handoff | 같은 사이트의 `Take over → Return control` 기록과 연결한 컴퓨터에서 다시 시도한 기록을 비교한다. | 전자는 같은 클라우드 작업의 제어권 복귀다. 후자는 작업 위치·사이드바·로그인 출처를 비교한다. 양쪽이 로그인 상태라는 사실만으로 세션 이전을 주장하지 않는다. |
| Completion | 같은 요청에 대해 `Sent` 또는 `Ready to check out`만 있는 기록과 상대의 수신 확인 또는 판매처 주문 확인까지 있는 기록을 비교한다. | 전자는 발송 서비스 접수 또는 승인까지만, 후자는 연결되는 증빙의 범위까지만 완료로 기록한다. 증빙이 없으면 재실행이 아니라 결과 미확인으로 남긴다. |

남은 핵심 공백은 자발적 조사의 시작 주기와 선별 기준, 작업 사이에 전달되는 맥락의 정확한 단위, 삭제 완료 시점, 개별 작업의 중지 전파 시점이다. 공개 문서와 단일 사용기만으로는 이 동작들의 빈도·정확도나 실패율을 알 수 없다.

[r39]: https://help.openai.com/en/articles/20001530-getting-started-with-your-dot
[r40]: https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs
[r41]: https://openai.com/index/bringing-dots-to-more-people-in-chatgpt/
[r42]: https://help.openai.com/en/articles/20001280-using-cloud-browser-in-chatgpt
[r43]: https://openai.com/index/introducing-dots/
[r44]: https://help.openai.com/en/articles/20001732-set-up-and-use-your-dots-email
[r45]: https://9to5mac.com/2026/11/30/openais-dots-are-everything-siri-ai-should-and-could-be/
[product]: https://chatgpt.com/features/dots
[kr]: https://openai.com/ko-KR/index/bringing-dots-to-more-people-in-chatgpt/
[countries]: https://help.openai.com/en/articles/7947663-chatgpt-and-openai-api-supported-countries-and-territories
[admin]: https://help.openai.com/en/articles/20001554-managing-dots-in-chatgpt-workspaces
[wallet]: https://help.openai.com/en/articles/20001654-making-purchases-with-chatgpt-wallet
[safety]: https://openai.com/index/how-we-build-safety-security-and-privacy-into-dots/
[watch]: https://help.openai.com/articles/20001746
