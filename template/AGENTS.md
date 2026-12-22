# AGENTS.md

> **AI Factory overlay.** Read `factory/AGENTS.md` before any task: it defines the roles, write scopes, OpenSpec artifact paths and status protocol. Planning artifacts live in `openspec/changes/<change>/`; living specs in `openspec/specs/`; durable ADRs in `adr/`. Replace this project guide with the app's stack, commands and domain constraints.

# project guide

## Commands

```bash
factory doctor
factory lint <change>
factory start <change>
factory watch <change> --auto-merge
factory finish <change>
openspec validate <change> --strict
```

## Project context

Describe the app's language, architecture, test commands, release flow and domain constraints here. Mirror the key commands in `openspec/config.yaml`.
