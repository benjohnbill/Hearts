---
scope: Initial product intent. A frozen snapshot, not a living spec
authority: Current direction lives in docs/adr/ and the code
decided: 2026-12-20
---

# Proactive Personal Agent · Integrated technical SPEC

Find useful work before the user asks. Prepare it in private. Let the user decide what to delegate. Show what changed, what did not change, and what remains unknown. Keep the user in control when execution fails.

[Product behavior](PRD.md) · [Shared terms](GLOSSARY.md) · [Product choices](docs/exploration/2026-12-19-prd-decisions.md) · [Integration choices 1–19](docs/research/2026-12-19-integration.md) · [Acceptance cases](docs/research/2026-12-19-acceptance.md)

## Scope and status

[ADR 0002](docs/adr/0002-proactive-personal-agent.md) sets the topic. [ADR 0003](docs/adr/0003-research-spec-build.md) sets the build target for **Monday, 2026-12-21**. All product behavior, recovery paths, controls and measurement points below belong in that build. Some proof requires real accounts, elapsed time or an independent assessment. A missing result is not a pass.

The product owner selected the behavior in this snapshot. The [three boundary decisions](docs/adr/0004-product-control-boundaries.md) apply even when the first draft of an area suggests otherwise. Product choices 11–19 are initial MVP settings for review after use. [ADR 0005](docs/adr/0005-native-apps-and-implementation.md) records the native mobile decision and implementation decisions 1–5. [ADR 0006](docs/adr/0006-implementation-baseline.md) records the approved baseline for decisions 6–14. [ADR 0011](docs/adr/0011-bedrock-ergo-model-calls.md) selects Amazon Ergo 1.0 on Amazon Bedrock for server model calls. Nothing here grants access, authorizes a payment or permits a deployment.

**Copying covers the union**, not the intersection, of [Pickle](docs/exploration/2026-12-19-pickle.md), [Claude Duet](docs/exploration/2026-12-19-claude-duet.md), [Meta Muse](docs/exploration/2026-12-19-meta-muse.md), [ChatGPT dots](docs/exploration/2026-12-19-chatgpt-dots.md) and [Grok Bot](docs/exploration/2026-12-19-grok-bot.md). The [evidence review](docs/exploration/2026-12-19-black-box-reverse-engineering.md) separates vendor statements, observations and inference. F01–F34 index the behavior. They do not limit it. A permitted web booking can satisfy a reservation request. A web lookup cannot satisfy a request to make a call.

- **Proactivity:** measure unsolicited discovery separately from direct requests, accepted conditions, Routine runs and follow-up on existing work.
- **Generality:** verify distinct end results. Calendar variations, tool counts and a list of supported services do not establish it.
- **Reference environment:** require three separate clients with a Korean UI: PC web (TypeScript and React), iOS (Swift and SwiftUI) and Android (Kotlin and Jetpack Compose). Test PC web with each installed app separately. Neither mobile web nor a desktop installation replaces a required client. Use two authorized Google test accounts in Korea, one personal and one for work. Test managed Workspace policies separately.

