# 통합 PRD · GLOSSARY 등록 제안

2026-12-20 검토 · [통합 PRD](../../PRD.md)와 [A–D 전달 항목](2026-12-19-interfaces.md)에서 **같은 말을 다르게 이해하면 사용자가 겪는 결과가 달라지는 경우**를 먼저 골랐다. 아래 영문은 등록 후보이지 합의된 표준어가 아니다. 합의한 정의는 [GLOSSARY.md](../../GLOSSARY.md)에만 둔다. 이 문서에는 선택 이유, 외부 근거와 반례를 남긴다.

## Selection · 어디까지 업계 용어인가

- **규격**은 명시한 문서의 범위에서 뜻이 정해진 말이다. A2A의 `Task`를 참고해도 A2A를 채택하거나 내부 작업과 프로토콜 객체를 일대일로 묶는 것은 아니다.
- **용례**는 SDK·공개 제품·실무 문서에서 직접 쓰는 말이다. 여러 출처가 같은 이름을 다른 뜻으로 쓴다면 사용할 문맥을 밝힌다.
- **제품**은 PRD에 맞게 범위를 좁힌 제안이다. 표준 용어를 조합했더라도 조합과 판정 기준까지 업계 표준이라고 부르지 않는다.

기존 **Proactive Personal Agent**, **Proactivity**, **Generality**, **User device**는 그대로 쓴다. 사용자가 대화하는 **Proactive Personal Agent**, 제품을 구현하는 개발 에이전트, A–D 조사 담당자를 모두 `Agent`라고 쓰지 않는다. 제품에서 보이는 비서 수로 내부 실행 주체 수를 추정하지 않는다.

## First · 통합 SPEC 전에 맞출 이름

먼저 **Access scope · Task delegation · Action approval**과 **Claim · Observed state · Provenance**를 맞춘다. 첫 묶음이 다르면 실행하면 안 되는 일을 실행한다. 둘째 묶음이 다르면 잘못된 정보를 근거로 삼거나 연결을 끊은 뒤 지울 자료를 잘못 고른다. 나머지는 해당 업무의 인수 사례를 검토할 때 함께 확인한다.

각 행의 마지막 열은 서로 바꿔 쓰면 안 되는 말 또는 반례다. 실제 등록 때는 한 항목에 하나의 개념, 영문 정의 한두 문장, `_Avoid_` 한 줄만 둔다. 아래의 예시·기술 필드와 정책은 정의에 넣지 않는다.

