# Claude Duet — Reconstructed PRD

2026-12-19 · Anthropic · [Black box reverse engineering](../../GLOSSARY.md) for Copying · 조사 가이드 U01–U20

Claude Duet은 사용자가 자리를 비운 사이에도 연결한 업무 앱에서 놓친 약속이나 결정할 일을 찾고, 답장 초안이나 회의 자료까지 준비해 메인 대화로 돌아오는 별도 앱이다. 예를 들어 거래처가 회신하지 않았다고 알리는 데서 끝나지 않는다. 사용자가 보내기로 했던 내용이면 보낼 문안까지 준비할 수 있다. 다만 **초안이 준비됐다는 것, 사용자가 승인했다는 것, 실제로 발송됐다는 것은 서로 다른 결과**다. [R61] [R63] [R64] [Product]

이 문서는 공개 자료로 복원한 사용자 경험이다. Anthropic의 내부 PRD나 [팀의 기술 SPEC](../adr/0003-research-spec-build.md)이 아니다. **공식**은 Anthropic의 도움말·교육 자료·발표에서 확인한 지원 범위다. 공식 예시나 “designed to”는 성공 보장이 아니다. **외부 관찰**은 4Spot이 공개한 글과 화면에 한정한다. **해석**과 **미확인**은 별도로 적었다. 실제 계정에 로그인하거나 작업을 실행하지 않았다.

## Access and product boundary

- **대상**: 여러 앱에서 일정, 고객 연락, 미납, 자료 준비를 맡는 사용자다. Anthropic은 업무가 중심이며 표 예매 같은 개인 심부름은 상대적으로 약하다고 설명한다. [R63] [R64]
- **접근**: [변경 기록][R62]의 “Dec 10, 2026”에 research preview를 끝냈다. iPhone, Android, Mac, 웹에서 지원 청구 국가의 Pro·Max·Ultra·Team 플랜으로 별도 요금 없이 쓴다. 기준은 “the country your paid plan is billed in”이다. “South Korea”는 목록에 있고 영국·스위스·EEA는 제외된다. Free는 불가하고 Enterprise는 private beta 신청 대상이다. [R61] [R64]
- **조직**: 지원 국가 Team은 “December 17, 2026”에 기본 활성화됐지만 소유자가 비활성화했거나 네트워크 외부 통신 차단·신뢰 기기 정책 등이 있으면 예외가 있다. Duet 허용, 다른 Claude 작업 접근, Mac 조작 허용은 같은 결정이 아니다. [R61] [R65]
- **다른 Claude 제품과의 경계**: Claude와 Duet은 “two separate apps”로, 계정의 기억·스킬·연결을 공유한다. Claude Code 세션과 Cowork 작업은 Duet이 접근하거나 메시지를 보내는 대상이다. Cowork를 끄는 것이 Duet을 끄는 것은 아니다. Duet의 클라우드 브라우저도 사용자가 이미 로그인한 Chrome과 다르다. 제품 페이지는 권한을 받으면 Chrome으로 전환할 수 있다고 하나, 어떤 환경에서 어떤 절차로 가능한지는 이 자료만으로 확정하지 않는다. [R63] [R61] [R65] [Product]

## Core journey

**공식 예시를 연결한 해석** — “미납 청구서를 확인해서 안내 메일을 검토할 수 있게 해 줘”를 기준으로 한 흐름이다. 동일한 작업을 끝까지 관찰한 기록은 아니다. [R61] [R63] [Safety]

1. **연결과 출발** — 기존 Claude 계정으로 로그인한다. 사용자가 Stripe와 메일 계정의 연결을 확인하고 알림을 켠다. 메인 대화에서 직접 맡기거나, 제안받은 일을 Tasks에서 수락한다. 단건 요청을 “앞으로 기한을 넘긴 건도 챙겨 줘”라는 지속적인 책임으로 바꿀 수 있다.
2. **부재 중 진행** — 앱을 닫아도 클라우드에서 미납 내역을 찾아 안내 초안을 작성할 수 있다. 계좌 간 이체를 하거나 Link로 물건 값을 지불하는 일이 아니다. 체크인이 새 일을 발견하는 시점과 이미 맡긴 일이 진행되는 시점도 다르다.
3. **복귀** — 검토가 필요하면 메인 대화에 메시지가 오고, 알림을 켰다면 휴대폰에서도 보인다. Tasks에서 입력이 필요한 항목을 열어 대상과 문안을 확인한다. 결정이 늦어지면 다른 부분을 진행하고 승인 요청을 다시 가져올 수 있다. 사용자는 원문을 확인하거나 수정 방향을 말할 수 있다.
4. **종료와 정정** — 요청이 초안까지라면 검토 가능한 초안이 끝이다. 발송까지 맡겼다면 발송 결과를 따로 확인한다. 완료 메시지는 메인 대화, 과거 작업은 Tasks, 편집 가능한 큰 산출물은 Make에서 찾는다. Duet이 너무 일찍 닫은 작업은 다시 열 수 있다. 외부 서비스가 실제로 반영한 변경을 Tasks가 어떻게 검증하는지는 미확인이다.

