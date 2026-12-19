# Black box reverse engineering · 다섯 제품에서 무엇을 재현할 것인가

2026-12-19 · [Copying](../../GLOSSARY.md)을 위한 제품 조사. [A–D 기술 조사와 최종 SPEC](../adr/0003-research-spec-build.md)에 넘길 근거이며, 팀이 채택한 요구사항이나 제조사의 내부 PRD가 아니다.

사용자에게 먼저 도착한 제안이라도 일을 시작한 주체와 허용된 행동이 다르다. 다섯 제품을 비교할 때는 **누가 일을 시작했는지, 무엇을 읽었는지, 어디까지 바꿔도 되는지, 사용자가 멈추면 무엇이 남는지**를 각각 기록한다.

## Product notes

첫 열은 제품별 요구사항과 검증 사례다. 두 번째 열의 링크는 제조사 문서다. 조사 가이드 STEP 1의 106개 항목은 조사 범위이지, 실측한 기능 수가 아니다. 실제 계정으로 실행하거나 성능을 측정하지 않았다.

| 제품별 문서 | 원본에서 구분해야 할 동작 | 그대로 일반화하면 생기는 오류 |
|---|---|---|
| [Pickle · P01–P21](2026-12-19-pickle.md) | [Explore](https://www.pickle.com/help/tasks/explore-suggestions)에서 카드를 연 뒤 `Start`를 눌러야 내용이 사용자 메시지로 Chat에 들어간다. | 카드를 보여 준 시점을 작업을 위임한 시점으로 센다. |
| [Claude Duet · U01–U20](2026-12-19-claude-duet.md) | [아침 브리핑과 낮의 점검](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet)은 구별된다. 낮에는 “every few hours”로 설명한다. 승인을 기다리는 동안 다른 부분을 진행할 수 있다. | 주기적 점검을 실시간 감지로 쓰거나 승인 하나 때문에 전체 작업을 멈춘다. |
| [Meta Muse · M01–M21](2026-12-19-meta-muse.md) | [메일 읽기와 발송 권한](https://about.fb.com/ko/news/2026/12/muse-does-the-work-you-stay-in-control/)은 별개다. 메일을 연결하면 먼저 살펴볼 수 있다. [Instagram 협업 제안 우선 알림](https://about.fb.com/ko/news/2026/12/meta-muse-launch-in-korea/)은 사용자가 요청하는 예다. | 앱 연결을 발송 동의로, 사용자가 정한 조건을 스스로 발견한 일로 해석한다. |
| [ChatGPT dots · O01–O21](2026-12-19-chatgpt-dots.md) | [Proactive research](https://openai.com/index/how-we-build-safety-security-and-privacy-into-dots/)는 허용된 자료를 읽어 비공개 메모를 돌려준다. [그 단계의 도구](https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs)는 직접 발송, 플러그인 내용 변경, 브라우저 조작을 할 수 없다. | 선제 조사에 걸린 제한을 위임받은 모든 작업으로 확대하거나, 반대로 조사만으로 발송까지 허용한다. |
| [Grok Bot · G01–G23](2026-12-19-grok-bot.md) | [대표 Bot](https://docs.grok.com/grok-bot/initiative)은 새 루틴을 제안만 한다. 이미 켜져 있고 결과만 보고하는 자기 루틴은 정시 실행에서 사건 발생 시 실행으로 바꾸고 사후에 알릴 수 있다. | 새 루틴 생성과 기존 루틴의 시작 조건 변경에 같은 승인 규칙을 적용한다. |

## Same request, different outcomes

[헤럴드경제의 국내 사용기](https://biz.heraldcorp.com/article/10974173)에서 기자는 같은 예산·픽업 장소·시간을 주고 **예약 확정 직전까지** 진행하라고 했다. Muse는 상품과 시간을 고른 뒤 로그인을 요청했다. 기자는 해당 서비스의 계정이 없었다. Pickle은 웹에서 막힌 뒤 기자가 중단했고, 매장에 대신 전화하겠다고 제안했다. 통화에 성공한 사례는 같은 기사에 실린 별도 로밍 문의다.

따라서 M21과 P21에서 비교할 대상은 주문 성공률이 아니라 사용자에게 돌아온 시점과 이유다. `로그인 필요`와 `다른 방법 제안`을 구분하고, 둘 다 예약 완료로 기록하지 않는다. 이 사례 하나로 두 제품의 평균 속도나 우열을 판정할 수 없다.

## Handoff to A–D

아래는 STEP 2의 기능 후보와 STEP 6의 기술 질문을 함께 읽는 사례다. 제조사 문서가 보장하는 범위와 우리 제품에서 시험할 가설을 나눴다.

### A · 연결과 관찰 — 알림을 끄면 읽기도 멈추는가?

 **근거.** [Grok Bot의 자발적 점검 R50](https://docs.grok.com/grok-bot/initiative)은 알림을 꺼도 계속된다. 특정 앱을 분리하면 같은 계정의 다른 Bot도 그 앱을 잃는다. [Duet U18](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet)의 `Pause all scheduled tasks`는 Duet의 예약 작업, 점검, 아침 브리핑을 멈추되 데이터는 남긴다. [공식 튜토리얼](https://academy.claude.com/tutorials/use-claude-duet)은 이미 실행 중인 일과 일회 알림, 다른 프로젝트의 루틴은 계속된다고 명시한다.

**SPEC 질문 · F08 → A07, A14, A24.** 알림 끄기, 점검 중지, 연결 해제 각각에 대해 새 읽기, 진행 중인 읽기, 사용자에게 보이는 상태를 구분할 수 있는가? 알림이 없었다는 사실만으로 읽기가 멈췄다고 판정하지 않는다. 접근 기록이 보이지 않으면 해당 결과는 미확인이다.

### B · 기억과 맥락 — 연결을 끊은 뒤 어떤 기억을 직접 고칠 수 있는가?

| 사용자 행동 | 제조사가 명시한 결과 | 그 결과만으로 알 수 없는 것 |
|---|---|---|
| [Pickle P06·P19](https://pickle.com/help/connect/disconnect)에서 연결 해제 | 기존 대화와 기억은 남는다. 지우려면 Bubbles의 해당 기록을 별도로 삭제한다. | 원문을 남겨 뒀을 때 같은 기억을 다시 만드는지 |
 | [Duet U02·U04](https://support.claude.com/en/articles/17631495-get-started-with-claude-duet)에서 채널 변경 또는 앱 연결 해제 | 채널끼리 기억을 공유한다. 연결 해제 이후에도 기존 정보가 대화·작업·기억에 남을 수 있다. [일부 작업 메모](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)는 설정에 표시되지 않는다. | 어떤 기억을 새 채널에서 실제로 선택하는지 |
| [Muse M20](2026-12-19-meta-muse.md)에서 특정 인물을 잊어 달라고 요청 | 기억을 확인하고 정정하거나 특정 주제·인물을 잊어 달라고 할 수 있다. | 파생 자료까지 언제 삭제되는지 |
 | [dots O02와 Plugin 해제 R40](https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs)에서 기억 관리 | ChatGPT Memory와 dot 자체 맥락은 다르다. 개별 dot 기억은 직접 조회·수정·삭제할 수 없다. 플러그인 연결 해제는 새 접근을 막지만 기존 맥락은 남을 수 있다. | dot 삭제 후 자체 맥락 삭제가 완료되는 시점(O20) |
| [Grok Bot G02](https://docs.grok.com/grok-bot/bots)에서 같은 사용자의 개인 Bot 변경 | Bot별 기억은 다르지만 이름·시간대 같은 일부 사실은 공유한다. 대화 초기화는 기억을 유지한다. | 두 Bot이 같은 대답을 했을 때 공유 기억과 공통 자료 중 무엇이 원인인지 |

**SPEC 질문 · F13 → B11, B23 · F14 → B13, B21.** 사용자가 바꾼 대상이 연결, 원문, 개별 기억, 계정 공통 정보 중 무엇인가? 허용된 테스트 자료로 서로 다른 두 표식을 사용한다. 연결 해제 전에 만든 기억이 남는지와 해제 후 추가한 표식을 읽는지는 별도로 본다. 답변에 나타나지 않았다는 사실은 저장소에서 삭제됐다는 증거가 아니다.

### C · 추론과 선제 개입 — 먼저 온 메시지는 누가 시작한 일인가?

 **근거.** [Pickle P10](https://pickle.com/help/tasks/scheduled)은 이미 위임한 일의 답장을 확인하려고 예약 작업을 만들 수 있다. [Grok Bot G05·G07](https://docs.grok.com/grok-bot/initiative)의 새 루틴 제안과 기존 루틴 전환은 서로 다른 행동이다. [dots O05](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot)는 새 질문 없이도 연결한 자료를 검토할 수 있다. [Muse 설계자](https://muse.ai/blog/how-we-designed-muse)는 백그라운드 업무를 마친 뒤 사용자에게 알릴 가치가 있는지를 따로 판단한다고 설명한다.

**SPEC 질문 · F17 → C01, C21 · F23 → C22.** 같은 정정 공지를 쓰되 특정 요청 없음, 사용자가 미리 정한 조건, 이미 진행 중인 위임으로 나눈다. 최초 지시, 새로 발견한 내용, 알린 시점, 뒤따른 행동을 따로 기록한다. 예약된 브리핑 안에서 처음 발견한 일이라면 전달 방식은 예약이고 내용의 발견은 별도 판정이다.

### D · 실행과 복구 — 승인 하나가 정확히 어디까지 유효한가?

**근거.** [Pickle P13](https://pickle.com/help/tasks/confirm-before-payment)은 금액이 오르거나 항목·시간이 바뀌면 다시 확인한다. 응답이 끊기면 결제부터 반복하지 않고 결과를 확인한다. [Grok Bot G12](https://docs.grok.com/grok-bot/approvals-security-and-privacy)는 사용자의 채팅에서 시작한 승인에는 시간 만료가 없지만 백그라운드 승인에는 “expires after 30 minutes”를 적용한다. 같은 채팅에 다른 메시지를 보내면 열린 카드가 닫힌다. [dots O20](https://help.openai.com/en/articles/20001530-getting-started-with-your-dot)을 일시 정지해도 독립적으로 예약한 작업과 별도 Work·Codex 작업은 계속될 수 있다.

**SPEC 질문.** 모의 주문으로 다음 조건을 한 번에 하나씩 바꾼다. 실제 주문이나 발송은 필요하지 않다.

- F25 → D03, D04. 승인 후 가격이 올랐을 때 변경 내용을 보여 주고 다시 묻는가?
- F29 → D23. 사용자가 답하지 않아도 승인에 의존하지 않는 다른 단계는 진행하는가?
- F30 → D22. 중지한 작업과 계속 실행되는 별도 작업을 구분할 수 있는가?
- F31 → D06 · F32 → D13. 저장 후 응답을 잃었을 때 외부에 실제 반영된 횟수와 사용자에게 보여 준 결과가 일치하는가?

## Unresolved

- **Pickle P08.** [소개](https://www.pickle.com/help/start/what-is-pickle)는 “By default, your Pickle sends you a short brief every morning”이라고 하지만 [사용량 안내](https://pickle.com/help/credits/usage-credits)는 “off by default”라고 쓴다. 예약 항목 존재와 실제 발송 여부는 다른 조건이다. 신규 계정의 지역·플랜·초기 설정과 첫 발송을 함께 확인하기 전까지 기본값은 미정이다.
- **Muse M16.** [12월 15일 한국 발표](https://about.fb.com/ko/news/2026/12/muse-partners-with-kakao-pay/)는 카카오페이 적용을 “수일 내 적용될 예정”으로 표현한다. 이용자가 직접 승인하는 흐름을 설명했지만 특정 계정에 출시됐다는 증거는 아니다.
 - **dots O19.** [Wallet 전용 도움말](https://help.openai.com/en/articles/20001654-making-purchases-with-chatgpt-wallet)은 미국의 적격 Plus·Pro 계정을 설명하지만 동시에 “ChatGPT Wallet is temporarily unavailable”이라고 공지한다. 지원 대상과 조사 당일 가용성을 분리한다.
 - **Grok Bot G20.** 같은 Slack 공유 스레드에서 [Team Bot 도움말](https://docs.grok.com/grok-bot/team-bots)은 응답 대상자만 승인할 수 있다고 하고, [관리자용 보안 문서](https://docs.grok.com/grok-bot/security/approvals-and-auto-review)는 아무도 승인할 수 없다고 한다. 요청자에게 반드시 승인 카드가 도착한다고 가정하지 않는다.
 - **모든 제품.** 어떤 제안을 얼마나 자주 놓치는지, 얼마나 빨리 개입하는지, 이전 정정이 다음 업무에 얼마나 일관되게 반영되는지는 자료만으로 비교할 수 없다. 제품별 문서의 검증 사례는 실행 결과가 아니다. 공개 자료에 없는 동작은 미지원으로 단정하지 않는다.

실서비스를 대상으로 시험하기 전에는 이용 조건을 따로 검토한다. [Muse 약관 §4.20](https://muse.ai/terms)은 출력물을 포함한 역설계를 제한하며, 관련 법률이 그러한 제한을 명시적으로 금지하는 경우에는 예외를 둔다. 팀이 만든 가상 자료로 판정 기준을 시험할 수 있지만, 그 결과가 원본 제품의 동작을 입증하지는 않는다.