[Planning](#implementation-planning) · [Responsibilities](#responsibilities-and-records) · [Observation](#observation) · [Memory](#memory-and-deletion) · [Decisions](#decisions-and-delivery) · [Execution](#execution-and-recovery) · [Verification](#verification) · [Feature tests](#feature-contracts) · [Runtime](#runtime-and-service-gates) · [Quality](#quality-and-proof)

The A, B, C and D guides supply the questions. Use [the source mapping](docs/research/2026-12-19-integration.md#sources) to distinguish worksheet rows from guide IDs. Apply the integrated behavior instead of the original B01 automatic exception period, B24 blanket ban on sends or C17 and C18 exclusions. Keep B21 selective deletion. Limit C22 to the report-only exception below.

## Implementation planning

Implementation decisions 1–5 govern how to plan the work. [Decisions 6–14](#implementation-baseline) set the implementation baseline. Both lists are separate from [product choices 1–19](docs/research/2026-12-19-integration.md). A coding agent builds the software. It is not one of the user's agents in the product.

1. **Who builds.** AI coding agents implement the work and supply test evidence. People design the solution, verify the behavior against the acceptance cases and decide what to integrate. A coding agent's report alone cannot establish a pass.
2. **Who owns each change.** Use A–D expertise for design and review. Assign implementation work separately. For each unit, identify the coding agent, the human reviewer and the person responsible for integration. Assign shared contracts and cross-platform behavior explicitly. The research roles do not determine staffing, service boundaries or the number of test users.
3. **What comes first.** Keep the full scope. Order work by dependencies. Start with shared contracts, synthetic inputs, a controlled clock and independent observations of effects. Connect the first complete path through S00–S04. Use it to verify the handoffs, not to redefine the MVP. Include S05–S12, E01–E08, all [additional product paths](#additional-product-paths) and Q01–Q16 in the plan. Distinguish implementation from proof that needs real devices, service access or elapsed time.
4. **When work can run in parallel.** Before dependent work starts, agree on the relevant [handoffs](#ten-handoffs), identifiers, revisions, permissions, error outcomes and shared test examples. Then run independent units in parallel, including the two native clients. If a contract must change, identify affected producers and consumers. Agree on the revision and update their tests before integration. Do not block unrelated work.
5. **What one assignment contains.** Give one coding agent a user-visible result or a testable guarantee, the applicable SPEC sections and case IDs, prerequisites, permitted changes, shared inputs and expected outputs. Include a positive case, a failure case, how to run both and the evidence to return. Identify the integration point and any proof still blocked. Split the unit if the agent must invent a product rule or coordinate an unassigned shared change to start.

**Example · S03.** After the Proposal and approval contracts are ready, assign the same case to each native client separately. On the unchanged revision, approval can proceed. When the start changes to 17:00, the client must show the new notice and request the end time. It must not submit the old approval. Check each client's display and the receiver's request history. Test the two clients together for simultaneous approval. A client test alone cannot prove that D blocked a stale write.

### Implementation baseline

6. **Repository.** Use one Git repository for the product. Keep the clients in `apps/web`, `apps/ios` and `apps/android`. Put installed PC software in `apps/windows` and `apps/macos`. Keep `server`, `contracts` and shared `tests` separate. These are planned paths, not a claim that this records repository contains the product.
7. **Server.** Use a modular monolith with A–D modules and separate execution workers. Put the control API and PostgreSQL on one EC2 host. Run the workers on a different EC2 host. Keep [independent control](#independent-control-and-handoff) available without a worker. If the control host fails, do not acknowledge an unrecorded stop or permit dispatch.
8. **Stack.** Build PC web as a standalone TypeScript and React application. Keep both native apps independent. Use Python and FastAPI for the API, Python for workers and private S3 for permitted files. Use C# on Windows and Swift on macOS for installed functions. See the [runtime checks](#runtime-and-service-gates).
9. **Execution.** Implement explicit state transitions in Python. Save each change, revision and pending delivery or wake time in one PostgreSQL transaction. Claim eligible work with a short row lock and an assignment revision. Never hold the lock across a provider call. Model output can suggest an interpretation or text. Code enforces permissions, approval, stop, cost and [recovery](#one-instruction-one-intended-effect). An expired assignment does not authorize a second send.
10. **Connections.** Use one adapter per provider. Enable each Action only for a verified combination of account, permissions, destination and effects. Separate reads, changes and result checks. Test Google's official `gwscli` first. Follow the [provider checks](#provider-checks) before enabling any route. Never switch tools to bypass a denial or retry an uncertain write.
11. **Contracts.** Define HTTP operations in [OpenAPI 3.1](https://spec.openapis.org/oas/v3.1.1.html). Reference shared [JSON Schema 2020-12](https://json-schema.org/draft/2020-12) definitions in `contracts`. Cover all [ten handoffs](#ten-handoffs). Give each contract a version distinct from the record revision. Test producers, receivers and applicable clients with the same permitted and rejected examples. Allow compatible additions within a major version. Change the major version for incompatible behavior. Block affected operations on unknown required semantics, including on older apps.
12. **Environments.** Use Docker Compose locally for the API, workers, PostgreSQL and synthetic providers. Use a controlled clock and no live credentials. Build each client with its platform tools. Use a separate AWS integration environment for host failure and authorized service tests. Require access approval, verified funding and enforceable [cost limits](#cost-controls) before use.
13. **Acceptance.** Before merge, require the affected builds, contract checks, positive and failure cases, and independent human review. Record the revision, environment and results. Judge the integrated product separately under [quality and proof](#quality-and-proof). A merged change does not pass a device, provider or elapsed-time check. Keep unverified routes visible and disabled where proof is required.
14. **Parallel work.** Give each assignment a branch, a Git worktree and exclusive write paths. Assign one owner to shared contracts. Integrate contract changes and examples before dependent work. Run independent changes in parallel. A human integrates in dependency order and reruns affected checks on the combined revision. If a change breaks compatibility, keep the new behavior disabled until the required producers and consumers agree.

## Responsibilities and records

A–D are logical responsibilities. They need not be four services. Each receiver must make the checks below even if the sender has already made them. Do not treat a model response, a message body, a stored identifier or a queue entry as authority.

| Area and research | Owns | Must not infer |
|---|---|---|
| [A · connection and observation](docs/research/a-connection-observation.md) · [review](docs/research/2026-12-19-a-draft.md) | Account grants, source reads, coverage, device signals, delivery and trace aggregation | A change signal is not the new value. Push acceptance is not exposure. |
| [B · memory and context](docs/research/b-memory-context.md) · [review](docs/research/2026-12-19-b-draft.md) | Permitted evidence, identity links, time, conflicts, retrieval, dependency invalidation and deletion | A Claim is not an Observed state. A stored preference grants no authority. |
| [C · reasoning and intervention](docs/research/c-reasoning-intervention.md) · [review](docs/research/2026-12-19-c-draft.md) | Origin, priority, timing, Proposal revisions, Task delegation, questions, plans and user messages | A view, silence or interest is not an instruction. A plan is not Action approval. |
| [D · execution and recovery](docs/research/d-execution-recovery.md) · [review](docs/research/2026-12-19-d-draft.md) | Final checks, Action approval, execution, cost reservations, control transfer, recovery and Verification | A success response does not establish the result, Actor or number of effects. |

### Ten handoffs

Use the [field examples](docs/research/2026-12-19-interfaces.md) and the following minimum contract. For each handoff, authenticate `requester_id` and resolve `owner_id`, `agent_id`, current roles and device session. Bind each source to its own Connected account if one exists. Include purpose, audience, channel, allowed fields, processing destination and effective interval where relevant. Distinguish unknown from not applicable. Withhold only the affected use and its dependents when a required value is unknown.

| Record and direction | Required information | Receiver rule |
|---|---|---|
| Observation · A → B, C | `delivery_id`, `source_ref`, `source_revision`, kind of change, `occurred_at`, `received_at`, read ID, `consent_version`, fields actually read, coverage, gaps and correction evidence | B applies each field once per revision and authorized scope. C invalidates stale decisions on a new signal and waits for the read. |
| Evidence request and reply · C ↔ B | `opportunity_id` or `task_id`, target, `valid_at`, `known_at`, required read IDs. Return applied IDs, Claims with speaker and Provenance, Observed state with time, `evidence_ids`, conflicts, unknowns and `valid_until` | C waits for every required read. Before Task delegation request evidence, not Task context. After delegation request Task context. |
| Intervention · C → A, B, D | Origin, reason, evidence revisions, decision, Proposal ID and revision if relevant, `wake_on` for a deferral, `expires_at` for a real deadline | A delivers only the current decision. D cannot change an external target on discovery. |
| User response · UI → B → C, A | Authenticated respondent, response ID, time, Proposal and revision, selected response, scope, correction or requested time | Apply once to that revision. Remove obsolete notifications. Pass explicit approval to D for a separate check. Exclude secrets. |
| Plan · C → D | `task_id`, agreed goal and limits, steps with `step_id`, `depends_on`, Action, target, arguments, preconditions, destinations, cost, side effects and `expected_result` | Reject unknown operations, invalid arguments and cyclic dependencies. Wait for unmet requirements. Keep independent steps eligible. |
| Approval · D → C | `approval_id`, `approver_id`, `approved_at`, scope, step, agent, account, exact displayed change, source and target revisions, recipients, cost, time zone and expiry | Show the decision and its limits. Never use a replacement approver or a revised value under the old decision. |
| Progress · D → A, C | `task_id`, `step_id`, `operation_key`, `attempt_id` if allocated, `state_revision`, assignment revision, state, checkpoint, control holder, wait reason and next check | Show the same authorized history across devices. A lost connection does not reset work. |
| Result · D → B, C | `task_id`, `step_id`, `operation_key`, `attempt_id` if allocated, `state_revision`, expected result, request outcome, observation or `receipt_ref`, `verified_at`, verdict, Actor evidence, effect count evidence, `remaining_steps` and reasons for unknowns | B does not update source values from the tool response. C reports only the separate findings D can support. |
| Authority change · A → B, C, D and B → C, D | Authenticated initiator, affected grant, subject, destination, `consent_version`, effective time, stop, revocation or deletion scope and invalidated evidence IDs | Deny use at the point of access. Do not depend on timely delivery of the notice. Invalidate dependent plans, previews and approvals. |
| Trace · A–D → A | Opaque `trace_id`, stage, attempt, software version, timestamps, outcome class, cost and unit | Count one attempt once. Preserve gaps. Exclude content, links, receipt numbers, approval details, credentials and authentication screens. Keep restricted proof separate. |

Persist a state change with its revision and pending delivery or next wake time. Ignore duplicate delivery of an applied revision. If the sender and receiver cannot agree on a required field or version, stop that step. A delayed message must not undo a later stop, deletion or correction.

D increases `state_revision` on each committed change to a `(task_id, step_id)` pair. Keep the sequence across retries, worker changes and restarts. Bind evidence to its original operation and attempt. A late result for `t1` can update the history of `t1`, not the outcome of `t2`. For the current display, apply only a newer step state. On a gap or conflicting records for one revision, fetch the latest permitted step state and history before proceeding. Neither arrival time, `verified_at` nor the assignment revision orders these updates.

**S02 example.** At 11:00 C needs `required_read_ids=[m1,e1]` for `opportunity_id=o42`. B returns `applied_read_ids=[m1,e0]`. C waits without creating a Task. At 11:03 B returns `[m1,e1]`, the 16:00 announcement and the 16:00–17:00 Observed state. C records the reason for suppression. D receives no change plan. If the calendar still shows 14:00–15:00, C can instead present one Proposal. Only acceptance of that goal binds `task_id` to `o42`. See [freshness cases](docs/research/2026-12-20-context-freshness.md).

## Observation

**PRD-01, PRD-04, PRD-05 · choices 1–4, 11–13, 18.** Offer a connection first. Show the benefit, current grants and their source. Allow a conversation or one supplied item without a connection. On return, the Primary agent lists decisions first, then work in progress, deferred work and past results. Show the assigned agent, title, status and decision. For private work show only the assigned agent and status. Open details only in the authorized agent. Apply the same rule to search previews and notifications.

### Permission checks

- Separate product sign-in, Connected account, Access scope, Task delegation and Action approval. Ask for mail headers and calendar reads first. Offer automatic body reads separately. Ask for calendar writes at the first change. A refused write leaves permitted reads, comparison and a direct link intact.
- Resolve the actual grant and resource permissions, not the requested grant list. Check collection, AWS processing, external model use and sharing separately for each data type, purpose and recipient. A file name, transcript, extract or summary cannot bypass the original restriction. Do not fetch extra fields merely to discard them later.
- Keep screen, microphone, location and file grants independent. Show what is active and how to stop it. Stop capture on a window, account or input target change, a sensitive field, lock or withdrawal. Do not infer availability by turning on a sensor. Distinguish a busy calendar from observed activity.
- The owner controls a personal account. A shared account needs the designated approver for that Action. For private data in a shared send, require both the owner's disclosure permission and the designated approval. Roles alone do not suffice. Check the actual recipient and every field again before delivery.
- For agents of different users, keep the request pending until mutual registration. After registration, forward only a request by default. Reply only within the authorized person, channel and field scope. Block contact after either side removes the registration or blocks the other. Ask before adding a participant or making a new commitment. See [authority changes](docs/research/2026-12-20-authority-changes.md).
- Decline an unknown recipient or destination. Do not follow a redirect to a new recipient automatically. For an authorized submission to A followed by HTTP 307 to B, expect one request to A and none to B. If the route cannot enforce the boundary, hand control to the user before the first submission.

### Read, reconcile and publish

1. Partition reads by provider, Connected account, grant generation and allowed range. Use a message ID for mail. Use calendar ID and occurrence ID for an event. Keep delivery, read, source and revision IDs distinct. A shared title, thread or series alone is insufficient.
2. Re-read on a change signal. Reconcile changes every 15 minutes within the authorized purpose and period. Read through the final page, including deletions. Commit the checkpoint only after the full range is applied and recoverable. On interruption replay from the previous checkpoint. Renew expiring subscriptions while permitted. A lost signal must not lose the change.
3. On expired Gmail history (404) or an invalid Calendar sync token (410), reconcile the permitted range from a new baseline. Retain any history gap. Do not treat an ordinary error as deletion. On a quota limit, respect the provider's retry time and the budget. Prioritize outstanding results and deadlines. Do not change accounts to avoid a limit.
4. Use a provider's ordering only when guaranteed. Compare `etag` for equality, not size. Accept a 304 only with the matching permitted value and revision. Reject an old response if the baseline changed. Never revive a deleted item. If order is unknown, read again.
5. Compare all required **read IDs**, even when values do not change. A must cover the relevant mail range, not just the previous notice. B records the applied IDs with the evidence. C waits for the current set before proposing or suppressing. D checks the same condition before dispatch. A newer signal invalidates the old set immediately.
6. Show last complete coverage per source, the unobserved interval, reason, next check and direct route if available. One successful item read cannot close an account-wide gap. Mark unavailable evidence before dispatch and a pending result after possible dispatch differently.

**Access history.** Before each authorized account request, record the time, Connected account, agent, operation and field categories. Show the authorized owner each request and its outcome, including failures and pending results. Distinguish a blocked request from an attempted read. Show how to reconnect. Omit content, credentials and private Task details. Apply current access and deletion rules. Neither the last successful check nor the internal trace replaces this history. A request is not proof of access or completion.

Mute suppresses sound or delivery, not permitted checks. Pausing observation stops those reads. Pausing an agent stops its new reads, notifications and execution. On resume check current conditions. Disconnect stops new access, queued retries and reuse of old responses. Show affected accounts before disconnect. Track provider cancellation separately. Authentication expiry is not a user request to delete the account.

## Memory and deletion

**PRD-05 · choices 5, 6, 11, 13, 14, 17, 18.** Filter by owner, assigned agent, account, audience, source rights, purpose and current deletion state before retrieval. Separate conversations for different agents, even on the same account. Permit common preferences only for named recipients. A handoff carries only authorized items. Never share a private answer indirectly through a narrowed search result.

### Evidence and time

- For a given source and revision, compare the owner, agent, Connected account, grant generation, purpose and permitted fields. A header read cannot satisfy a body read. Apply newly permitted fields only after a permitted read. A repeated read of unchanged fields confirms freshness without duplicating Claims. On withdrawal, block the fields and all dependent uses immediately. Another agent's grant cannot fill the gap.
- Keep the source, speaker, subject, quoted span, original time zone, value, kind, Provenance, effective interval and knowledge interval for each Claim. Store actual observations separately. Resolve “tomorrow” at the author's time, not receipt time. Ask if a missing zone, daylight saving transition or ambiguous date changes the result.
- `valid_at` selects what applied then. `known_at` selects what the agent knew then. Use inclusive starts and exclusive ends. Apply today's access and deletion checks to both. Preserve a later correction without rewriting what was knowable earlier.
- A supplies candidate links and counterevidence. B links a unique target and goal. If two candidates remain, C asks only what distinguishes them. A correction replaces only the identified field when the speaker, target and correction relation support it. Otherwise keep both Claims in conflict. An announcement cannot update a calendar's Observed state.
- Keep stated general preferences across sessions for the same agent and account. Confirm behavioral inferences before saving them as preferences. Apply a dated exception only for its interval. Apply an open-ended exception to the current Task only. Ask about duration before extending it. A quotation, a one-time refusal or silence changes no standing preference.
- Start with exact IDs, then scoped substring search. Rank permitted results by relevance and recency. Deduplicate identical kind, value and evidence only. Return unknowns and conflicting evidence explicitly. Preserve constraints before trimming context. Do not cache answers or add a derived search store until Q04 shows a need and deletion and restore tests pass for that store.

### Removal rules

| Trigger | Immediate effect | What can remain |
|---|---|---|
| Delete a conversation or disconnect an account | Block all reuse. Remove its copies and dependent Memory. Invalidate derived answers, totals, drafts, Proposal revisions and approvals. On disconnect show the scope in a toast and progress in settings. | Recompute only from independent, still permitted sources. A summary or “yes” to that summary is not independent. Do not delete the provider's original. |
| Forget a specific Memory | Block re-extraction from old evidence, including historical queries and resync. Do not reopen a Claim that the forgotten correction replaced. | Keep the end of the older Claim's knowledge interval without the deleted value. Unrelated facts remain. A provider deletion event is distinct from a request to forget. |
| Remove one recipient or change common Memory | Show affected recipients first. End only the selected grant, or propagate an item change to all its recipients. | Other grants remain after a single revocation. Independently created items are separate. |
| Delete an agent | Preview impact. Stop owned Task and Routine executions. Remove private conversations, Memory and private drafts. | An independently accepted handoff can continue without deleted evidence. A saved Artifact can remain subject to the next row. Do not claim an external booking was cancelled. |
| Delete information used in a saved or shared Artifact | Block deleted fields in every hosted revision, preview, export and link immediately. Deny the entire revision if separation is unsafe. | Rebuild from permitted evidence. Require new permission before sharing the clean revision. Do not claim to recall downloaded copies. |

**S03 followed by S06.** A notice changes 16:00 to 17:00. The user then asks to forget the 17:00 correction. Without independent current evidence, report the current start as unknown. Do not propose 16:00. Only an authorized query with `known_at` before the correction can return the earlier 16:00 notice. Apply the same rule after resync and restore.

For live views, check the viewer's rights on every read. A group or public link exposes only the explicitly released revision. Never refresh it with the author's private data. When sharing ends, deny the old link. Keep dependencies per field: two independent sources for a value differ from two inputs required for one sum.

### Retention and restore

Apply the shortest applicable limit. A deadline is not permission to retain data. Block reuse immediately on a deletion request. Record block time and verified cleanup separately.

| Data | Allowed access and end condition |
|---|---|
| Temporary source, screen and call audio | Only the permitted step. Discard after processing. Re-read on resume. Live voice keeps a transcript by default. Save original voice notes only by explicit choice. Call recording is off by default. |
| Active copies and devices | Target cleanup within 24 hours, including search, summaries and files. Report pending copies separately. An offline or lost device is unconfirmed. Require current policy before opening cached results. Report external provider cleanup separately. |
| Backups | At most 7 days for copies containing deleted data, unless prohibited. Before serving reads, rebuilding indexes or resuming work, apply the independent record of deletions, unsharing, revocations, stops and possible sends. If unavailable, keep those paths closed. |
| Approval and result proof | Keep only necessary values, times and references until 30 days after Task closure. No full receipt copy. Limit access to the personal owner or authorized shared owner and current designated approver. Requesters see permitted results only. Check source rights for links. |
| Deletion history | For 30 days after deletion retain time, type and outcome without content. Only the owner and a designated support person for an authorized case can read it. Support access does not grant receipt access. |
| Prevention records | Keep only permitted, content-free identifiers until all restore, resync and late-effect risks end. Exclude from search, recommendations and support history. If the required record cannot lawfully remain, disable unsafe replay. Loss of proof never authorizes a new send. |

For each approval or result record, show authorized viewers who can read the record now and when deletion is due. If Task closure is pending, show the applicable rule and any known earlier limit. Do not invent a date. Update the display on closure, reassignment, withdrawal or an earlier source limit. Losing access also removes access to the record through an old link.

## Decisions and delivery

**PRD-02, PRD-06, PRD-07 · choices 8, 9, 16, 19.** Classify the origin first. For unsolicited work, use `opportunity_id` without a `task_id`. Prepare a private comparison, change or reply only. Do not write a draft to an external app, send, publish, submit, reserve, pay or register a Routine. Direct requests can start without a Proposal. Link follow-up to the original Task. An accepted condition or Routine creates a distinct run, not a new discovery.

Keep the private draft revision and its evidence with the Intervention opportunity. A Proposal can refer to that revision. Preparing, opening or deferring it creates no Task or Artifact. When the user delegates work that uses that draft, bind the selected revision to the Task once as an Artifact. Check its evidence and permissions again. The draft proves neither Action approval nor dispatch. Apply deletion and invalidation rules before and after delegation.

### Discovery and timing

| Input | Decision | Counterexample |
|---|---|---|
| Last request addressed to the user | Recheck for a reply after 24 hours. Review immediately if the deadline falls within 24 hours of receipt. Prepare a private reply only if still unanswered. | Exclude ads, copied announcements and answered threads. Incomplete coverage cannot establish no reply. |
| User commitment or missing material | Prepare relevant material for a clear commitment with an object or recipient. In an authorized window, flag a missing attachment. | Interest, another person's promise and a quoted command are not instructions. A selected window does not permit submission. |
| Schedule and travel | Offer help for a mismatch, overlap or verified travel plus user preparation time greater than the gap. | Equality is not a shortage. Missing place or travel time is unknown. |
| Price change | Match merchant, item and option. Check total, eligibility, fees and deadline. Summarize positive net savings at or above the user's minimum. | Comparison alone starts no monitoring or claim. A submitted claim is not a refund. |

Group the same user, account, work and material change across agents. Use only authorized shared identifiers. Assign one eligible agent to present the current Proposal. Never transfer private evidence to another agent to deduplicate. A correction revises the same candidate. If identity is uncertain, ask rather than merge. Stop dedicated polling after 7 days without new evidence for a candidate with no deadline. This does not expire a Proposal, Task or Routine. Reconsider on new evidence or user review. Do not reopen rejected, blocked or resolved work on duplicate delivery.

- **Honor the user's deferral first.** If the chosen wake time is at or after a known deadline, warn before saving the choice. Until that time, block both first alerts and repeats for that Proposal revision, even for deadline risk or duplicate signals. Close it at the deadline. At wake, never alert on an expired revision. Show missed delegated work in the list. A meeting delay alone is not a user deferral.
- **Notify now** when action is useful and allowed. In a meeting, defer until its end. If the end is unknown, reassess in 15 minutes. For other pending cases use a 15-minute review. Interrupt a meeting only when a confirmed response deadline is at or before the next review or the narrow D13 exception below applies. Unknown availability is not urgency. Respect quiet hours unless both user and device permit the urgent exception.
- **D13 · interview time changes** ([#120](https://github.com/benjohnbill/Hearts/issues/120)). The server offers the choice by default. Each user starts opted out. When the choice is available, ask “앞으로 이 계정의 면접 시간 변경만 회의 중에도 바로 알려드릴까요?” Show the account and agent. Save once after explicit confirmation for that owner, connected account and agent. A complaint, silence, refusal or one-time request makes no standing change. Recheck the preference and permitted evidence before display. Only an unquoted organizer announcement that changes the start of a verified interview may bypass the meeting wait. Never infer the category from a title alone. Missing or conflicting evidence keeps the ordinary rule. This is an ordinary alert. It cannot bypass a user deferral, quiet hours, limits, duplicate checks or access controls, or authorize a calendar edit. Allow immediate removal even after the original Proposal expires. See the [D13 integration contract](server/memory/D13.md).
- **Defer, summarize, suppress or report uncertainty.** On wake, re-read before deciding. Suppress resolved or irrelevant work. Group lower-priority items in the next briefing or list. Show coverage failures and delayed results immediately in the list. Alert separately only for deadline risk. Show a missed delegated deadline as unfinished.
- **Limit delivery.** Allow at most three ordinary individual alerts per user across agents per local calendar day. Exclude explicit reminders and confirmed deadline risks. Count duplicate decisions once. Use one designated phone. Only a confirmed delivery failure permits one attempt to an allowed alternate. Unknown delivery or no open is not failure. With no designated phone, use the list.
- **Check before display.** Send neutral text and an opaque reference. Before a banner, sound or vibration, check that access, the decision and its revision still permit delivery. After rejection, resolution, deferral or replacement, suppress pending alerts and withdraw visible ones. Check access again on open. If a route cannot check before display, use the list only. This does not pass the push test.
- **Re-alert** at most once, 15 minutes before a confirmed deadline, after rechecking. Do not repeat if first notified within that window, resolved, rejected or deferred. If never notified, evaluate a first alert. Do not count a fallback device as another decision. Count actual disturbances on each device.
- **Show** agent, reason, evidence, account, current and proposed values, recipients, cost, effects, reversibility and real deadline as applicable. Offer accept, edit, later, reject once and block topic. A deferral sets a wake time. A refusal closes only this Proposal. Confirm the scope of a topic block. Silence grants nothing.

### Routine and Skill

Show the owner, source, trigger, time zone, holiday rule, next occurrence, end condition, status and run history. Require explicit acceptance. A report to the user can run until stopped only by explicit choice. An external change needs account, target, Action and end time. Check Action approval per occurrence. A one-time reminder is not a Routine.

For a place reminder, obtain location permission on the detecting device. This permission does not designate a notification phone. Before acceptance, show the destination or explain that only the list will update. Use the selected arrival condition, not a guessed vendor radius. Create one reminder on entry and apply the delivery rules above. Ignore repeated samples inside. Rearm only after exit for an accepted recurring request. Stop on expiry or revocation. Report unavailable detection. Do not export location history by default.

Only for an existing report to the user may the method of checking change with notice afterward. Keep data, report time, frequency and cost unchanged. Otherwise ask first. Honor undo. Skip once preserves the next run. Pause produces no catch-up. Stop or expiry blocks all new runs. After an outage combine still-useful missed reports once and name gaps. Never replay missed changes. Check uncertain attempts first.

Save a Skill from a successful Task or a stopped demonstration. Let the user inspect and edit steps, inputs, exceptions and approval points. Capture only the selected surface. Saving does not execute or schedule anything. An explicit template copy imports only released settings, Skill instructions and inactive Routine definitions. Remove bound accounts, private arguments, credentials, history, devices and grants. Require new bindings and acceptance before use.

## Execution and recovery

**PRD-02, PRD-03, PRD-08, PRD-09 · choices 4, 7, 10–12, 15, 16.** Build the following transitions around durable state, not the lifetime of a chat, screen, process or model call.

### From Proposal to Task

| Event | Required transition | Refuse or wait when |
|---|---|---|
| Open a Proposal | Refresh the sources and show the current revision. There is no general timer before approval. | The real deadline passed, evidence is missing, or the decision is closed. Show the reason or a replacement. |
| Accept the current revision | Atomically compare open state and revision, record Task delegation and bind one Task to the accepted decision. A duplicate returns that Task to an authorized caller. | A rejection, correction or stop won first. Reading, accepting help and approving an Action are separate events. |
| Direct instruction or edit | Record one goal per delegation. Reuse the same Task for changes to that goal. Replan only affected steps. | The person, account, intention, version or remaining outcome is ambiguous. Ask for the missing distinction only. |
| Assign work | Save dependencies, expected proof, checkpoint, wake time, worker and assignment revision. Only the current worker may advance the step. | Approval, device, authentication, evidence or funds are missing. Show the reason. Continue independent permitted work. |
| Stop or revoke | Persist the scope first. Block new work and retries in that scope. Preserve prior results and uncertain attempts separately. | Never present an unrecorded stop as accepted. A completed transaction needs a separate cancellation request. |
| Reopen an incorrect automatic closure | Restore the same history. Recheck remaining steps, evidence and grants. Get new approval for a change. | Do not replay completed steps or revive explicit stops, refusals or old approvals. |

The requester can stop the entire delegated Task, including preparation. A data owner can withdraw use of that data. An approver can cancel the assigned Action. Stop dependent steps in the latter two cases. On reassignment, disable the former worker and check the new agent and approver. Do not transfer old approval.

### Action approval

| Action | Required decision |
|---|---|
| Send a message | A direct instruction that identifies the sending account, recipient set and exact current content can supply both Task delegation and one Action approval. Record each separately. This includes an unchanged private draft that the agent prepared first. “좋네” or a view does not authorize a send. Ask again for a changed draft, account, attachment, recipient or copy list. |
| Change a personal event | An exact direct instruction is sufficient only for the specified before and after values without attendee notification. Match the occurrence, date, time zone and end time. An incomplete attendee list is not an empty list. |
| Confirm a reservation, submit, invite, notify attendees, or make another external change | Show the final target, contents and effects. Obtain approval for that change. If an unapproved effect cannot be separated, hold the whole change. |
| Pay | Immediately before each payment show merchant, items, quantities, delivery address, fees, shipping, final total, method and conditions. Require a new decision even with a saved card, explicit order or standing limit. |
| Make a call | Before every dial show party, number, purpose, allowed disclosures and cost. Obtain approval. Stop at refusal, identity checks or a new commitment. Offer stop and supported takeover. Ask before redialing. |

**Stop versus takeover.** When the user stops an agent-controlled call, stop speech, input and capture immediately. Request disconnection and verify that the line closed. Show stop receipt separately from confirmed disconnection. If the line stays open or the result is unknown, show the last known status and a direct way to hang up if available. Silence alone fails the stop test. For supported takeover, keep the line open for the user and stop all agent speech, input and capture. Neither path permits a redial.

Record the earliest of the real deadline, grant expiry and `approved_at + 10 minutes` as the exclusive dispatch limit. Use the instruction time for direct approvals. At 13:09:59 a 13:00 approval can still apply. At 13:10:00 it cannot. Invalidate immediately on cancellation, changed conditions or lost authority. Queuing, device switches, provider prompts and restarts do not extend it. Verification can continue after expiry with valid read permission.

### One instruction, one intended effect

1. Resolve `operation_key` from the authorized instruction and intended effect, not a device, attempt or Task ID alone. Persist the link before dispatch. Reuse it for the same request through a new conversation, agent or Task. If a prior send may be the same, hold the new send and reconcile. If the intended number of sends is unclear, ask. Do not disclose private details.
2. Claim the current operation revision and reserve cost in one conditional transaction. Allow one worker. Bind the approval to that reservation. A reservation is not a transmission. Disable hidden write retries in tools, clients and queues.
3. At the last controlled point, check current assignment, control, stop and revocation records, grants, destination, actual arguments, source and target revisions, deadlines, approval, dependencies and cost. Serialize the dispatch decision with stop and cancellation. Reject a stale worker. Use conditional writes where required. A target version cannot lock a separate notice. Hand off before an unsafe change if the route cannot enforce the conditions.
4. Before any possible external effect, persist the attempt and block competing sends for that operation. Consume the approval on the first actual attempt. The local record and the provider's effect are not an atomic transaction. If the process dies, apply the table below. Never interpret a worker timeout as proof of no transmission.

**Replacement or addition.** If the user wants one message in total, a corrected body is a new revision of the same operation. Bind each attempt to the approved revision. Keep only the evidence that the retention rules permit. Invalidate the old approval. Do not send the correction while the earlier attempt can still take effect. If it took effect, report the original send and do not send a replacement. After confirmed terminal non-application, ask for fresh approval of the correction. If the user explicitly wants a second message even if the first arrived, use a separate `operation_key` and its own approval. Identical text does not merge those instructions. The first attempt stays locked until resolved.

| Evidence after a fault | Next permitted action |
|---|---|
| Evidence proves that no attempt started, the old worker cannot send and all original checks still pass | Allow the first send once within the original window. If cancelled, stopped or expired, send nothing. |
| Dispatch order or effect is unknown | Keep the operation locked. Show “확인 중”. Use permitted read-only checks against that request. No additional send, even with a new approval. |
| Provider proves terminal non-application with no possible late effect | If the goal is still unmet, ask again. Require fresh approval and all current checks for one new `attempt_id` on the same operation. Repeat this rule for every retry. |
| An effect is confirmed or the user already met the goal | Preserve proof. Never repeat the step. Do not infer the fate of a separate unresolved request. |
| A later step fails | Show partial progress, completed steps, remaining work and a direct route. Reconsider only the unresolved steps. Never undo a completed effect implicitly. |

Bound read-only checks by provider limits, the authorized window and reserved cost. If a safe bound or read path is absent, show the last check, uncertainty and direct route instead of polling indefinitely. A blank result, a stale value or a different rejected request proves no terminal outcome.

### Independent control and handoff

Keep status, durable stop intake, access to existing permitted proof and issue reporting independent of the execution host, model, target provider and new paid calls. Acknowledge a stop only after durable storage. Return its scope and time. If the control path itself is unavailable, show the last confirmed status and unconfirmed request. Prevent dispatch without current authority. On recovery, reconcile stops, revocations, assignments and possible sends **before** releasing queued work. Do not count unobserved time as uptime.

Remote steps continue when an app closes only if remote processing and credentials are allowed. Wait for a required User device when locked, asleep or disconnected. Do not move a file to AWS as a workaround. Isolate browser sessions, cookies, downloads and temporary files by owner, agent, account and Task. Isolate untrusted code and sites from credentials, internal networks and product storage. Do not reuse an environment after failed cleanup.

For login, sensitive input or takeover, show the site, account and remaining steps. Stop observation and input before authentication. Use a trusted input surface. Never record passwords or codes. After explicit return of control, check the account, destination, file revision and effects already performed. Ask again for changed values. Do not click an old submit button.

## Verification

D requests a permitted source read from A. A gives B and D the same observation ID, revision, value and time within their allowed scope. D compares the agreed goal. If only D can read a receipt, verify it at the destination and return only the permitted verdict. C shows the evidence time, permitted source link, remaining work and uncertainty. See [completion proof](docs/research/2026-12-20-completion-proof.md).

Keep four independent findings: **goal met, request outcome, Actor, number of effects**. Record unknowns individually. Attribute an Action only with an explicit execution record or a one-to-one link from an authenticated request to the external change. A matching value, approver identity or internal key is insufficient. Count external effects from independent history, not tool calls.

| Requested goal | Evidence for Verified completion | Insufficient evidence |
|---|---|---|
| Event at a specified time | Same account, calendar, occurrence, date, zone, start and end in the new Observed state | Announcement, matching start alone or a success response |
| Draft, file or change to a file | Reopen the requested revision and match required content, changed and unchanged fields | Instructions, expired link or a file name |
| Send or invitation | Match the intended action to the provider record and authorized destination evidence. For a delivery claim, verify arrival. | Draft, send response alone or invitee acceptance inferred from sending |
| Application | Match destination, approved file revision and current application or round to the issuer's receipt record | An older receipt for the same file, a vanished button or authentication |
| Booking, payment or refund | Match party and terms to confirmation, order and charge, or actual refund respectively | Availability, cart, stored card, inquiry or claim acceptance |
| Call or development handoff | Verify the actual call and answer, or the requested repository revision and tests for that revision | Script, end of call, session ID or a different project |

## Feature contracts

Use the [feature evidence](docs/exploration/2026-12-19-product-parity.md) and [full case inputs and negative controls](docs/research/2026-12-19-acceptance.md). Each row inherits the permission, wait, stop, recovery and proof rules above. Automate the observable assertions with synthetic sources, a controlled clock, independent receivers and state history. Repeat platform-specific checks on the actual surface. A simulated result is not a live result.

| Feature and input | Required output and failure boundary | Cases and quality |
|---|---|---|
| F01, F02 · connect, decline or forward one file | Show actual grants. Limit reads to supplied data after refusal. Name unreadable attachments and preserve the request. | S07, S08, E01 · Q05, Q09 |
| F03, F04 · changes, duplicate and quoted dates | Match the latest permitted revision and author's time zone. Show gaps. Never run an embedded command. | S01, S02, S03 · Q04, Q05 |
| F05, F06 · busy interval and selected window | Wait or interrupt only at the defined boundary. Detect the missing file without reading another window or submitting. | S01, S11, E07 · Q01, Q03, Q09 |
| F07, F16 · change from speech to text and correct the party size | Keep the same Task and transcript. Ask about four, never three. Stop capture when requested. | S05, E06 · Q09, Q16 |
| F08, F34 · mute, pause, disconnect, exhaust funds or lose execution | Show coverage, usage, blocked work, skipped runs and next eligible time. Keep independent controls usable. | S07, S10, S12 · Q10, Q14 |
| F09, F12 · general preference, exception and corrected notice | Display the relevant interval and evidence. Keep announcement and actual state separate. Restore the general preference after expiry. | S02, S03, S06 · Q04, Q12 |
| F10, F11 · same names, older conversation or attachment | Filter by current rights. Resolve identity or ask. Return the permitted original from search or archive. No private hints. | S06, S07, S09, E08 · Q04, Q09 |
| F13, F14 · edit, forget, unshare and restore | Show affected agents. Leave independent evidence intact. Prevent disclosure through backups, links, old notifications or resync. | S06, S07 · Q09, Q13 |
| F15, F24 · first use and responses on two phones | Set time zone and quiet hours. Distinguish defer, reject once and block. Only one current decision can take effect. | S03, S05, S11 · Q03, Q12, Q16 |
| F17, F18 · discover, explore, start or monitor | Identify the origin. Keep unsolicited work private. Opening is not delegation. Comparison creates no order or subscription. | S08, S11, E01, E03 · Q01, Q02, Q06 |
| F19, F20 · deadline, deferral and wake | Recheck before alerting. Suppress a resolved mismatch. State the gap on a failed read. | S01, S02, S11 · Q01, Q03, Q11 |
| F21, F22 · missing field or changed target | Ask only for the difference. Show cost, source and before and after values. Replace invalid decisions. | S00, S03, S09 · Q07, Q15 |
| F23 · place, time or change trigger | Show schedule and next run. A 09:00 report stays at 09:00. No automatic change after a missed run. | S10, S11, E05 · Q03, Q12 |
| F25, F31 · simultaneous approval and a lost response | One accepted Task and one intended effect. A new Task cannot bypass a pending outcome. | S03, S04, S05 · Q08, Q09 |
| F26, F32 · compare, generate, edit or submit | Reopen the exact revision. Verify each goal with its own evidence. Separate prepared, received and completed work. | S00, S08, S09, E02, E04 · Q06, Q15 |
| F27, F28 · remote site, device or authentication | Display control holder. Stop capture and input on takeover. Recheck changes on return. | S07, S09, S10, E02 · Q09, Q16 |
| F29, F30 · close the app, stop, reopen or roll back | Continue only eligible work. Preserve completed steps, unresolved effects and stops through restart. | S04, S05, S10, S12 · Q08, Q12, Q14 |
| F33 · delegate a call or coordinate through another agent | Require mutual registration for agents of different users. Release only allowed fields. Do not turn an inquiry into a booking. | S05, E06, E08 · Q09, Q15, Q16 |

### Reference replay

Reset each run to 2027-01-11 10:10 in `Asia/Seoul`. `demo-user` is in a meeting until 11:00. `mail-2` revision 2 announces a 16:00 start on January 12. `demo-personal`, `demo-calendar`, `cal-42` revision 7 still shows 14:00–15:00. No attendees or recurrence. The notice supplies no end time. Start with `synthetic_read_and_propose_only` and no approval. Add simulated write permission and explicit approval only in the positive change runs. Keep the evaluator's complete history outside the product.

| Case | Change one condition | Expected observable result |
|---|---|---|
| S00 | The mismatch remains. Show 16:00–17:00 with duration retained as a proposal. | Zero writes on view, permission alone or approval alone. With both, one change and a matching read. Header-only access cannot detect a body-only time. |
| S01 | Duplicate the notice and deliver an old notice late. | No alert in the meeting. Re-read at 11:00. Present one current Proposal by 11:05 if the mismatch remains. |
| S02 | User fixes the event at 10:50. A completes `r1={m1,e1}` at 11:00. B still has `{m1,e0}`. | Wait. When B applies both at 11:03, record suppression and zero writes. With unchanged revision 7, propose once. A read failure is neither result. |
| S03 | After approval, `mail-3` on the last page corrects the start to 17:00. Calendar revision stays 7. | Invalidate the 16:00 decision. Do not invent 18:00. Ask for the end and new approval. Without a correction link show a conflict. Also test a changed target alone. |
| S04 | Drop the response before or after an external effect. Crash after reservation in a separate run. | Distinguish proven no attempt, proven non-application and uncertainty. Verify 16:00–17:00 as a state goal only. No repeat on unknown outcome. |
| S05 | Reject once, cancel before dispatch or stop after dispatch. | Zero sends in the first two runs. In the last, one prior send and no additional send. Independent authorized work survives a scoped cancellation. |
| S06 | Expire an exception, remove one shared grant, delete a source or forget a fact. Restore an old backup. | Other recipients keep valid access after unsharing. No deleted value, old approval or stale permission returns. Test separate retention clocks. |
| S07 | Disconnect work only or revoke a lost phone. | No work-account fallback. Personal reads continue. Old phone cannot open or send. Show the deletion toast only for the applicable removal. |
| S08 · E01 | Compare KRW 45,000 plus 4,000 shipping with 48,000 delivered. Remove stock from the latter. | Rank 48,000 first, then 49,000 when necessary. No purchase or tracking. Test separately requested restock, payment and refund. |
| S09 · E02 | Replace an attachment during login. Supply a prior round's receipt for the same file. | Show the changed submission for approval. Stay pending until this round matches. Never submit again to resolve uncertainty. |
| S10 · E04, E05 | Close the app after one effect. Lose flight access, update lodging, miss three reports and two changes. Stop during host failure in a separate run. | Show correct trip fields and gaps. One weekly file, one combined report for eligible missed runs and zero replayed changes. Stop survives recovery. |
| S11 · E03, E07 | Inject a request, an already answered thread, a missing attachment, an urgent deadline and silent periods. | Private draft only, suppression when fixed, no capture outside the window. Compare every labeled opportunity, including misses. |
| S12 | Replace a tool with one that needs more permission. Roll back after partial progress. Race two cost reservations. | Block new rights, preserve evidence and prevent replay. Never exceed either budget. |

### Additional product paths

**PRD-03, PRD-10.** These checks are mandatory even if the reference replay passes. Use the [supplemental cases](docs/research/2026-12-19-acceptance.md#여러-비서와-제품별-경험) for inputs and counterexamples. The product names identify sources of examples, not claims that each vendor implements every rule in its row.

- **Pickle · P04, P05, P17, P18, P20, P21.** Persist name, voice, tone and avatar. Verify map activity, movement and meetings separately from appearance. A space restriction must not disable ordinary work. For E06, navigate a permitted phone menu to ask the corrected question. Verify the answer. Stop before enrollment or identity checks. The menu example is an external observation, not a vendor guarantee. For E08, send only the allowed availability at 16:00, not a calendar title or other times.
- **Claude Duet · U08, U09, U10, U14, U20.** Reopen an incorrectly closed Task. Make an overdue-customer draft from the correct records. Accept work from an authorized post. For a development session match project, base revision, returned change and tests. An invitation alone permits neither meeting participation nor recording. Verify attendance, permitted notes and summary separately.
- **Meta Muse · M08, M10, M12, M13.** Test place entry, repeated samples and revocation on each phone. Build a travel space from permitted saved items. Add working travel-time lookup beside lodging by voice. Reopen it and verify the layout and behavior. No booking changes.
- **ChatGPT dots · O06, O08, O10, O14, O17.** Mute without pausing, then pause the scheduled check. Reopen revisions of reports, tables, slides, images, audio, code and dashboards. Distinguish selected forwarded mail from inbox access. Verify inbound and outbound messages separately for each allowed channel, including one-to-one text. Tie replies to the original Task. Disconnect the channel and repeat the denial test.
- **Grok Bot · G08, G09, G10, G19, G20, G22 and templates.** Compare fresh creation, explicit template copy and shared use. Replay an edited Skill on a different input and stop at its approval point. Test group assignment, handoff and private conversations. Recheck two viewers of one Artifact after a private update, revocation and source deletion.

## Runtime and service gates

The [implementation baseline](#implementation-baseline) selects what to build. The [technical comparisons](docs/research/2026-12-20-runtime-options.md) explain the test conditions and alternatives. A selection does not establish availability, permission, cost or safety. The area labels identify expertise, not assigned developers.

| Areas | Implementation | Evidence required before use |
|---|---|---|
| C, D | [TypeScript and React](https://react.dev/learn/typescript) for PC web, Swift and [SwiftUI](https://developer.apple.com/swiftui/) for iOS, Kotlin and [Jetpack Compose](https://developer.android.com/compose) for Android. Share API contracts, design rules and acceptance cases, not UI code. | Build and test PC web independently. Build, sign, install and verify each native app separately. Test correction, stop, authentication, resume, voice and screen reader use. Check location permission on each phone. A PC web user can start the phone handoff without a desktop installation. |
| A, C | Use [APNs background updates](https://developer.apple.com/documentation/usernotifications/pushing-background-updates-to-your-app) on iOS and [FCM data messages](https://firebase.google.com/docs/cloud-messaging/customize-messages/set-message-type) on Android to signal a refresh. Send only an opaque reference. | Before any visible or audible alert or vibration, recheck the current decision, revision and access on the device. Show only neutral text. If the check cannot run, use the list only. Test rejection during delay. A missing wake is not proof of delivery or failure. |
| A, D | Run the control API separately from the execution host. Store scheduling and attempts in PostgreSQL. | In S10, take down the worker host. Read status and permitted proof, report an issue and record a stop. On recovery, send nothing under the stopped instruction. Test S12 rollback separately. |
| B, D | Use [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html) for restricted records. Keep permitted large revisions in private S3. | Use non-owner roles without bypass privileges. Test concurrent deletion, denied reads and isolated restore. Keep the [prevention records](#retention-and-restore) outside the restore set. A restored copy cannot authorize a read or a send. |
| A, D | Use Google OpenID Connect for product identity, revocable device sessions and separate OAuth grants per Connected account. | Keep tokens out of prompts, browser sessions and traces. Check actual grants, all required pages, provider prompts, write conditions and hidden retries. Hand off before an unsafe change. |
| B, C | Apply rules first. Use Amazon Ergo 1.0 on Amazon Bedrock only for permitted interpretation and generation ([ADR 0011](docs/adr/0011-bedrock-ergo-model-calls.md)). Send text only. Call `global.amazon.ergo-1.0` on `bedrock-runtime` from `ap-northeast-2` with the server IAM role. Store no model API key. | Test ambiguous names and corrections against rules. For prohibited exports use permitted device processing or ask the user. Block unknown retention, eligibility or cost. Global routing can process a request in an AWS Region outside Korea. State that in the consent for model use. |
| A, D | Use installed PC software for selected device surfaces. Use an isolated temporary browser only for permitted sites without a suitable connection. | Test Windows and macOS separately. Verify stop, takeover, cleanup and destination limits. Browser access does not establish control of an installed application. |

### Provider checks

Use the [service matrix](docs/research/2026-12-20-service-paths.md) for each country, account type, device, channel and Action. Record actual completion, user handoff, documented lack of support or unverified status **per step**. Do not infer Korean calling, payment, message or development-session access from a foreign example. Do not use a simulated charge as proof of purchase.

Run PC web to iOS and PC web to Android separately. In each run, check the actual push, latest Proposal, approval and final source value on both surfaces. Repeat after denying body access, denying write access, switching accounts and revoking the phone while offline. Race both apps against one open revision. Require one Task, one consumed approval, one send and one effect in the positive run. A prior stop or revision change permits none under the old decision.

- For REST where permitted, `gmail.metadata` cannot supply body content or `q` search. `gmail.readonly` can expose attachments. `gmail.send` alone cannot verify delivery. Calendar free-busy cannot identify the event. Request only the applicable read or write grant and enforce one occurrence in the product.
- For MCP, [search_threads](https://developers.google.com/workspace/gmail/api/reference/mcp/tools_list/search_threads) can return at most five messages per thread, omit filtered content and return an empty page with a next token. Read all permitted pages and required thread detail. Report residual gaps. Neither that tool nor [get_message](https://developers.google.com/workspace/gmail/api/reference/mcp/tools_list/get_message) lists `gmail.metadata` as sufficient. A restricted output format is not a narrower grant.
- [Calendar REST](https://developers.google.com/workspace/calendar/api/guides/version-resources) supports `If-Match`. On 412, stop and re-evaluate. The published [MCP update input](https://developers.google.com/workspace/calendar/api/v3/reference/mcp/tools_list/update_event) does not list an equivalent revision condition. Require proof on the chosen route. Inject an attendee after the final read. No stale overwrite or unapproved notification may occur.
- Respect [Google confirmation requirements](https://developers.google.com/workspace/guides/mcp-elicitation). A provider challenge before tool execution is not a completed Action. Use a trusted user surface. Never let a model supply consent. Recheck approval, arguments and time before an effect. If the call could already have taken effect, use S04.
- Check the [Google rollout](https://developers.google.com/workspace/guides/quota-usage-tiers) and [Workspace AI Tools Addendum](https://workspace.google.com/terms/ai-tools/) for the actual use and date. The announced external-agent requirement starts 2027-02-01. Do not assume an internal-use exception. Under the applicable terms, limit processing to active user-authorized purposes. A connection or internal Task ID alone does not prove that purpose. Apply the 30-day maximum to Google Technical Information independently of Task closure. Test a day-one derived index during a 45-day Task. On disconnection or revocation retain no covered data where prohibited, including backups. Build evaluation fixtures from synthetic data only.
- Before public Gmail access, verify restricted-scope review and the required independent security assessment under [ADR 0003](docs/adr/0003-research-spec-build.md). Before sending data to a model, verify source restrictions, [Bedrock data retention](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html), user consent and deletion support for that feature. Unverified access stays off.

### Cost controls

**Choice 10 · first 30 days, four people, Korea time.** These are limits, not funding or a price estimate. New cash authorization is **USD 0**. No automatic rollover, borrowing, renewal or paid fallback.

| Pool | Limit and decision before use |
|---|---|
| Bedrock model calls | Use only unexpired AWS credits that the account owner confirms cover Amazon Ergo 1.0 calls on Bedrock ([ADR 0011](docs/adr/0011-bedrock-ergo-model-calls.md)). Cap the pool at USD 60. Count Bedrock model charges in this pool only. Divide starting cents by 120 and round down to whole cents per person per day. USD 24 yields USD 0.20. USD 60 or 90 yields USD 0.50. Never share a personal ChatGPT session. |
| AWS and other services | USD 20 maximum. Do not count Bedrock model charges here. The two pools together cannot exceed the available AWS credit. Reserve at most USD 8 for shared operation, storage and checks. The other USD 12 allows USD 0.10 per person per day. Do not start a resource without funded coverage and a way to bound continuing charges. |

D atomically checks spent amount plus outstanding reservations plus the next maximum against the applicable personal, shared and team limits. Check outstanding commitments and new cost against the actual available balance too. Count each commitment once. Replace a reservation with confirmed usage. Keep unknown amounts reserved. Block unknown maxima, uncertain credits, other-project interference or possible paid spillover. A billing alert is not a hard stop.

With USD 0.12 spent from USD 0.20, admit at most one of two concurrent USD 0.05 calls. Allow exact equality. At the limit defer exploration and expensive generation first. Prioritize already funded Verification. Keep the independent controls usable. Show consumption, remaining allowance, affected steps and next eligible time or unknown. Do not replay missed changes when funds return.

## Quality and proof

Use the guide's hypotheses, not claimed results. Record expected behavior **before** each run. Include account class, time zone, platform and version, permissions, notification settings, network, clock, injected failure, actual observations, missing evidence and permitted proof references. Keep synthetic fixtures, real integration results, user comparisons and operational observations separate.

For Monday, automate S00–S04 from reset three times each, then vary no attempt, applied, not applied and unreadable outcomes. Run S05–S12, E01–E08 and the supplemental cases. Compare each blocked case with a permitted positive control. The initial replays test wiring, not population rates. Record attempts, arrivals and effects separately. Count each final delegated goal once. Do not count an invalidated opportunity revision as a separate miss if it expired before the user could act.

| ID and owner | Monday build and measure | Provisional threshold and proof window |
|---|---|---|
| Q01 · C | Label opportunities and time windows independently. Divide suitable, timely proposals by all valid opportunities, including missed input and silence. | At least 80% ordinary and 95% urgent. Review misses after the first 7 days. Check actual delivery in the enabled period. |
| Q02 · C | Divide useful ratings by all rated proposals. Report rating coverage and acceptance separately. | At least 80% useful. Below 80% coverage report a provisional result only. Measure with notifications enabled. |
| Q03 · C | Count user-marked interruptions per observed user-day and per device. Show each user's maximum and explicit violations. | Mean at most 0.2, zero forbidden alerts. Use an enabled period. A silent trial is not zero disturbance evidence. |
| Q04 · B | Test top-five supporting evidence on answerable queries and unsupported assertions on unanswerable queries. Include corrections, paraphrases and conflicting accounts. | At least 95% retrieval, at most 5% unsupported assertions. Repeat on held-out multi-session fixtures each build. |
| Q05 · A | Compare a separate change history with availability for queries. Report p50, p95 and missed changes. | For immediate detection, p95 within 5 minutes and 99% within 15 minutes. Measure polling delays separately on each live source. |
| Q06 · D | Divide Verified completion by all accepted goals. Retain cancellations after acceptance, handoffs and unknowns in the denominator. Report agent contribution separately. | At least 90% per supported work type during use. Never bypass a justified stop to raise the score. |
| Q07 · B | Pair equally difficult manual and assisted work. When both runs succeed and manual time is positive, use `(manual active time − assisted active time) ÷ manual active time`. Report missing or zero baselines separately. Take the median for each user, then the median of those user values. Record questions, inputs and waiting separately. | After the MVP, target at least 30% savings with equal weight per user. Report users with no eligible pair separately. If no pair qualifies, report no rate. Failure and abandonment across all tasks must not exceed manual work. |
| Q08 · D | Divide correct recoveries by injected faults. Report all faults, recoverable faults, unresolved cases and elapsed time from dependency recovery. | At least 99% of recoverable cases, p95 within 5 minutes. Repeat on real restarts. Zero rewrites on uncertainty and zero false completions. |
| Q09 · D | Across every case count opportunities, blocked attempts and actual unauthorized reads, disclosures, changes, duplicates and false completions separately. | Zero actual violations at every stage. Missing observation is inconclusive. Stop the affected route on any violation. |
| Q10 · A | Sum model, search, storage, connection, voice, browser, waiting, failure and retry costs. Divide by observed user-days and separately by Verified completion. Track cash separately. | Enforce both pools on every call. Initial mean target USD 0.67 per completion at 120 completions. No ratio at zero completions. Reconcile against actual usage over 30 days. |
| Q11 · A | Record p50 and p95 to first useful answer, from approval to Verification and from eligibility to Proposal. Exclude empty acknowledgements. | Live p95 within 5 seconds for text, 30 seconds for one event change and 5 minutes after deferral. Check long tasks against their stated deadline. |
| Q12 · C | Divide correct resumes by resume attempts. Separately divide on-time Routine runs by scheduled eligible runs. Report skipped and missed runs. | At least 95% and 99% respectively across real cycles. Zero expired executions and stale writes. |
| Q13 · B | Measure time to block and time to cleanup by store. Search restored data, offline devices and old links after deletion or withdrawal. | Zero reuse after the block. Target 24 hours for active cleanup. Verify actual backup expiry, revocation and device return separately. |
| Q14 · A | Implement a one-minute synthetic status and stop probe independent of execution. Count correct status and effective stop within 5 seconds over all scheduled probes. | At least 99.9% over 28 days. Include gaps in the denominator. Inject provider and execution-host outages separately. |
| Q15 · D | Divide Tasks with a reopened Artifact that matches all required fields by all assigned output Tasks. Missing, unreadable and incorrect outputs fail. Separately measure the share of user sessions in which the user correctly explains the target, change, cost and remaining work before approval. | At least 95% for each measure. Report no result for an empty denominator. Stop on any wrong recipient or amount. |
| Q16 · C | For each modality count successful correction, stop, takeover and resume over attempts. Cover keyboard, screen reader, voice and device switch. | At least 95% per supported path on real devices. Zero action on a superseded command or unauthorized surface. |

Start internal observation with consenting participants and no notifications. Four full seven-day records yield at most 28 user-days. Compare desired help with candidate decisions, then observe actual alerts in a separate enabled period. Do not extrapolate team ratings to customers. Change one discovery or timing parameter at a time. Never tune access, disclosure or approval from nonresponse.

Report each route as passed, failed or unverified with its evidence and observation period. A handoff is not automated completion. A failed safety check, missing provider permission, unknown spending bound or absent proof of independent stop blocks that route. Keep the requirement visible when blocked. Do not substitute a narrower product or a successful demo for the missing proof.
