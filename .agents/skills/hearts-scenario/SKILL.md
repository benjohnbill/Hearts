---
name: hearts-scenario
description: Turn a team scenario into Hearts Issues, or organize an existing scenario for assignment and E2E review.
disable-model-invocation: true
---

# Hearts scenario

Accept a team narrative, whiteboard photo, or Hearts Issue number. Default to a read-only preview. The team supplies the user experience and decides product policy. You organize the work. Do not implement it or assign people by default.

## Establish the starting point

- Work from the Hearts checkout. Check the Git root and status. Read `GLOSSARY.md`, `AGENTS.md`, `docs/agents/issue-tracker.md` and `docs/agents/triage-labels.md`. Use `gh` with `-R benjohnbill/Hearts` for Issue commands. Verify the target repository before writes.
- Read the relevant PRD, SPEC, acceptance cases and ADRs. Compare `docs/implementation/dependencies.json` with live Issues and the current integration and main revisions. An Issue can be open with its work already merged (ADR 0009). Report tracker state separately from evidence of implementation. A proposed ID outside the plan is not a runnable plan item.
- Search open **and closed** Issues by user outcome, case, and plan ID. Read matching bodies, parents, blockers, labels, assignees and relevant verification comments. Use `gh api --paginate repos/benjohnbill/Hearts/issues/NUMBER/sub_issues` for the current children. Check coverage against the parent's child count. If given a child, follow its parent. Reuse the matching scenario, even when the wording differs. Resolve ambiguous matches before editing.

## Write one replay

Use `Scenario · “<user's question>”` for a new parent. Keep a good existing title. Use short English for tickets and Korean for user dialogue. Keep private photos, account data and raw logs out of public text. Mark synthetic values and distinguish proposals from agreed behavior. Ask only about gaps that change the outcome. A conflict with the SPEC or an ADR needs a team decision, not a silently invented rule.

Use these sections for a new parent. On an existing one, preserve equivalent sections and edit only the missing or changed parts.

- **What the user should experience** — goal, starting state, allowed sources and actions, device, clock and time zone. Name the end of the scenario.
- **Replay together** — `Time | Event | Expected result`. Include deliberate silence and forbidden effects. Change one fact for each counterexample. If the user gives feedback, replay the next occurrence with and without confirmation.
- **Pick a role and show the result** — `Role | Start here | Show the team`. Give each role a first Issue link, a concrete action, and a result with a failure case. Name shared inputs, handoffs and any prerequisites outside the group. Separate work that can start now from work waiting for integration, a person or a policy decision. Match the requested team size only when independent work exists. Leave ownership open unless the user specifies accounts.
- **Pass the same build** — specify the user-visible result, independent evidence, expected counts and prohibited outcomes. Distinguish synthetic tests from real-device and provider proof. Include who checks the combined result.
- **Scope and closure** — list reused work and sources separately. Each child keeps its own acceptance criteria. A passing replay alone closes nothing. The human integrator decides closure.

## Map every outcome to work

- **Reuse:** reference a completed capability by `ID #number` and say how to verify it in this replay. Reference shared work that has another parent. Do not move or clone it. Keep existing child links unless the user approves a specific change.
- **Implement:** link an existing unparented Issue as a native child if this scenario owns its delivery. Distinguish parentage from a real `blocked by` dependency. Trace blockers to the first available work. Never imply all children can start at once.
- **Extend:** isolate only the missing behavior. Link the original Issue. Give each new child one observable outcome, inputs, normal and failure criteria, evidence, dependencies and scope. Propose an unused stream ID after checking the plan and live IDs. Flag unplanned work for triage and unresolved choices as `needs-info`. Do not change the plan or product policy here.
- **Name:** use `<ID> · <verb and observable outcome>` for implementation Issues. Preserve the ID, the scope of shared features and references in code, tests, migrations and branches. Never rename a directory to mirror the Issue tree. Keep accurate titles on repeat runs.

## Preview, apply, verify

Show the Korean assignment table and a precise public change set: new bodies, changed sections, old and new titles, parent links, blockers, labels and any requested assignees. List policy gaps separately. If there is no delta, report it and stop. For a dry run, stop before all writes.

Obtain explicit approval for the exact public changes. Recheck affected fields before writing. Stop on conflicting edits. Use `gh issue create` or `gh issue edit` with only approved fields. Bind new numbers as GitHub returns them. Use native parent and blocking links. Never close Issues. After a partial failure, inspect live state before retrying only missing changes.

Read back the parent, children and affected fields. Compare links, IDs, titles, blockers, text, labels, assignees and states against the approved delta. Report links, any mismatch, and who can start what. A repeat run on the same input and unchanged tracker should propose no new Issues, no moves and no cosmetic rewrites.
