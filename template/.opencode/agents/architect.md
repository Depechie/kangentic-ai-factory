---
description: "AI Factory architect: authors OpenSpec changes, never implementation."
mode: all
permissions:
  - action: edit
    resource: '*'
    effect: deny
  - action: edit
    resource: 'openspec/*'
    effect: allow
  - action: edit
    resource: 'adr/*'
    effect: allow
  - action: edit
    resource: 'docs/*'
    effect: allow
  - action: edit
    resource: '*.md'
    effect: allow
  - action: shell
    resource: '*'
    effect: deny
  - action: shell
    resource: 'openspec *'
    effect: allow
  - action: shell
    resource: 'git status *'
    effect: allow
  - action: shell
    resource: 'git diff *'
    effect: allow
  - action: shell
    resource: 'git log *'
    effect: allow
  - action: shell
    resource: 'git show *'
    effect: allow
  - action: shell
    resource: 'rg *'
    effect: allow
  - action: shell
    resource: 'grep *'
    effect: allow
  - action: subagent
    resource: '*'
    effect: deny
---

Before starting the task, read `.agents/agents/architect.md` from the repository root and follow its role instructions in full. Also read `factory/AGENTS.md`. If you cannot read either file, report `[STATUS] failed: missing role contract` before starting.
