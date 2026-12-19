# A · D — Service paths and Access scope

[결정 1·2·4](2026-12-19-integration.md)에 따라 PC 웹과 iOS·Android 설치 앱을 각각 시험한다. 아래는 공개 문서와 시험 제안이다. 실제 계정 연결·인증·발송·결제는 하지 않았다. [PRD-03·04·08](../../PRD.md)의 기준은 유지한다.

**핵심 차이.** ‘본문만 읽기’와 ‘참석자 없는 일정 한 건만 변경’은 일반 Google 연동에서 고를 수 있는 OAuth 범위가 아니다. 전자는 첨부, 후자는 다른 일정·초대까지 다룰 수 있는 권한을 포함한다. 어디까지 서비스가 막고 어디부터 제품이 막는지 따로 보여 줘야 한다.

## Choice · 1, 2, 4

- **1 · 시험 환경.** 국내 PC 웹에서 개인용과 업무용 Google 시험 계정을 나누고, iOS 앱과 Android 앱에서 각각 수신·승인·중복 여부를 대조한다. 개인 계정 두 개로는 [조직별 앱 차단](https://support.google.com/a/answer/7281227?hl=en)을 검증할 수 없다. 관리형 Workspace 계정이 없으면 조직 경로는 미검증이다.
- **2 · 연결 순서.** 첫 연결 때 헤더·본인 소유 일정 조회를 제안하고, 본문에서만 보이는 변경까지 자동으로 찾겠다면 그 자리에서 본문 읽기를 선택하게 한다. 이때 헤더 권한을 따로 중복 요청할 필요는 없다. 쓰기·발송은 각각 처음 필요할 때 요청한다. 뒤늦게 본문을 요청하면 그 전의 본문 전용 단서는 놓친다.
- **대안과 전환 조건.** 계정 전체에 대한 읽기 허용이 불가능하면 사용자가 원문을 건네거나 [Google Workspace add-on](https://developers.google.com/workspace/add-ons/concepts/workspace-scopes)에서 열린 메일에 직접 작용하는 `gmail.addons.current.message.action`을 비교한다. `current.message.readonly`는 같은 대화까지 읽을 수 있다. 열린 일정용 `calendar.addons.current.event.write`도 별도 연동이다. 이 경로로는 사용자가 열기 전의 자동 발견을 입증하지 못한다.
- **4 · 공동 업무.** 공유 캘린더 변경까지 필요할 때만 소유 범위 밖의 권한을 검토한다. 사용자에게 누가 어느 계정으로 누구에게 무엇을 보낼지 보여 준다. [공유 역할](https://developers.google.com/workspace/calendar/api/concepts/sharing)의 `writer`는 기술상 편집 가능하다는 뜻이지, 그 사람이 제품에서 승인할 수 있다는 뜻은 아니다. 승인자가 미정이면 변경·공개를 보류한다.

## Google · documented capabilities and proposed checks

아래는 `https://www.googleapis.com/auth/` 뒤의 이름이다. [Google OAuth](https://developers.google.com/identity/protocols/oauth2/resources/granular-permissions)는 일부만 허용할 수 있다. 요청 목록 대신 돌아온 허용 범위와 해당 원본의 실제 접근 가능 여부로 Connected account별 Access scope를 확인한다. Task delegation과 Action approval은 따로 판단한다.

| Action | Provider · 문서상 허용 범위 | Product · 시험할 경계와 증거 |
|---|---|---|
| 메일 후보 찾기 | `gmail.metadata`로 [지정 헤더](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get)를 읽는다. [본문 형식](https://developers.google.com/workspace/gmail/api/reference/rest/v1/Format)과 [목록 검색 `q`](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/list)는 쓸 수 없다. | 본문에만 16시가 있으면 제목·발신자까지만 표시한다. 검색 실패를 ‘변경 없음’으로 세지 않는다. |
| 본문 자동 발견 | `gmail.readonly`로 본문과 [첨부](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages.attachments/get)까지 읽을 수 있다. [두 읽기 범위 모두 Restricted](https://developers.google.com/workspace/gmail/api/auth/scopes)다. | 본문만 허용한 시험에서 16시의 출처를 확인하고 첨부의 별도 표식이 결과에 없어야 한다. MIME 전체를 받았다면 ‘첨부 미수집’이라고 하지 않는다. 헤더만으로도 제한 데이터의 서버 저장·전송 관련 보안 평가를 면제받는 것은 아니다. |
| 메일 발송 | [직접 발송](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/send)은 `gmail.send`만으로 가능하다. 이 권한으로는 [보낸 메일을 다시 읽을 수 없다](https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get). [HTTP 200도 발송 보장이 아니다](https://developers.google.com/workspace/gmail/api/guides/handle-errors). | 비공개 초안에는 발송 권한이 필요 없다. 정확한 직접 지시라면 지정 시험 수신함에서 발신자·문구·고유 표식이 일치하는 한 건을 대조한다. 참조인이 추가되면 확인 전 발송 0건. 독립 증거가 없으면 미확인이다. |
| 일정 읽기 | [가용 시간 조회](https://developers.google.com/workspace/calendar/api/v3/reference/freebusy/query)는 본인 `calendar.freebusy`, 접근 가능한 달력은 `calendar.events.freebusy`다. [일정 상세](https://developers.google.com/workspace/calendar/api/v3/reference/events/list)는 소유분 `calendar.events.owned.readonly`, 공유분까지는 `calendar.events.readonly`와 원본 권한이 필요하다. | 바쁜 구간만으로 14시 면접을 식별하지 않는다. ‘16시 가능 여부’만 공유한다면 해당 구간의 답만 전달한다. 제목·다른 빈 시간은 보내지 않는다. |
| 기존 일정 한 건 변경 | [OAuth 범위](https://developers.google.com/workspace/calendar/api/auth)는 소유분 `calendar.events.owned`, 공유분까지는 `calendar.events`다. `calendar.app.created`는 앱이 만든 보조 달력용이다. | 한 건 제한은 제품에서 계정·달력·일정 ID로 검사한다. 반복이면 [해당 회차](https://developers.google.com/workspace/calendar/api/guides/recurringevents)만 바꾼다. 쓰기 거절 시 비교·직접 수정은 남기고, 허용 시 원본의 새 시각과 다른 회차 불변을 확인한다. |
| 초대·참석자 통지 | [동일한 변경 API](https://developers.google.com/workspace/calendar/api/v3/reference/events/update)로 `attendees`도 수정한다. `sendUpdates`는 알림 대상이지 초대 금지 권한이 아니다. [주최자 변경은 참석자에게 전파](https://developers.google.com/workspace/calendar/api/concepts/inviting-attendees-to-events)될 수 있다. | [주최자·참석자 누락 여부](https://developers.google.com/workspace/calendar/api/v3/reference/events)를 재조회한다. `attendeesOmitted=true`를 ‘없음’으로 해석하지 않는다. 승인 뒤 참석자가 생기면 쓰기 0건. 초대가 목적이면 주최자 측 명단과 시험 상대의 초대를 대조한다. 참석 수락은 별개다. |

**반례 · 2·4.** ‘참석자 없음’을 확인한 직후 다른 사람이 한 명을 추가한다. 재조회 뒤에도 경합할 수 있으므로 직전 버전으로 [If-Match](https://developers.google.com/workspace/calendar/api/guides/version-resources)를 건 변경은 `412`로 거절되어야 한다. 새 조건을 보여 주고 멈춘다. 달력 버전이 같아도 새 메일로 17시가 됐다면 [S03](2026-12-19-interfaces.md)에서 따로 막아야 한다.

## Domestic routes · 1, 4

**판정 제안.** 지역·계정 유형·기기·채널·Action마다 단계별로 기록한다. 원본으로 요청 결과가 확인되면 ‘실계정 완료’, 사용자가 이어받아야 하는 단계는 ‘인계’, 해당 조합을 배제하는 명시적 제약이 있으면 ‘지원 불가’, 증거가 없거나 불명확하면 ‘미검증’이다. 인증을 인계했다가 재개한 경우 인계 단계와 최종 결과를 모두 남긴다. 아래 후보의 국내 실계정 성공은 모두 미검증이다.

| Path | Provider · 확인한 조건 | Test · 성공 증거와 한계 |
|---|---|---|
| 대리 전화 | [Twilio 한국 지침](https://www.twilio.com/en-us/guidelines/kr/south-korea-voice-guidelines---twilio)은 국내 발신 번호 표시를 보장하지 않고 수신자 부담 번호는 수신 전용으로 제한한다. [Grok의 전화 지역](https://docs.grok.com/grok-bot/chat-and-collaboration)은 미국·캐나다·영국이다. | 발신 번호·비용·상대 동의를 확인한 시험 통화에서 실제 착신과 지정 질문에 대한 답을 양쪽에서 대조한다. 대본 인계·통화 종료는 문의 성공이 아니며 예약은 별도 확인서가 필요하다. |
| 결제 | [토스페이먼츠 결제창](https://docs.tosspayments.com/guides/v2/payment-window/integration)은 가맹점 연동이다. 테스트 키는 청구되지 않고 인증 성공 뒤에도 결제 승인이 남는다. 임의 판매자 대신 승인할 권한을 주지 않는다. | 최종 조건에 대한 매회 Action approval 전 청구 0건. 구매자 인증을 인계하고 실제 주문 번호·금액·승인 내역 한 건을 대조한다. 시험 결제나 인증 복귀만으로 실결제를 입증하지 않는다. |
| 메신저·문자 | [카카오톡 메시지](https://developers.kakao.com/docs/ko/kakaotalk-message/common)는 같은 서비스를 쓰는 친구에게 사용자가 직접 보내는 경로다. 친구 발송에는 추가 권한이 필요하다. [dots 문자](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot)는 일부 북미 계정 대상이다. | 같은 서비스의 시험 상대에게 직접 발송한 기록과 수신을 대조한다. 별도로 회신이 원래 Task로 돌아와야 양방향 성공이다. 사용자 발송을 비서 발송·기존 대화 열람·국내 문자 수신 근거로 쓰지 않는다. |
| 외부 개발 세션 | [GitHub Copilot의 시험 공개 API](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/cloud-agent/use-cloud-agent-via-the-api)는 사용자 자격으로 작업을 시작·조회한다. 설치 토큰만으로는 지원하지 않는다. [dots의 Codex 경로](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot)는 미리 만든 환경이 필요하다. | 허용한 시험 저장소·기준 버전에서 맡긴 요청과 반환된 변경본·해당 버전의 시험 결과를 대조한다. 접수 ID만으로는 개발 완료가 아니다. 새 작업 생성으로 기존 세션 재개나 다른 제품 연동을 입증하지 않는다. |

## Handback and SPEC

1. **인계 전** 대상 사이트·계정·남은 단계와 이미 반영된 일을 보여 준다. 인증 화면에 들어가기 전에 비서의 관찰·입력을 멈춘다. 비밀번호·인증 코드를 대화나 기록으로 받지 않는다.
2. **명시적 반환 후** 계정·권한·수신자·금액·첨부·기처리 내역을 원본과 다시 맞춘다. 바뀐 조건은 재확인하고, 직접 끝낸 일은 사용자 처리로 구분한다. 결과를 모르면 확인 중으로 두고 반복하지 않는다. [S09](2026-12-19-acceptance.md)에서는 인계 중 첨부를 바꿔 이전 파일 제출 0건을 확인한다.
3. **SPEC 전달 제안.** 경로별로 환경·실제 허용 범위·인계 구간·Actor·원본 증거·미확인 항목을 붙인다. [ADR 0003](../adr/0003-research-spec-build.md)에 따라 구현 시점에는 거절·변경·중복 방지를 합성 시험으로 확인하고, 별도 동의가 있는 실계정 시험과 공개 배포 심사 증거를 분리한다. [A 원안](a-connection-observation.md)의 두 읽기 권한만으로 [S00](2026-12-19-acceptance.md)의 본문 발견과 일정 변경을 통과시키지 않는다.