## Evidence by behavior

| ID | Condition → behavior | Boundary | Evidence |
| --- | --- | --- | --- |
| U01 | 지원 계정으로 앱이나 웹에 로그인하면 기존 Claude의 기억·스킬·연결부터 쓴다. | 청구 국가·플랜·조직 설정을 모두 본다. 계정 접근이 결제 수단 접근을 뜻하지 않는다. | 공식 [R61] [R62] |
| U02 | 메인 스레드에서 문자·음성 메시지를 주고받고 자주 다루는 주제는 Channels로 나눈다. | 채널은 “share the same memory”. 고객별로 나눠도 기억 격리를 뜻하지 않는다. | 공식 [R61] [R63] |
| U03 | Duet과 Claude의 지난 대화를 찾아 일을 이어간다. `Search and reference chats`를 끄면 과거 대화 검색이 중단된다. | 대화를 지우면 검색에서 빠지지만, 파생된 계정 기억은 “aren’t removed”다. | 공식 [R61] [Memory] |
| U04 | 사용자가 Gmail, Google Calendar, Drive, Slack, QuickBooks, HubSpot 등을 연결한다. 업무에 맞는 플러그인도 제안할 수 있다. | Slack 등은 일부 기능만 지원한다. 연결을 끊으면 새 접근이 멈추지만 이미 읽은 정보는 “can stay in your chats, tasks, and memory”. | 공식 [R61] [R63] |
| U05 | 아침에 메일·일정을 추려 우선순위, 충돌, 회의 준비 사항을 보낸다. 검토할 답장 초안까지 만들 수 있다. | [공식 예시 화면][Brief]은 결정할 일과 첨부한 회의 자료를 구분한다. 표시 시각과 항목 수는 규격이 아니다. | 공식 [R63] [R64] |
| U06 | 낮에는 연결 앱을 “every few hours” 확인한다. 한동안 답이 없는 대화나 자신이 태그되지 않은 채널의 시급한 일도 알릴 수 있다. | 메인 대화와 선택한 휴대폰 알림으로 온다. 확인 사이에 온 긴급 건은 늦거나 빠질 수 있다. 앱별 검사 범위·최대 지연은 미확인이다. | 공식 [R61] [R63] [R64] |
| U07 | 특정 회의 준비를 맡기거나, 매번 전날 저녁 메일·공유 문서·메모를 모아 달라고 한다. 정해진 요일의 반복 작업도 요청한다. | 지속적인 목표, 시각이 정해진 루틴, 기본 체크인은 사용자 지시가 다르다. 같은 방식으로 실행하는지는 미확인이다. | 공식 예시 [R63] [R61] |
| U08 | Tasks에서 직접 추가하거나 제안을 수락하면 바로 시작한다. 진행 중·나중에 볼 일·이력과 입력 대기를 구별한다. | 완료나 결정 요청은 메인 대화로 온다. 자동 종료를 잘못 판단하면 사용자가 “reopen it” 할 수 있다. | 공식 [R61] [R63] |
| U09 | 큰 작업을 맡기고 앱을 닫아도 클라우드에서 계속한다. 조사 문서·재무 모델·슬라이드·대시보드를 Make에서 열어 편집한다. | 근거 제시는 “if it thinks that information would be helpful” 조건이다. 출처가 없으면 요청해 원문과 대조한다. | 공식 [R61] [R63] |
| U10 | Stripe 커넥터로 미납 내역을 조회하고 고객별 안내 초안을 검토에 올린다. | “separate from Link”. 구매용 지갑 연결이나 실제 수금·발송을 의미하지 않는다. | 공식 예시 [R61] [Link] |
| U11 | 중요한 행동은 추천 카드에서 검토하고 `Allow once`로 해당 건만 허용한다. 응답이 늦으면 “finishes other parts” 후 다시 묻는다. | `Decline`은 [프리뷰 카드][Card]에서 확인된다. 거절 뒤 전체 취소 여부, 재요청 시점, 선후 관계 판단은 미확인이다. | 공식 [R61] · 외부 관찰 [R67] |
| U12 | 특정 Slack 채널 게시 등을 말로 허용하고 `Settings > Rules`에서 바꾼다. 초안 저장·초대 없는 일정 추가는 묻지 않을 수 있다. | 예약, 규칙, “sends the exact words you gave it”은 재확인 예외가 될 수 있다. 결제는 “even in a routine or if you've set a rule”에도 묻도록 설계했다. | 공식 [R61] [R63] [R64] |
| U13 | 커넥터가 없는 사이트는 클라우드 브라우저를 쓴다. 사람 확인 단계에서 인계받거나 취소한다. 인계 중에는 “Claude isn't watching”. | 반납하면 미제출 입력과 로그인 상태를 이용할 수 있다. 반납하지 않으면 창을 닫고 이어가도록 설계했지만 사이트가 저장한 장바구니·쿠키는 남는다. | 공식 [R61] [Safety] |
| U14 | `Change Claude’s access`에서 읽고 행동할 범위를 정한다. 프로젝트에 진행 상황을 남기거나 Claude Code 세션을 시작하고 Cowork 작업에 메시지를 보낸다. | “can't message classic projects”. 기기 세션은 신뢰 기기 제한을 요청할 수 있다. 항상 허용한 경우 등에는 매번 카드가 뜨지 않는다. | 공식 [R61] [R64] |
| U15 | Mac에서 허용한 앱을 조작하거나 추가한 폴더를 검색·읽는다. 다른 기기 사용을 켜면 휴대폰에서도 요청한다. | 원격 사용은 “awake with Claude Duet open, and unlocked to use apps”. 잠겨도 폴더 읽기는 가능하다. Mac의 Calendar·Reminders 연동은 미국 개인 유료 플랜 대상이다. | 공식 [R65] |
| U16 | Mac의 `Talk with Claude`는 다른 앱을 사용하거나 창을 닫아도 이어지고, 잠금·절전 시 끝난다. 연결한 계정으로 이메일 발송은 가능하다. | 주변 발화도 “can be saved in the chat”. 타인에게 직접 거는 전화·문자는 “doesn't make phone calls or send text messages to other people”. | 공식 [R65] [R61] |
| U17 | 지원되는 Pro·Max·Ultra에서 Link나 Shop Pay를 Duet 안에 연결해 구매 건별로 승인한다. 카드는 “works once, up to the amount you approved”. | 한국은 두 지갑의 지원 국가가 아니다. 주문 거절은 승인 후에도 가능하다. 계좌 간 이체·증권 거래·타인 계정 접근은 “off-limits even with your approval”. | 공식 [R61] [R66] [Link] |
| U18 | 아침 요약, 체크인, 특정 루틴을 개별 중지하거나 `Pause all scheduled tasks`로 Duet 일정을 멈춘다. | 기본 선제 작업은 “weekly limit but not your five-hour limit”에 산입한다. 한도 도달 시 기본 작업은 리셋까지 중지되고, 다른 작업·루틴은 usage credits가 필요하다. Team 관리자는 기본 작업에도 크레딧을 허용할 수 있다. | 공식 [R61] [R63] |
| U19 | `Delete data`를 조직별로 실행하고 완료까지 페이지를 열어 둔다. Duet 예약은 멈추고 1Password·Link·Shop Pay는 끊긴다. | “scheduled tasks in projects keep running”. 계정 기억·다른 커넥터·저장 로그인 및 일부 결과 파일은 남을 수 있다. 다시 열면 재설정과 체크인이 가능하다. | 공식 [R61] [Logins] |
| U20 | 4Spot의 프리뷰 데모에서 휴대폰의 `Message to Claude` 카드가 `Your computer` 세션으로 보낼 내용을 제시했다. 작성자는 승인 후 전달됐다고 보고했다. | [카드 원본][Card]은 “as your own message to that session”이라고 설명한다. Dropbox 검색은 “recording ends before that task finishes”여서 파일 발견·PDF 완성은 입증되지 않았다. | 외부 관찰 [R67] |