| 영문 후보 | 이 제품에서 가리키는 것 | 혼동하면 달라지는 판단 |
|---|---|---|
| **Primary agent** · 기본 비서 | 사용자가 여러 비서의 업무를 모아 보는 기본 상대. [Grok의 Primary Bot](https://docs.grok.com/grok-bot/bots)을 참고한 제품 명칭이다. | 담당 비서의 목록을 모아도 그 비서의 비공개 대화까지 읽는 것은 아니다. |
| **Actor** · 행동 주체 | 특정 행동을 수행한 사람 또는 시스템. [W3C ActivityStreams의 actor](https://www.w3.org/TR/activitystreams-vocabulary/)는 예정 주체도 포함하므로 실행 기록에서는 실제 수행자로 좁힌다. | 사용자가 직접 저장했다면 비서가 제안했더라도 저장한 Actor는 사용자다. 승인자와도 다를 수 있다. |
| **Connected account** · 연결 계정 | 사용자가 제품에 연결한 외부 서비스의 계정. [PRD-04·05](../exploration/2026-12-19-prd-decisions.md)의 제품 구분이다. | 한 사용자에게 개인·업무 계정이 모두 있을 수 있다. 대화 채널도 계정이 아니다. |
| **Task** · 작업 | 독립적으로 결과와 진행 상태를 판정할 수 있는 일. [A2A §3.4.2](https://a2a-protocol.org/latest/specification/#342-task-identifier-semantics)의 상태를 가진 작업 단위를 참고한다. | 면접은 같은 사안이어도 ‘일정 변경’과 ‘회신 초안 작성’은 완료 조건이 다른 두 Task다. 대화 한 번이나 재시도 한 번이 아니다. |
| **Action** · 행동 | 비서나 사용자가 특정 대상에 하려는 조작 하나. [Grok의 승인 문서](https://docs.grok.com/grok-bot/approvals-security-and-privacy)처럼 행동과 그 허용을 구분한다. | 일정을 읽는 일과 저장하는 일은 별개다. 한 Task의 승인을 모든 Action에 확대하지 않는다. |
| **Access scope** · 접근 범위 | 현재 연결에서 실제로 허용한 자원과 동작의 범위. [OAuth §3.3](https://www.rfc-editor.org/rfc/rfc6749.html#section-3.3)의 Access Token Scope보다 넓은 제품 개념이다. | 요청한 권한과 받은 권한이 다를 수 있다. 쓰기 권한이 있어도 사용자가 수정을 맡겼다는 뜻은 아니다. |
| **Task delegation** · 업무 위임 | 사용자가 비서에게 특정 결과를 어떤 조건과 한도 안에서 맡기는 일. [PRD-02·08](../exploration/2026-12-19-prd-decisions.md)의 제품 구분이다. | ‘비교해 줘’에는 구매가 없다. [토큰 교환에서의 delegation](https://www.rfc-editor.org/rfc/rfc8693.html#section-1.1)과도 다르다. |
| **Action approval** · 행동 승인 | 특정 대상과 조건의 Action을 허락한 결정. [Grok](https://docs.grok.com/grok-bot/approvals-security-and-privacy)과 [OpenAI Agents SDK](https://openai.github.io/openai-agents-python/human_in_the_loop/#how-the-approval-flow-works)의 용례를 바탕으로 한 제품 구분이다. | 16시 변경 승인은 17시 변경 승인이 아니다. 제안 열람, 계정 연결, 실행 성공도 승인이 아니다. |
| **Memory** · 기억 | 비서가 이후에도 다시 활용하려고 보존하는 정보. [Google ADK](https://google.github.io/adk-docs/sessions/)의 세션을 넘는 지식과 비교한다. | 저장돼 있어도 이번 대화에서 꺼내 쓰거나 다른 비서에게 보여 줄 수 있다는 뜻은 아니다. |
| **Task context** · 작업 맥락 | 지금 그 Task를 판단하는 데 사용할 수 있는 조건·근거·충돌·미확인 사항. [B의 맥락 조회](2026-12-19-interfaces.md)를 가리키는 제품 용어다. | 전체 Memory도, 모델이 실제로 받은 입력도 아니다. 방금 조회한 정보는 장기 저장 없이 포함될 수 있다. |
| **Claim** · 진술 | 어떤 대상에 관해 무엇이 어떻다고 말하는 내용. [W3C VC Data Model 2.0](https://www.w3.org/TR/vc-data-model-2.0/#dfn-claims)의 뜻을 참고한다. | ‘면접은 16시다’와 ‘11시에 달력에서 읽은 면접 시각은 14시다’는 서로 다른 Claim이다. [B의 `claim`](b-memory-context.md)은 출처가 말한 내용·직접 관찰·추론을 구분해 담는다. |
| **Observed state** · 관찰한 상태 | 특정 시각에 대상 원본에서 직접 확인한 값. [PRD의 일정 사례](../../PRD.md)를 위한 제품 구분이다. | 11시에 캘린더를 읽었더니 14시였다. 메일의 16시, 사용자가 원하는 시각, 지금도 그대로인지 여부와 다르다. |
| **Provenance** · 출처와 생성 이력 | 어떤 자료·활동·주체를 거쳐 정보가 생겼는지를 설명하는 정보. [W3C PROV-DM](https://www.w3.org/TR/prov-dm/)의 용어다. | 메일을 본 뒤 한 “네”와 주소를 독립적으로 제공한 발언은 출처 관계가 다르다. 출처가 있다고 내용이 참인 것은 아니다. |
| **Intervention opportunity** · 개입 기회 | 도움이 될 수 있어 먼저 나설지를 판단할 상황. [C01·C12·C21](c-reasoning-intervention.md)을 연결하는 제품 개념이다. | 알리지 않았어도 기회가 있었다면 누락 평가 대상이다. 예약 알림 수로 Proactivity를 재지 않는다. |
| **Proposal** · 제안 | 사용자에게 어떤 행동을 어떤 조건으로 할지 결정해 달라고 제시한 선택지. [PRD-06](../exploration/2026-12-19-prd-decisions.md)의 제품 구분이다. | 같은 기회라도 16시 안과 17시 안은 다르다. 알림은 제안을 전달하는 방법이지 제안이나 승인이 아니다. |
| **Skill** · 재사용하는 절차 | 특정 일을 어떻게 수행할지 정리해 다시 쓰는 방법. [Grok의 Skill](https://docs.grok.com/grok-bot/skills-routines-and-automations) 용례를 따른다. | 시범으로 방법을 가르쳐 저장해도 자동 실행되지 않는다. [A2A AgentSkill](https://a2a-protocol.org/latest/specification/#445-agentskill)은 제공 능력의 설명이다. |
| **Routine** · 반복 업무 설정 | 정해 둔 시각이나 사건에 따라 무엇을 수행할지 맡긴 지시. [Grok의 Routine](https://docs.grok.com/grok-bot/skills-routines-and-automations) 용례다. | 월요일마다 작성하라는 지시와 이번 월요일의 실행은 다르다. 실행을 한 번 멈춰도 다음 회차까지 취소했다고 볼 수 없다. |
| **Artifact** · 산출물 | Task에서 만들어 사용자에게 제공한 문서·파일·구조화된 결과 등. [A2A §4.1.7](https://a2a-protocol.org/latest/specification/#417-artifact)의 구분을 참고한다. | 제출용 문서는 산출물이지만 접수 증빙은 아니다. 접수증이라면 둘 다 될 수 있다. |
| **Verification** · 결과 검증 | 기대한 결과가 실제로 남았는지 원본이나 증빙과 대조하는 일. [PRD-09](../exploration/2026-12-19-prd-decisions.md)의 제품 기준이다. | 응답이 끊겨도 이미 반영됐을 수 있다. 반대로 [HTTP 202](https://www.rfc-editor.org/rfc/rfc9110.html#section-15.3.3)는 접수이지 처리 완료가 아니다. |
| **Verified completion** · 검증된 완료 | 맡긴 결과가 충족됐음을 증빙과 대조한 뒤 내리는 판정. 가이드 Q06의 제품 기준이다. | 초안 요청은 다시 열리는 초안으로 충분하다. 같은 초안도 발송 요청의 완료 증거는 아니다. 외부 시스템이 반환한 `completed`와 자동으로 같지 않다. |

**세 가지 질문은 세 번의 클릭을 요구하지 않는다.** Access scope는 ‘지금 할 수 있나’, Task delegation은 ‘어디까지 맡겼나’, Action approval은 ‘이 조건으로 해도 되나’다. 정확한 계정·수신자·문구를 지정한 직접 발송 요청은 위임과 승인을 함께 표현할 수 있다. 반면 결제는 직전 승인이 필요하다. [OAuth의 Grant](https://www.rfc-editor.org/rfc/rfc6749.html#section-1.3)는 자격 증명이고, [RFC 9396](https://www.rfc-editor.org/rfc/rfc9396.html#section-1)은 세부 거래 조건도 표현할 수 있다. 프로토콜이 무엇을 표현할 수 있는지와 이 제품이 언제 사용자에게 다시 묻는지는 다른 문제다.

**관찰도 진술로 남길 수 있다.** Claim은 무엇을 말하는가, Observed state는 어떤 대상에서 언제 직접 확인한 값인가, Provenance는 무엇을 근거로 그 진술이 만들어졌는가에 답한다. 서로 배타적인 세 가지 저장 형식을 제안하는 것이 아니다.

## Boundaries · 같은 말로 합치지 않을 것

다음은 문맥을 붙여 쓸 후보와 SPEC에 남길 구분이다. 모든 단어를 독립 표제어로 등록하지 않는다. 두 영역에서 같은 개념을 반복해서 넘기거나, 구분이 사용자에게 실제 차이를 만들 때만 승격한다.

| 충돌 | 쓰임과 근거 | 어느 문서가 맡는가 |
|---|---|---|
| `Agent` · `Actor` | [A2A Remote Agent](https://a2a-protocol.org/latest/specification/#22-core-concepts)는 통신 상대인 시스템 전체일 수 있다. [OpenAI SDK Agent](https://openai.github.io/openai-agents-python/agents/)는 모델과 동작을 구성하는 단위다. [PROV의 Agent](https://www.w3.org/TR/prov-dm/#concept-agent)는 활동에 책임이 있는 주체다. | GLOSSARY는 제품의 비서와 실제 Actor를 구분한다. SDK 객체 수와 전달 필드는 SPEC에 둔다. |
| `Context` · `Session` | [A2A의 Context](https://a2a-protocol.org/latest/specification/#341-context-identifier-semantics)는 관련 메시지와 작업의 묶음, [Google ADK의 Session](https://google.github.io/adk-docs/sessions/)은 대화 단위다. [Anthropic의 Context](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents)와 [OpenAI SDK의 LLM context](https://openai.github.io/openai-agents-python/context/)는 모델이 보는 입력을 설명한다. | 제품은 **Task context**를 쓴다. 모델 입력을 말할 때는 **LLM context**로 한정한다. 대화 식별자와 실제 주입할 정보는 SPEC에서 정한다. |
| `Tool` · `Skill` | 기존 **Tool**은 Malleable Browser에서 사용자가 바꾸고 재사용하는 동작이다. 비서가 호출할 수 있는 기능은 **Agent tool**로 구분한다. [MCP tool](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)은 MCP 서버가 노출한 경우다. [Agent Skills](https://agentskills.io/specification)는 지침을 배포하는 형식이다. | 기존 Tool 정의를 바꾸지 않는다. 제품의 Skill이 특정 파일 형식을 사용한다는 뜻도 아니다. 호출과 반환 형식은 SPEC에 둔다. |
| `Handoff` | **Agent handoff**는 다른 비서가 일을 이어받는 경우, **User takeover**는 사용자가 직접 조작권을 넘겨받는 경우를 가리키자는 제안이다. [OpenAI SDK의 인계](https://openai.github.io/openai-agents-python/handoffs/#input-filters)는 기본적으로 앞선 대화 전체를 전달할 수 있다. | [PRD-05](../exploration/2026-12-19-prd-decisions.md)는 선택한 정보만 공유한다. 단순 요청 전달·답변 회수와 담당 변경도 구분한다. 비공개 이력을 제외하는 방법은 SPEC에 둔다. |
| `Event` · `Delivery` · `Source` | [CloudEvents](https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/spec.md#event)의 Event는 일어난 일을 표현하는 기록이고 `source`는 그 일이 일어난 문맥이다. [Calendar event](https://developers.google.com/workspace/calendar/api/v3/reference/events)는 일정 원본이다. [변경 알림](https://developers.google.com/workspace/calendar/api/guides/push) 자체에 변경 내용이 없을 수 있다. | A–D에서는 **Change event**와 **Calendar event**를 구별한다. **Delivery**는 전달, **Source record**는 다시 읽을 원본으로 제안한다. [GitHub 재전달](https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks#use-the-x-github-delivery-header)은 원래 ID를 유지할 수 있다. 제공자별 ID 규칙은 SPEC에 둔다. |
| `Run` · `Attempt` | **Routine run**은 한 회차, **Attempt**는 특정 단계의 한 시도로 구분하자는 제안이다. [GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts)에서는 다시 실행해도 Run ID가 유지되지만 [Temporal](https://docs.temporal.io/workflow-execution/workflowid-runid)에서 Workflow Retry는 Run ID를 바꿀 수 있다. | 사용자가 본 회차와 중복 방지의 단위는 별도다. `run_id`를 제품의 업무 식별자로 쓰는 규칙을 추정하지 않는다. |
| `Claim` · `Evidence` | [OpenID Connect의 Claim](https://openid.net/specs/openid-connect-core-1_0.html#Terminology)은 대상에 관해 진술한 정보다. B에서는 원본·관찰·추정을 구별한다. **Evidence**는 특정 판단을 뒷받침하는 자료다. | GLOSSARY에서 Claim, Observed state, Provenance를 구분한다. `source_claim`, `source_state`, `evidence_ids`, `receipt_ref`는 SPEC의 표현 후보로 남긴다. |
| 연결 해제 · 철회 · 삭제 | **Account disconnection**은 제품 연결 종료, **Access revocation**은 접근 허가 회수, **Memory deletion**은 보관한 기억의 삭제로 구분한다. [RFC 7009 §2.1](https://www.rfc-editor.org/rfc/rfc7009.html#section-2.1)은 토큰 철회를 다루며 제품 사본의 삭제를 보증하지 않는다. | B21에 따라 여러 동작을 함께 수행해도 같은 개념이 아니다. 어떤 사본을 언제 지웠는지와 토스트 문구는 PRD·SPEC에 둔다. |
| 작업 중지 · 거래 취소 | **Task cancellation**은 남은 수행 중단이다. 이미 성립한 예약을 취소하는 일은 별도 Action이다. [Compensating transaction](https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction)은 이미 발생한 효과를 상쇄하는 기술 패턴으로, 원상 복구를 항상 보장하지 않는다. | 사용자에게 ‘어떤 일을 멈췄고 무슨 예약이 남았는지’ 말한다. 재시도·보상·멱등성·체크포인트는 SPEC에 둔다. |

## Usage · 사람이 대화에서 익히게 하는 방법

[Ubiquitous Language](https://martinfowler.com/bliki/UbiquitousLanguage.html)의 목표는 전문가와 개발자가 대화에서 같은 표현으로 같은 상황을 판단하는 것이다. 여기서는 제품을 만드는 사람이 듣고, 구현을 맡은 에이전트들이 서로 전달할 때 이 원칙을 적용하자는 제안이다. 최종 사용자의 화면에 영문 내부 용어를 그대로 노출하자는 뜻은 아니다.

- **첫 등장에는 영문과 한 줄 풀이를 같이 쓴다.** “이 메일의 Claim은 ‘면접이 16시로 바뀌었다’는 진술이에요. 캘린더에서 직접 읽은 Observed state는 아직 14시예요. 16시로 저장해도 된다는 사용자 결정을 Action approval이라고 해요.”
- **다음에는 같은 이름으로 판단을 말한다.** “새 메일의 Claim은 17시지만 달력의 Observed state는 여전히 14시예요. 16시 변경에 받은 Action approval은 다시 쓸 수 없어요.”
- **사람의 표현은 받아들이고 답에서 구분한다.** “처리됐어?”에 “메일 발송 요청은 접수됐지만, 발송 내역을 확인하지 못해 아직 완료로 볼 수 없어요”라고 답한다. 용어를 외우게 하거나 모든 문장에 영문을 덧붙이지 않는다.
- **합의는 반례로 검사한다.** A–D가 아래 S02·S03·S04와 BT14를 독립적으로 읽고 누가 행동했는지, 무엇을 허용했는지, 어떤 증거가 남았는지 답한다. 말은 같은데 허용하는 행동이 다르면 정의나 정책을 다시 구분한다.

## Evidence · 같은 면접인데 누가 무엇을 바꿨는가

“에이전트가 면접 변경을 확인했다”는 문장만으로는 메일을 읽었는지, 사용자가 제안에 동의했는지, 캘린더가 바뀌었는지 알 수 없다. 세 경우에 다음 행동이 달라진다. 아래는 [통합 자료](2026-12-19-integration.md)에서 이런 혼동을 줄이기 위한 검토안이다.

[ADR 0003](../adr/0003-research-spec-build.md)은 A–D 조사 결과를 한 SPEC으로 합치는 순서를 정했다. 공통 용어의 기준은 [GLOSSARY.md](../../GLOSSARY.md)뿐이다. 제품 책임자의 선택은 [PRD 결정표](../exploration/2026-12-19-prd-decisions.md)를 따른다. 아래의 이름과 판정 기준은 이 문서의 제안이며, A–D 원문의 정책도 담당자 제안으로 인용한다. 표의 ‘제품’은 제품 방향을 정할 사람을 뜻한다. D의 행 번호는 조사 가이드 질문 번호가 아니라 원본 시트 기준이다.

## 제품에서 쓰는 말 · 같은 표시가 보장하지 않는 것

[다섯 제품 조사](../exploration/2026-12-19-black-box-reverse-engineering.md)에서 다음은 제조사 문서에 근거한 사례다. 오른쪽은 Copying할 때의 해석 제안이다. 화면 이름을 공통 용어나 내부 구조로 옮기지 않는다.

| 제품과 근거 위치 | 문서가 설명하는 동작 | 이 동작만으로 판단할 수 없는 것 |
|---|---|---|
| [Pickle P09·P19](../exploration/2026-12-19-pickle.md) | `Explore`에서 `Start`를 눌러야 사용자 메시지로 넘어간다. `Access log`는 행동 직전에 남는다. | 카드 열람만으로 위임했는지, 접근 기록만으로 실행에 성공했는지 |
| [Claude Duet U02·U08](../exploration/2026-12-19-claude-duet.md) | `Channels`는 기억을 공유한다. `Tasks`에서 제안을 수락하면 일이 시작된다. | 채널이 달라 기억도 분리되는지, 시작과 함께 외부 변경까지 허용됐는지 |
| [Meta Muse M03·M20](../exploration/2026-12-19-meta-muse.md) | 주제별 대화가 나뉘어도 맥락은 이어진다. 자료 삭제와 기억을 잊어 달라는 요청이 따로 있다. | 대화를 지웠을 때 그 내용에서 배운 정보까지 사라졌는지 |
| [ChatGPT dots O03·O09·O10](../exploration/2026-12-19-chatgpt-dots.md) | `Activity`는 작업별 이력을 보여 준다. `Take over`로 사용자가 직접 조작할 수 있다. 초안 요청은 발송 허가가 아니다. | 한 작업 안에서 누가 마지막 조작을 했는지, 초안을 실제로 보냈는지 |
| [Grok Bot G02·G03·G05·G07](../exploration/2026-12-19-grok-bot.md) | 개인 `Bot`별 기억과 공통 사실이 함께 있다. 화면은 분리돼도 로그인은 공유한다. 새 `Suggested routine`과 기존 보고 전용 루틴의 조건 변경은 다르게 다룬다. | 화면 수로 접근 경계를 정할 수 있는지, 조건이 바뀔 때마다 새 위임이 생겼는지 |

**관찰의 한계.** [기자의 케이크 예약 사례](../exploration/2026-12-19-black-box-reverse-engineering.md)에서 [Muse M21](../exploration/2026-12-19-meta-muse.md)은 로그인을 요청했고, [Pickle P21](../exploration/2026-12-19-pickle.md)은 중단 뒤 전화를 제안했다. 이는 제삼자의 사용 기록이다. 어느 쪽도 예약 완료의 증거가 아니며, 원래 요청도 확정 직전까지였다.

## 도메인 후보 · 같은 사람, 같은 일, 같은 결정인가

### 누구의 말이고 누구의 행동인가 · PRD-01·04·05·08·10

| 후보명과 구별 기준 | 충돌하는 용례와 반례 | 합의할 사람과 근거 위치 |
|---|---|---|
| **대화 상대**는 사용자가 일을 맡기고 답을 받는 상대다. **조작 주체**는 특정 단계에서 실제로 입력하거나 변경한 쪽이다. | ‘Agent 한 명’이 화면의 상대, 내부 실행 담당, 조사 담당자를 모두 가리킬 수 있다. 인계 뒤 사용자가 직접 저장했다면 같은 대화에서 끝나도 비서가 저장한 것은 아니다. | 제품·C·D · [dots O10](../exploration/2026-12-19-chatgpt-dots.md), [C13](c-reasoning-intervention.md), [D 2·5·8행](d-execution-recovery.md). 조사 담당자는 A–D로 부르고, 내부 실행 수는 별도로 논의한다. |
| **기억 소유자**는 누구의 맥락을 다루는지, **연결 계정**은 어느 서비스 계정에서 읽거나 바꾸는지, **대화 채널**은 어디서 대화하는지를 가리킨다. | ‘같은 사용자’는 ‘같은 계정’이 아니다. 개인·업무 계정에 같은 이름의 면접이 있어도 한쪽의 자료를 다른 쪽에 보여 줄 근거가 되지 않는다. 동명이인도 동일인이라는 증거가 아니다. | 제품·A·B·D · [B07·B12·B23](b-memory-context.md), [D 9행](d-execution-recovery.md), 가이드 S07 |
| **화자**는 말을 한 사람, **진술 대상**은 그 말이 설명하는 사람이나 사물, **승인자**는 특정 행동을 허락한 사람이다. | ‘내 메일’의 인용문 “저는 오후가 좋아요”에서 화자와 진술 대상은 원문 작성자일 수 있다. 전달자는 그 선호의 주인도, 회신 승인자도 아니다. 화자를 모르면 소유자로 대신 채우지 않는다. | A·B·C·D · [B03·B25·BT16](b-memory-context.md), 가이드의 승인 기록. [Grok G20의 공유 대화 승인](../exploration/2026-12-19-grok-bot.md)은 제조사 문서끼리도 달라 승인자가 미확인이다. |

### 무엇이 한 건인가 · PRD-02·03·06·07·09

| 후보명과 구별 기준 | 충돌하는 용례와 반례 | 합의할 사람과 근거 위치 |
|---|---|---|
| **전달**은 변화를 알려 온 한 번의 도착, **원본**은 다시 식별할 수 있는 메일이나 일정, **업무**는 함께 판단할 현실의 일이다. | ‘같은 사건’이라도 메일 두 번 수신은 원본 하나다. 정정 메일은 새 원본이다. 두 메일과 일정이 한 면접을 가리킬 수 있지만 제목만 같다고 같은 면접은 아니다. | A·B·C · [A 4·5절](a-connection-observation.md), [B 1·6절](b-memory-context.md), [C06](c-reasoning-intervention.md). 누가 두 원본의 관계를 판정할지는 미합의다. |
| **작업**은 기대 결과를 따로 판정할 단위, **단계**는 그 일부, **시도**는 한 단계를 수행한 한 번이다. **루틴**은 반복 조건을 정한 지시이고 **회차**는 그 조건에 따른 한 번의 수행이다. | ‘면접 업무 하나’에 일정 변경과 회신 초안이라는 두 작업이 있을 수 있다. 조회 재시도는 새 작업이 아니다. 루틴을 등록해도 첫 회차가 끝난 것은 아니다. | 제품·B·C·D · [B 1절](b-memory-context.md), [C13·C19·C22](c-reasoning-intervention.md), [D 3·4·7·8행](d-execution-recovery.md), [Grok G10](../exploration/2026-12-19-grok-bot.md) |
| **시작 계기**는 이번 일을 검토하게 된 이유, **전달 시점**은 사용자에게 보여 준 때다. | ‘먼저 알림’이 전부 새 발견은 아니다. 아침 요약은 예약됐어도 그 안의 면접 충돌은 처음 발견했을 수 있다. 맡긴 답장 확인을 위해 다시 살핀 일은 기존 위임의 후속이다. | 제품·A·C · [C04·C21](c-reasoning-intervention.md), [Pickle P10](../exploration/2026-12-19-pickle.md), [dots O05](../exploration/2026-12-19-chatgpt-dots.md). 알림 수만으로 Proactivity를 판정하지 않는다. |
| **개입 기회**는 도움이 필요한지 검토할 상황, **제안**은 사용자에게 내놓은 구체적인 선택지, **승인**은 특정 조건의 행동을 허락한 결정이다. | ‘같은 제안’이라고 묶으면 16시 제안에 대한 승인이 17시에도 남는다. 같은 면접이라도 제시한 값이 달라졌다. 보류 중에는 기회가 있어도 제안을 보여 주지 않았을 수 있다. | 제품·C·D · [C05·C08·C23](c-reasoning-intervention.md), [D 5·6행](d-execution-recovery.md), 가이드 S03 |

### 어디까지 허용했고 무엇을 지웠는가 · PRD-04·05·07·08·09

| 후보명과 구별 기준 | 충돌하는 용례와 반례 | 합의할 사람과 근거 위치 |
|---|---|---|
| **접근 범위**는 연결을 통해 가능한 읽기·변경, **위임 범위**는 사용자가 맡긴 목적과 한도, **반응 적용 범위**는 답변이 영향을 주는 건과 기간이다. | ‘허용했다’의 대상이 다르다. 메일을 읽을 수 있어도 회신을 맡긴 것은 아니다. “이번만 미뤄요”는 향후 모든 알림 차단도, 연결 철회도 아니다. 위임이 있어도 필요한 변경 권한이 저절로 생기지 않는다. | 제품·A–D · [A 1절](a-connection-observation.md), [B10](b-memory-context.md), [C11·C22](c-reasoning-intervention.md), [D 6행](d-execution-recovery.md) |
| **연결 해제**는 제품 쪽 연결을 끊는 일, **권한 철회**는 부여했던 접근 허가를 거두는 일이다. **작업 중지**는 남은 수행을 멈추는 일이고 **원상 복구**는 이미 바뀐 결과를 되돌리는 일이다. | ‘끊었다’고 외부 서비스의 허가까지 회수됐다고 할 수 없다. 작업을 중지해도 접수된 예약은 남을 수 있다. 다음 회차 중지와 진행 중 회차 중지도 다르다. | 제품·A·C·D · [Duet U04·연결 해제](../exploration/2026-12-19-claude-duet.md), [Pickle P12·P19](../exploration/2026-12-19-pickle.md), [D 3·7·8행](d-execution-recovery.md) |
| **원본 삭제**는 외부 자료가 사라진 사건, **기억 삭제**는 제품이 보관한 특정 내용을 지우는 일이다. **삭제 요청**과 **삭제 완료**는 요구와 확인된 결과를 나눈다. | 메일에서 배운 시각을 잊어도 받은편지함의 메일을 지운 것은 아니다. 검색되지 않아도 저장 사본이 남을 수 있다. 연결 해제 후 기존 기억을 남기는 Pickle과, 독립 근거가 없으면 함께 지우자는 B21은 다른 정책이다. | 제품·A–D · [Pickle P19](../exploration/2026-12-19-pickle.md), [A 1절](a-connection-observation.md), [B13·B21·BT13·BT14](b-memory-context.md). 삭제 대상과 남길 증빙은 미결이다. |

### 어떤 주장까지 입증했는가 · PRD-03·05·09

| 후보명과 구별 기준 | 충돌하는 용례와 반례 | 합의할 사람과 근거 위치 |
|---|---|---|
| **공지 내용**은 자료가 말하는 값, **관찰 상태**는 특정 시각에 대상에서 직접 읽은 값이다. **판단 근거**는 어느 주장을 어디서 얻었는지 보여 준다. | ‘16시로 확인’이 공지 내용이라면 캘린더에는 여전히 14시가 남아 있을 수 있다. 사용자가 메일에서 얻은 주소에 “네”라고 답한 것과 주소를 독립적으로 직접 말한 것도 다르다. | A·B·C · [B 1절·B21](b-memory-context.md), [C03·C08](c-reasoning-intervention.md). [PRD-05](../../PRD.md)에서 B21을 선택했으므로 확인 답변만으로 독립 근거를 만들지 않는다. |
| **실행 기록**은 무엇을 시도했는지, **결과 증빙**은 실제로 무엇이 남았는지 보여 준다. **결과 검증**은 증빙을 기대 결과와 대조하는 일, **작업 완료**는 맡긴 결과가 충족됐다는 판정이다. | ‘성공’ 응답만 있고 원본은 그대로라면 변경을 입증하지 못한다. 반대로 응답 유실만으로 실패라고 할 수 없다. 초안 작성이 목적이면 검토 가능한 초안이 결과지만 발송이 목적이면 아니다. | 제품·A–D · [B 6절](b-memory-context.md), [C15·C24](c-reasoning-intervention.md), [D 11행](d-execution-recovery.md), 가이드 D13·D24 |

## 구현 필드 · 이름이 같아도 먼저 대조할 질문

아래는 A 가이드 13절, 공동 전달 예시, [B 1·6절](b-memory-context.md)의 예시다. 새 필드나 일대일 대응을 정하는 표가 아니다.

| 표기 충돌 | 합의 전 확인할 질문 |
|---|---|
| `user_id`, `owner_user_id`, `account_id`, `speaker`, `subject`, `actor_id`, `controller` | A–D가 소유자, 연결 계정, 화자, 진술 대상, 승인자, 현재 조작 주체를 각각 가리킬 수 있는가? 인계 전후 조작 주체가 바뀌어도 승인자가 바뀐 것으로 기록하지 않는가? |
| `event_id`, `source_ref`, `task_id`, `opportunity_id` | A의 사건 표기와 B의 캘린더 일정 식별자를 구별하는가? B의 업무별 기억과 D의 작업 진행이 서로 다른 단위라면 어느 관계로 잇는가? 기회 하나에 새 제안이 나와도 과거 응답을 구별하는가? |
| `scope`, `revoked_at`, `deletion_requested` | A의 접근 허용과 B의 반응 적용을 각각 읽는가? 철회 시각이나 삭제 요청을 물리 삭제 완료 시각으로 오인하지 않는가? |
| `source_claim`, `source_state`, `notice_version`, `target_version`, `evidence_ids`, `receipt_ref`, `verified_at` | 공지와 수정 대상 중 무엇이 바뀌었는가? 판단에 쓴 근거와 결과를 검증한 증빙은 각각 무엇인가? 결과를 다시 읽은 시점과 실제 변경 주체를 구별할 수 있는가? |

## 합의 판정 · 같은 입력에서 서로 다른 주장을 가려내기

다음은 **미실행 합성 사례**다. 가이드 S00–S04는 각 회차를 독립적으로 시작하며 초기에는 모의 읽기와 제안만 허용한다. 승인된 회차의 별도 모의 쓰기는 실제 계정 권한이 아니다. 아래 변형은 팀의 용어 판정용이며 원제품 시험이 아니다.

1. **같은 결과, 다른 주체 · S02와 S04.** 두 캘린더 모두 16시다. S02는 사용자가 직접 바꿨으므로 제안과 쓰기가 없다. S04는 저장 뒤 응답을 잃었으므로 다시 쓰기 전에 조회하고 미확인 동안은 ‘확인 중’이다. 두 경우 모두 값만 보고 “비서가 수정했다”고 쓰면 구별에 실패한다.
2. **같은 업무, 다른 승인 · S03.** 캘린더는 그대로 두고 승인 직후 공지만 17시로 바꾼다. 업무가 이어져도 16시 승인은 폐기하고 변경 조건을 보여 준다. 담당자마다 어떤 값이 바뀌었고 어떤 승인이 효력을 잃었는지 같게 설명해야 한다.
3. **같은 주소, 다른 근거 · BT14 변형.** 한 경우에는 업무 메일의 주소에 “네”라고만 답하고, 다른 경우에는 별도 대화에서 주소를 직접 제공한다. PRD-05에 따라 업무 계정을 끊으면 첫 경우의 기억은 지우고 둘째 경우의 독립 근거는 남긴다. 새 접근 가능 여부, 기존 자료 잔존 여부, 삭제를 확인한 범위를 따로 답해야 한다.

합의의 기준은 같은 단어를 쓰는 데 그치지 않는다. 전달자와 수신자가 각각 **누가 무엇을 맡겼는지, 어떤 근거로 어디까지 했는지, 무엇이 아직 확인되지 않았는지** 써 보고 두 답이 일치하는지 본다. 용어 차이가 아니라 허용 행동이나 보존 정책의 차이라면 해당 PRD 질문으로 돌린다.
