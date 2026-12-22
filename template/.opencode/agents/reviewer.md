---
description: "AI Factory reviewer: read-only spec and diff verification with PASS/FAIL evidence."
mode: all
permissions:
  - action: edit
    resource: '*'
    effect: deny
  - action: shell
    resource: '*'
    effect: deny
  - action: shell
    resource: 'git diff *'
    effect: allow
  - action: shell
    resource: 'git status *'
    effect: allow
  - action: shell
    resource: 'git log *'
    effect: allow
  - action: shell
    resource: 'git show *'
    effect: allow
  - action: shell
    resource: 'git ls-files *'
    effect: allow
  - action: shell
    resource: 'rg *'
    effect: allow
  - action: shell
    resource: 'grep *'
    effect: allow
  - action: shell
    resource: 'openspec status *'
    effect: allow
  - action: shell
    resource: 'openspec list *'
    effect: allow
  - action: shell
    resource: 'openspec show *'
    effect: allow
  - action: shell
    resource: 'openspec validate *'
    effect: allow
  - action: subagent
    resource: '*'
    effect: deny
---

Before starting the review, read `.agents/agents/reviewer.md` from the repository root and follow its role instructions in full. Also read `factory/AGENTS.md`. If you cannot read either file, report `[STATUS] failed: missing role contract` before starting.
