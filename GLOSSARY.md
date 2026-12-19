---
scope: Shared product terms for Hearts
authority: This file defines the terms. PRD.md describes product behavior. Team decisions belong in docs/adr/.
decided: 2026-12-20
read_when: Before starting work in this repository, including a delegated task
---

# Hearts

The Krafton Jungle 나만무 team formed on 2026-12-11. The team is building **Hearts**, a **Proactive Personal Agent**.

## Language

**Perfect product** (완벽한 제품):
The team goal. A product that is right at three levels: the problem definition, the solution, and the UX flow through which a user gets the solution. These three levels are the quality bar. The four **Product standards** are the shape bar.
_Avoid_: finished product, polished demo, feature-complete product

**Product standards** (제품 기준):
The four conditions that set the shape of the **Perfect product**: it can be demoed live (for example a website), its overall scope is 50 times the Jungle mini project, its scope comes from **Copying**, and it competes on technical depth, not on marketability.
_Avoid_: requirements, rules

**Copying** (copying):
Rebuilding a widely known product, such as Pickle or Coupang, to set the scope of the team's own product. The team finds its difference in what the original company cannot do because it is a heavy organization.
_Avoid_: clone, benchmark

**Black box reverse engineering** (제품 역설계):
The process of recovering a product's requirements for **Copying** from public documentation and observable behavior without reading its source code. It distinguishes what the vendor documents, what users observe, and what the team infers.
_Avoid_: source code extraction, feature comparison

**Scrum meeting** (Scrum meeting):
The daily team meeting at 10:10. By 10:00, each member posts what they will do that day. In the meeting, each member explains their post further.
_Avoid_: standup, daily check-in

## Proactive Personal Agent

**Hearts** (Hearts):
The name of the **Proactive Personal Agent** that the team builds. ADR 0007 records its line. Write the name as **Hearts** in every language.
_Avoid_: Heart, HEARTS, 하츠

**Proactive Personal Agent** (선제적 개인 비서):
An agent that remembers a person's preferences and tracks unfinished work across sessions. It uses that history and the current situation to decide whether and when to offer help or act within the person's permissions before they ask.
_Avoid_: personal assistant, proactive agent, ambient agent

**Proactivity** (선제성):
The ability to recognize what help a person needs and decide when to offer it or act before the person asks.
_Avoid_: automatic execution, unsolicited notifications

**Generality** (범용성):
The range of different tasks an agent can complete with the permissions and tools it has. The range does not depend on whether the person or the agent identifies the task.
_Avoid_: unrestricted access, number of tools

**User device** (사용자 기기):
A computer or phone that a user of the product operates. A part of the product is on the **User device** only if the user installs that part there, so a web page that the server sends to a browser is not on the **User device**.
_Avoid_: execution location (실행 위치), local, client, PC

### Roles and accounts

**Primary agent** (기본 비서):
The **Proactive Personal Agent** that serves as the user's main contact and brings together work from the user's other agents. This role does not imply access to their private conversations.
_Avoid_: only agent, supervisor, system administrator

**Actor** (행동 주체):
The person or system that performed a particular **Action**. The **Actor** can differ from the person who approved it.
_Avoid_: approver, account owner, assigned agent

**Connected account** (연결 계정):
An account at an external service that the user has linked to the product. One user can link separate personal and work accounts at the same service.
_Avoid_: user, product login, conversation channel

### Work and authority

**Task** (작업):
A unit of work with its own progress and an expected result that can be assessed independently. A conversation can contain more than one **Task**.
_Avoid_: conversation, message, execution attempt

**Action** (행동):
A single operation on a specific target, such as reading a calendar entry or changing its time. A **Task** can require more than one **Action**.
_Avoid_: entire task, tool, result

**Access scope** (접근 범위):
The resources and operations that a connection currently permits for a **Connected account**. It describes what the connection allows, not what the user asked the agent to do.
_Avoid_: requested permissions, **Task delegation**, **Action approval**

**Task delegation** (업무 위임):
The user's instruction to an agent to achieve a specific result within stated limits. It does not expand the agent's **Access scope**.
_Avoid_: account access, expression of interest, blanket approval

**Action approval** (행동 승인):
Permission to perform a specific **Action** on the stated target under the agreed conditions. A change to the target or those conditions falls outside that approval.
_Avoid_: **Access scope**, viewing a **Proposal**, successful execution

### Memory and evidence

**Memory** (기억):
Information an agent retains for later use across interactions. Retention alone does not make the information available to every agent or **Task**.
_Avoid_: conversation history, model input, **Task context**

**Task context** (작업 맥락):
The conditions, evidence, conflicts, and unknowns relevant and available to an agent for a particular **Task**. It can include a fresh observation that the agent has not retained in **Memory**.
_Avoid_: all stored information, conversation ID, model input

**Claim** (진술):
A statement about a subject. A **Claim** can describe what a source says, what someone observed, or what an agent inferred without establishing that the statement is true.
_Avoid_: verified fact, instruction, approval

**Observed state** (관찰한 상태):
The value read directly from a specific target at a specific time. A **Claim** about an intended change does not establish the target's **Observed state**.
_Avoid_: desired state, proposed value, latest announcement

**Provenance** (출처와 생성 이력):
Information about the sources, activities, and people or systems that produced a **Claim** or an **Artifact**. It explains how the information arose, not whether it is correct.
_Avoid_: source link alone, confidence score, **Verification**

### Proactivity and recurring work

**Intervention opportunity** (개입 기회):
A situation in which an agent could help the user before the user asks. An opportunity can exist even if the agent misses it or decides to remain silent.
_Avoid_: notification, scheduled reminder, **Proposal**

**Proposal** (제안):
A specific course of action and its conditions that an agent presents for the user's decision. The agent can revise a **Proposal** for the same **Intervention opportunity**.
_Avoid_: delivery notification, **Task delegation**, **Action approval**

**Skill** (재사용하는 절차):
A reusable set of instructions for how to perform a **Task**. A **Skill** describes the method, not when to run it.
_Avoid_: capability listing, single tool call, **Routine**

**Routine** (반복 업무 설정):
A standing instruction that specifies what an agent is to do on a schedule or when a defined event occurs. One **Routine** can produce many separate runs.
_Avoid_: **Skill**, single run, one-time reminder

### Results

**Artifact** (산출물):
A concrete output of a **Task**, such as a draft, a file, or a report. A private draft for an **Intervention opportunity** is not an **Artifact** until the user delegates a **Task** that uses that revision.
_Avoid_: progress update, proof of execution by itself

**Verification** (결과 검증):
The act of comparing the expected result of a **Task** with evidence of the actual result, such as the **Observed state** of the target or a receipt.
_Avoid_: **Action approval**, request acceptance, success response alone

**Verified completion** (검증된 완료):
The outcome of a **Task** when **Verification** confirms that the requested result exists or the requested change took effect. A draft can satisfy a request to prepare a message but not a request to send it.
_Avoid_: request submitted, execution ended, unverified success
