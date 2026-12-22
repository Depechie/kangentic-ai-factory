# Kangentic setup

One-time setup for an AI Factory repository. The board recipe lives in `factory/board.recipe.json`; copy it to `kangentic.json` in the repository root (project-owned after that) and let Kangentic apply it live.

## Host requirements

- Kangentic desktop app (tested against **v0.74.0** on macOS).
- OpenSpec CLI on the host (`openspec` on `PATH`; 2.4.1 tested).
- Git, OpenCode and the project's test/build toolchain.
- Optional container wrapper for OpenSpec/factory scripts is deferred; host OpenSpec is a prerequisite for now.

## Board recipe

`factory/board.recipe.json` defines the nine columns:

`To Do -> Architect -> Spec Review -> Plan Approval -> Executing -> Verify -> Ready to Merge -> Archive -> Done`

Only Architect, Spec Review, Executing and Verify have `autoSpawn: true`. Plan Approval, Ready to Merge and Archive are human gates (`autoSpawn: false`). Task columns use `headroom-opencode-go/deepseek-v4.1-flash` for Executing and `headroom-opencode-go/glm-5.3` for Verify; direct `opencode-go/*` overrides were recorded in `applied_model` in the first test drive but did not reach the OpenCode session.

## Global settings that cannot be committed

Configure these in Kangentic **Settings -> Workflows** (they are machine-wide, not in `kangentic.json`):

| Setting | Reference value |
| --- | --- |
| Workflow agent | `opencode` + `headroom-opencode-go/deepseek-v4.1-flash` (effort `medium`) |
| Automation agent | `opencode` + `headroom-opencode-go/glm-5.3` (effort `high`) |

The first `factory doctor` run reports these from Kangentic's global app config.

## Open the project once

Open the repository in Kangentic once so the app writes `.kangentic/mcp-config.json` and applies `kangentic.json`. If the app seeds built-in starter columns, rewrite `kangentic.json` with the app-assigned column IDs (the recipe already carries the nine-column layout) and let it reload.

## Recommended automated change flow

1. **Plan on the board (human + agents):** create a card in To Do, move it to Architect, let Spec Review run, then approve it at Plan Approval. If a fresh Spec Review session spawns empty, send it one manual review prompt. Review the OpenSpec change, commit/merge it on the integration branch (`main`), then drag the planning card to Done.
2. **Lint and preflight:**
   ```bash
   factory doctor
   factory lint <change>
   ```
3. **Create and start the workflow:**
   ```bash
   factory start <change>
   ```
   This replaces opening the Workflows page, pasting `factory/workflow-brief.md` and pressing Start. Use `--dry-run` or `--no-start` if you want to inspect the deterministic plan first.
4. **Watch, auto-nudge and auto-merge:**
   ```bash
   factory watch <change> --auto-merge
   ```
   It prints task cards as they move, auto-nudges fresh Executing/Verify sessions that sit with zero tool calls after `--nudge-after` seconds (default 45), commits each Ready to Merge task worktree and merges its branch into `main`. Kangentic only allows the owner to move workflow cards to Done in the app, so drag each merged card to Done when the watcher reports it; the watcher keeps polling and continues with dependent tasks. It never pauses/resumes the workflow (resume can spawn agents in non-agent columns with the default model). A merge conflict stops the loop with instructions to resolve and run `factory merge-task <id>`; no push happens.
5. **Review and finish (human):** inspect the merged diff, then run:
   ```bash
   factory finish <change>
   ```
   This ticks the `tasks.md` checkboxes, runs strict validation, archives the change, creates/updates living specs and commits the archive on the integration branch. `--no-commit` leaves it uncommitted.
6. **Release (project-specific):** run the project release script and push when ready. `factory` never pushes or publishes.

## Kangentic v0.74.0 notes and workarounds

- **Fresh-reviewer spawn gap:** a fresh Spec Review spawn can still need a manual MCP prompt, and fresh Verify sessions can sit with zero tool calls. `factory watch` auto-nudges zero-tool-call Executing/Verify sessions after `--nudge-after` seconds (default 45). Planning-card Spec Review sessions are outside a workflow, so prompt them manually if they spawn empty. Verify the reviewer's actual OpenCode session/model, not just `applied_model`.
- **Model overrides:** use `headroom-opencode-go/...` IDs in `kangentic.json`; direct `opencode-go/...` overrides did not take effect in the OpenCode session.
- **Task card locking and pause/resume:** Kangentic MCP refuses to move workflow cards to Done, including while paused; only the owner can drag them Done in the app. Do **not** pause/resume a workflow as a workaround: in v0.74.0 Resume spawns new sessions for suspended agents even in columns with `autoSpawn: false` (Ready to Merge), which then fall back to the app's default model. `factory watch --auto-merge` merges worktrees, prints which cards need the owner drag and never pauses/resumes. `factory merge-task <task-id>` does the same for one card.
- **Archive:** the Workflow agent does not create a terminal Integration & Archive task; `factory finish` is that integration step on the integration branch. The Archive column stays available for a future project-placed integration agent.
- **Global settings:** Workflow/Automation agents and model IDs live in the app config, not the repository; `factory doctor` checks them and reports warnings when values are missing or use direct model IDs.

## Manual fallbacks

- No MCP / draft only: use `factory start <change> --no-start`, open Workflows, review the canvas, press Start.
- Nudging off or custom: run `factory watch <change>` without `--auto-merge`, or use `--no-nudge`.
- Merge a single card: `factory merge-task <task-id> --title "<task title>" [--branch main] [--no-move]`.
- Archive without committing: `factory finish <change> --no-commit`.
