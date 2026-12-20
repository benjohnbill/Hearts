---
scope: The Hearts product repository. Product documents now, code from work item K00
authority: SPEC.md defines the behavior to build. GLOSSARY.md defines the terms. docs/adr/ records decisions and their reasons. The code wins over a document once it exists
decided: 2026-12-20
---

# Hearts

Hearts is a Proactive Personal Agent. This repository is public.

## Before you change anything

- Read GLOSSARY.md. Write each term as GLOSSARY.md spells it, in every language.
- Read SPEC.md and the ADRs that apply to the change. PRD.md describes the product behavior that SPEC.md builds.
- Take work from an Issue. `docs/implementation/plan.html` shows each work item, its prerequisites and its tests. `docs/implementation/dependencies.json` holds the same graph for tools.

## Implementation plan files

Edit `docs/implementation/plan.src.html`. Pack it with the html-plan runtime (`pack.mjs`) to produce `plan.html`. Then use the page's "Save graph · JSON" button to produce `dependencies.json`. The runtime is not in this repository. Its code inside `plan.html` is under the Apache License 2.0 in `docs/implementation/htmlplan-LICENSE`.

## Work assignment

[ADR 0009](docs/adr/0009-review-and-mac-work.md) assigns the work. A reviewer agent that did not write the change reviews each Issue. A merger agent merges reviewed work into the integration branch in dependency order. An Issue merged there counts as done when you choose the next Issue. benjohnbill integrates: he inspects the surface and the evidence, merges the integration branch into main and closes the Issues. Agents do not close Issues. Do not take N01 (#6) or the device evidence V03, V05, V06 and V24 in a Linux session. A teammate with a Mac does them. Verify other iOS and macOS work with the macOS GitHub Actions workflows from N01 and N04.

## Public data

Commit and post only sanitized evidence: method, revision, counts, verdict and references. Keep raw logs, recordings, message and calendar content, account identifiers, credentials and other personal data in private storage outside the repository. Record each experiment in its Issue: the hypothesis and expected result before the run, then the result and verdict.

Some references in the research documents are plain text. Those sources are the course research guides and personal notes, which stay in the team records and are not public.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for `benjohnbill/Hearts`, one Issue per plan item. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default triage labels, each equal to its role name. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repository root. See `docs/agents/domain.md`.