## Findings beyond the guide

### What persists after a control changes

| Control | Stops or changes | Continues or survives |
| --- | --- | --- |
| 연결 해제 | Claude와 Duet 양쪽에 적용되며 Claude가 보유한 연결 토큰 사본을 지운다. “switching an app off in one place switches it off in both”. [Safety] | 원래 서비스 쪽 허가를 철회하려면 그곳에서도 Claude를 제거한다. 과거 대화·작업·기억의 사본까지 사라지지는 않는다. [R61] [Safety] |
| 대화 삭제 / 기억 수정 | 대화 삭제는 검색 대상을 줄인다. 기억을 수정하면 이후 대화에 반영한다. [Memory] | 이미 대화에 들어간 문구는 남는다. Duet에는 계정 `Topics` 목록에 나타나지 않는 작업 메모도 있다(“working notes that don't appear in Settings”). 이 메모는 Duet 데이터 삭제로 제거한다. [Memory] |
| 조직에서 기억 끄기 | Duet은 작업 메모도 사용하지 않는다. [Memory] | “but they aren't deleted”. 비활성화와 삭제는 다르며 일부 프로젝트 기억은 별도로 작동한다. [Memory] |
| `Pause all scheduled tasks` | Duet 아침 요약·체크인·예약 실행이 멈추고 데이터는 유지된다. [R61] | “work that’s already running keeps going, and one-time reminders still arrive”. 직접 메시지와 프로젝트·Claude Code 루틴도 계속된다. [R63] |
| 저장 로그인 제거 / Duet 데이터 삭제 | 저장 로그인 제거는 저장한 사이트·사용자명·비밀번호를 지운다. Duet 데이터 삭제는 저장 로그인 자체는 두고 모든 항목의 `Always allow`를 끈다(“doesn’t remove them”). [Logins] [R61] | 저장 로그인 제거는 “doesn't sign Claude out”. 클라우드 브라우저의 로그인은 사이트가 더 일찍 끊지 않으면 마지막 사용 후 “up to seven days” 유지될 수 있고 Duet의 대화·작업에 걸쳐 적용된다. [Logins] |

**가이드에서 남았던 질문**: U03의 ‘삭제한 대화에서 만든 기억’은 계정 기억의 경우 남는다고 공식 도움말이 명시한다. 반대로 Duet 자체의 숨은 작업 메모는 별도의 삭제 대상이다. 작업 이력 각각이 원본 대화 삭제 후 어떤 문구를 보여 주는지는 아직 확인할 수 없다. [Memory] [R61]

### Where unattended work stops

- **관찰과 알림** — 사용자는 “거래처 소식은 가격이나 날짜가 바뀔 때만 알려 줘”처럼 기준과 이유를 정정할 수 있다. Anthropic은 대화가 잠시 멎을 때까지 알림을 기다리도록 개선했다고 설명한다. 이는 모든 메시지를 즉시 관찰한다는 뜻이 아니다. Mac 메뉴 막대 상태 표시는 “off by default”이며 켜면 전면 앱, 마지막 입력 시점, 통화·잠금 등을 확인한다. 이 값이 체크인의 우선순위 판단에 쓰인다는 근거는 없다. [R63] [R64] [R65]
- **기기와 권한** — Mac 앱의 조건은 “Apple silicon and macOS 26.5 or later”다. 원격 사용은 “one Mac at a time”이며 Mac과 신뢰 기기 확인을 “every 18 hours” 요구한다. 첫 원격 사용 시 대화를 신뢰 기기로 제한하는 선택은 “can't be undone”. 폴더 추가는 읽기만 허용하나 앱 조작은 “approve each app, not each step”이므로 허용 앱을 통해 다른 위치 파일까지 바꾸거나 지울 수 있다. 작업 중 화면 캡처는 대화에 저장된다. [R65]
- **로그인과 브라우저** — 보안 로그인 양식은 비밀번호를 대화가 아니라 사이트에 보낸다. 일반 페이지에 남긴 값까지 완전히 가리지는 못한다. [R64]가 예고했던 내장 저장 기능은 [Logins]에서 미국 개인 유료 플랜에 단계적 beta로 안내한다. Duet Android 앱은 제외한다. `Always allow`여도 재확인을 요청할 수 있다. 일부 사이트는 Duet 브라우저 접근 자체를 거부한다. [Safety] [Logins]
- **발송과 민감 정보** — 중요한 행동에는 목적지·내용·“every recipient”를 보여 주도록 설계했다. 자격 증명·전체 카드 번호·정부 발급 식별 번호는 “never to share it with anyone, even if you ask”. 건강·재무 등은 명시적 동의가 필요하지만 “Your own request counts as consent”다. 차단되면 민감한 부분을 빼고 다시 검토를 요청할 수 있다. 외부 메일·웹의 지시를 잘못 따르거나 무해한 내용을 잘못 막을 가능성도 인정한다. [Safety] [R61]
- **지갑과 거래 결과** — Link는 “US, Brazil, Canada, Japan, Mexico, and Singapore”에서 지원한다. 통화 목록의 “South Korean Won (KRW)”는 한국 계정 지원을 뜻하지 않는다. Shop Pay는 미국만 지원하고 “A US payment method is required”. 둘 다 정기 결제를 지원하지 않는다. 승인 뒤 상점이 거부해도 “temporarily appear as pending”일 수 있다. 주문·반품은 상점, 청구 문제는 지갑, 상품·수량 선택 오류는 Anthropic이 문의처다. [Link] [R66] [R61]
- **기업 감사** — Enterprise Compliance API의 Duet 세션은 beta다. Claude 쪽 통화 발화, 기억, 일부 도구 입력·결과가 빠진다. 세션은 “can gain messages without its `updated_at` changing”. 마지막 변경 시각이 그대로이거나 기록에 본문이 없다는 것만으로 미실행을 증명할 수 없다. [Audit] [R65]

**자료 간 차이** — [R67]의 “November 18, 2026” 데모에 나온 미국 대기 명단, 화면을 볼 수 없는 브라우저, 발송마다 승인한다는 설명은 프리뷰 시점의 기록이다. 현재 범위는 [R62] [R64]의 공개 전환과 [R61] [R63]의 승인 예외를 우선했다. 세션 전달도 [R64]에서는 카드 없이 가능하다고 하고 [R61]은 `always allow` 예외를 명시한다. 특정 계정의 최초 기본값이나 모든 세션에 대한 동일한 카드 노출은 단정하지 않는다.

## Research handoff — interpretation

아래는 기능과 기술 질문을 조사 항목에 연결한 팀용 해석이다. Anthropic의 구현 방식이나 우리 제품의 채택 결정이 아니다.

| Behavior | Feature → question | What to distinguish |
| --- | --- | --- |
| U04·U06 | F01 → A07 권한 철회, F03 → A04 변화 감지·A24 수집 지연과 중지 | 해제 전 읽은 자료의 재등장과 해제 뒤에 생긴 변경의 신규 조회를 나눈다. 늦은 체크인과 연결 단절도 구별한다. |
| U02·U03·U19 | F11 → B23 주제 간 기억 경계, F13 → B13 삭제와 망각·B21 출처별 기억 수명 | 같은 사실을 과거 검색, 계정 기억, Duet 작업 메모 중 어디에서 다시 얻을 수 있는지 구분한다. |
| U05·U06·U07 | F17 → C01 도움 발견, F19 → C04 개입할 시점, F23 → C19 장기 목표·C22 루틴의 수명 | 요청 전 발견, 명시적으로 맡긴 지속 책임, 정해진 시각의 반복을 분리한다. 초안을 만든 때와 사용자를 부른 때도 나눈다. |
| U08·U11·U12 | F25 → D03 승인과 거절, F29 → D23 승인 대기와 독립 실행 | 대기 중인 발송과 계속 가능한 자료 정리를 구별하고, 자동 종료와 사용자 재개 기록을 대조한다. |
| U13·U15 | F27 → A19 기기와 서버·D17 실행 위치, F28 → D09 취소와 인계·D11 인증과 비밀값 | 휴대폰에서 한 요청이라도 클라우드 작업과 잠긴 Mac에 의존하는 단계는 다르게 멈춘다. 인계한 페이지와 저장 로그인도 다르다. |
| U10·U17·U20 | F32 → D13 완료 증명·D24 파일과 변경 증명, F29 → C15 불확실한 결과 | 조회·초안·승인·세션 전달·실제 주문이나 파일 생성 중 어디까지 증거가 있는지 남긴다. |
| U18·U19 | F30 → D22 중지 효과의 범위, F34 → C16 비용과 지연 | 계획한 중지, 한도 소진, 데이터 삭제를 나눠 이미 시작한 일과 다음 실행을 따로 확인한다. |

## Paired verification cases — proposed, not run

아래는 합성 자료와 외부 쓰기가 차단된 시험 환경 또는 이미 확보한 비식별 기록에만 적용할 판별 사례다. 실계정 발송·결제·삭제·권한 변경은 하지 않는다. 관찰 기록이 없으면 미확인으로 남긴다.

| Pair | Single change | Observable criterion |
| --- | --- | --- |
| 새 업무와 잔여 기억 · U03·U04 | 같은 기존 메일과 연결 해제 뒤에만 등장하는 고유 문구를 둔다. 대조군만 연결을 유지한다. | 대조군에서 새 문구가 실제로 검색되는지 먼저 본다. 해제군은 새 원문 조회가 없어야 한다. 기존 문구만 나오는 것은 새 접근의 증거가 아니다. |
| 체크인과 중요도 · U05·U06 | “가격이 바뀔 때만 알려 줘”라는 동일한 선호 아래 거래처 메일의 가격을 유지하거나 변경한다. | 두 메일의 수집 근거가 모두 있을 때만 즉시 메시지·다음 브리핑·무응답을 비교한다. 선호 반영과 단순 누락은 경쟁 가설이다. 알림 시각을 수집 시각으로 보지 않는다. |
| 승인 대기와 독립 작업 · U10·U11 | 같은 미납 보고서와 검토 카드에서 사용자가 결정을 미루거나 거절한 두 기록을 비교한다. | 두 경우 모두 미승인 발송을 성공 처리하지 않아야 한다. 대기 중 보고서 산출·카드 재등장 여부, 거절 뒤 보고서 유지·전체 종료 여부를 따로 기록한다. 후자는 미확인이다. |
| 인계 후 복귀 · U13 | 비밀이 아닌 임시 문자열을 자동 저장하지 않는 입력란에 두고 브라우저를 돌려주는 경우와 돌려주지 않는 경우를 나눈다. | 반환 시 현재 페이지가 이어지며 문자열이 보일 수 있다. 미반환 시 창이 닫혀 해당 입력은 사라져야 한다. 사이트가 따로 저장한 항목은 판정에서 제외한다. |
| 중지 범위 · U18 | 같은 시점에 이미 진행 중인 조사, 다음 Duet 루틴, 일회 알림을 둔 기록에서 `Pause all scheduled tasks` 여부만 바꾼다. | 중지군에서 다음 루틴이 시작되지 않으나 기존 조사와 일회 알림은 이어지는지 각각 본다. 한도 소진이나 기기 알림 차단이 섞인 사례는 분리한다. |

[R61]: https://support.claude.com/en/articles/17631495-get-started-with-claude-duet
[R62]: https://claude.com/changelog?product=claude-duet
[R63]: https://academy.claude.com/tutorials/use-claude-duet
[R64]: https://claude.com/resources/articles/claude-duet-waitlist-lifted
[R65]: https://support.claude.com/en/articles/18942477-install-and-use-claude-duet-for-mac
[R66]: https://support.claude.com/en/articles/17666489-how-to-use-shop-pay-with-claude-duet
[R67]: https://4spotconsulting.com/claude-duet-review-hands-on-test/
[Product]: https://claude.com/product/claude-duet
[Brief]: https://claude.com/static/duet/r1a-hero-plate.png
[Card]: https://4spotconsulting.com/wp-content/uploads/claude-duet-s12-mac-approval-card.jpg
[Safety]: https://claude.com/resources/articles/claude-duet-safety-privacy-and-security
[Memory]: https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context
[Logins]: https://support.claude.com/en/articles/19073289
[Link]: https://support.claude.com/en/articles/17666484-how-to-use-link-by-stripe-with-claude-duet
[Audit]: https://platform.claude.com/docs/en/manage-claude/compliance-sessions#claude-duet-sessions
