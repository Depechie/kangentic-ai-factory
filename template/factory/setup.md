# Kangentic setup

One-time setup for an AI Factory repository. The board recipe lives in `factory/board.recipe.json`; copy it to `kangentic.json` in the repository root (project-owned after that) and let Kangentic apply it live.

## Host requirements

- Kangentic desktop app (tested against **v0.75.0** on macOS).
- OpenCode CLI on `PATH` (2.6.7 tested). Check that Kangentic's shell opens without requiring input, such as an SSH key passphrase.
- OpenSpec CLI on the host (`openspec` on `PATH`; 2.4.1 tested).
- Git and the project's test/build toolchain.
- Optional container wrapper for OpenSpec/factory scripts is deferred; host OpenSpec is a prerequisite for now.

### Optional OpenCode empty-catalog launcher

[OpenCode bug #66110](https://github.com/anomalyco/opencode/issues/66110) can make the first prompt in a new session use a built-in fallback model before the configured provider is ready. Kangentic can request the right model and still get a session saved on the wrong one. The [upstream fix (PR #68624)](https://github.com/anomalyco/opencode/pull/68624) is still open. The workaround from [Kangentic discussion #1376](https://github.com/Kangentic/kangentic/discussions/1376) launches OpenCode with `OPENCODE_MODELS_PATH` pointing to an empty `{}` catalog. It removes the built-in catalog entries from those launches and leaves OpenCode to create its sessions normally.

Use it if you see this fallback or want to prevent it in a workflow where role models must stay distinct, **and all of your Kangentic role models are explicitly defined in OpenCode**. The startup race is not platform-specific: it has been reproduced on Linux, macOS and Windows 11. The shipped launcher and `factory install-opencode-launcher` currently support macOS and Linux; on Windows, point `OPENCODE_MODELS_PATH` at the `{}` catalog file for Kangentic's OpenCode launches yourself. The CLI setting applies across Kangentic projects. Keep the direct CLI if your launches use the intended models or you rely on catalog-only models. Direct OpenCode launches keep their catalog.

On macOS or Linux, after applying or syncing the overlay, run from the application repository:

```bash
python3 factory/bin/factory install-opencode-launcher
```

The command installs `~/.local/bin/opencode-empty-catalog` and `${XDG_CONFIG_HOME:-$HOME/.config}/opencode/empty-models.json`. It records the absolute path of the real OpenCode executable so it works even if the desktop app has a different `PATH`. Use `--opencode-bin /absolute/path/to/opencode` if OpenCode is not on the install shell's `PATH`; use `--replace` to update a previous AI Factory launcher. Use the same `XDG_CONFIG_HOME` in the shell and Kangentic if you set it.

In Kangentic **Settings → Agents → OpenCode CLI path**, select the absolute path printed by the command and restart Kangentic. The installer leaves app settings alone. If you previously used the `opencode-guard` session pre-creation wrapper, select the new launcher instead. `factory sync` does not delete the obsolete `factory/scripts/opencode_guard.py` from existing projects.

Check the role models with `~/.local/bin/opencode-empty-catalog models --standalone` and run `python3 factory/bin/factory doctor`. In a fresh card session, check that the first prompt submits and that the first saved assistant turn uses the requested model. A session already saved on a fallback needs a fresh session. After an upstream fix is released, switch back to the direct CLI and verify the first turn before retiring the workaround.

## Board recipe

`factory/board.recipe.json` defines the nine columns:

`To Do -> Architect -> Spec Review -> Plan Approval -> Executing -> Verify -> Ready to Merge -> Archive -> Done`

Only Architect, Spec Review, Executing and Verify have `autoSpawn: true`. Plan Approval, Ready to Merge and Archive are human gates (`autoSpawn: false`). The shipped recipe has no `modelOverride`; auto-spawn columns use the host's configured OpenCode default. To pin role-specific models, set `modelOverride` and optional `effortOverride` on the `kangentic.json` columns, or create an ignored `local/board.recipe.json` in the template workspace so `factory init` seeds it (see Local model preferences below). Verify the model in the actual OpenCode session, not only in `applied_model`.

## Optional global settings (cannot be committed)

Kangentic stores two optional agents in its app config (machine-wide, not in `kangentic.json`). The normal automated flow needs neither: `factory start` saves the deterministic workflow plan directly, and every condition in the shipped recipe is text-based.

| Setting | Set it only when | Value |
| --- | --- | --- |
| Workflow agent | You use the Workflows page/agent to plan a workflow manually from a brief | `opencode` + a model available on your host |
| Automation agent | You add an automation row with an **Agent evaluation** condition | `opencode` + a model available on your host (a stronger review model works well) |

`factory doctor` reports configured values and treats unset optional agents as informational.

### Local model preferences

The board recipe is model-neutral. To keep machine-specific model choices out of the template:

1. Copy `factory/board.recipe.json` to `local/board.recipe.json` in the template workspace (gitignored) and add `modelOverride` / `effortOverride` to the columns you want to pin. The workspace `bin/factory` wrapper applies `local/board.recipe.json` when it seeds a new `kangentic.json`.
2. Alternatively pass `factory init /path/to/app --board-recipe /path/to/recipe.json` or export `FACTORY_BOARD_RECIPE=/path/to/recipe.json`.
3. For an existing project, edit its project-owned `kangentic.json`; `factory sync` never overwrites it.

## Open the project once

Open the repository in Kangentic once so the app writes `.kangentic/mcp-config.json` and applies `kangentic.json`. If the app seeds built-in starter columns, rewrite `kangentic.json` with the app-assigned column IDs (the recipe already carries the nine-column layout) and let it reload.

## Recommended automated change flow

1. **Plan and approve on the board (human + agents):** create a card in To Do, move it to Architect, let Spec Review run, then approve it at Plan Approval. Spec Review receives its prompt from its On-enter automation. Review the OpenSpec change, then run:
   ```bash
   factory approve-plan <change>
   ```
   It validates and lints the planning worktree, commits its OpenSpec change, merges it into the integration branch (`main`) and moves the planning card to Done. Use `--no-move` to leave the card for a manual drag, or `--task-id ID` if more than one worktree contains the change.
2. **Lint and preflight:**
   ```bash
   factory doctor
   factory lint <change>
   ```
3. **Start the workflow with the watcher attached:**
   ```bash
   factory start <change> --watch
   ```
   This creates the workflow, starts it and attaches the auto-merge watcher in one command. Use `--dry-run` or `--no-start` to inspect the plan first.
4. **Watch and confirm each merge:** the watcher reconnects if Kangentic's endpoint goes away. To attach separately to an already-started workflow:
   ```bash
   factory watch <change> --auto-merge
   ```
   Drag a card to **Done** only after the watcher confirms its work is on the integration branch (or confirms the worktree has no task diff). Ready to Merge alone is not that confirmation: the Done drag removes the worktree and starts dependents. An idle, zero-tool-call session can receive one nudge; an exited or blocked session is reported instead. The watcher never pauses or resumes the workflow. For a merge conflict, resolve it and run `factory merge-task <id>`.
5. **Review and finish (human):** inspect the merged diff, then run:
   ```bash
   factory finish <change>
   ```
   This ticks the `tasks.md` checkboxes, runs strict validation, archives the change, creates/updates living specs and commits the archive on the integration branch. `--no-commit` leaves it uncommitted.
6. **Release (project-specific):** run the project release script and push when ready. `factory` never pushes or publishes.

## Kangentic v0.75.0 notes and workarounds

- **Spec Review and Verify prompts:** these columns deliver their role prompt from an **On task enter → Send message** automation and disable the built-in **Send first message** row. Kangentic only sends `firstMessage` to a task's first agent (created in the column or moved in from To Do), so it is skipped when a card enters Spec Review from Architect or Verify from Executing. Keep the On-enter prompt when editing columns. `factory watch` still keeps a fallback nudge for Executing/Verify sessions at zero tool calls after `--nudge-after` seconds (default 45), but a normal run with the On-enter prompts should show no nudge messages; any nudge is a prompt-delivery warning. If a session still sits idle, check its On-enter row and the actual OpenCode session/model, not just `applied_model`.
- **Return from Verify:** a missing upstream task is `blocked-on`; `changes-requested` returns the card to Executing for an in-scope fix. If that session exits, restart the agent in Kangentic with the worktree intact and pass the verdict back to it.
- **Model overrides:** the shipped recipe sets no `modelOverride`; columns inherit the host's OpenCode default. Add `modelOverride` / `effortOverride` in `kangentic.json` or use `local/board.recipe.json` for machine-specific choices. Verify the actual OpenCode session/model, since some provider/model IDs can be recorded in `applied_model` without reaching the session.
- **Task card locking and pause/resume:** Kangentic MCP refuses to move workflow cards to Done; only the owner can drag them Done in the app. The v0.74.0 Resume bug that started agents in `autoSpawn: false` columns was fixed in v0.75.0 ([#1345](https://github.com/Kangentic/kangentic/issues/1345)), but the CLI still never pauses/resumes and leaves the Done drag to the owner. `factory watch --auto-merge` merges worktrees, prints which cards need the owner drag and never pauses/resumes. `factory merge-task <task-id>` does the same for one card.
- **Archive:** the Workflow agent does not create a terminal Integration & Archive task; `factory finish` is that integration step on the integration branch. The Archive column stays available for a future project-placed integration agent.
- **Global settings:** Workflow and Automation agents are optional and machine-wide; they live in Kangentic's app config, not the repository. They are only needed for manual Workflows-page planning or Agent-evaluation automation conditions respectively.

## Manual fallbacks

- No MCP / draft only: use `factory start <change> --no-start`, open Workflows, review the canvas, press Start.
- Nudging off or custom: run `factory watch <change>` without `--auto-merge`, or use `--no-nudge`.
- Merge a single card: `factory merge-task <task-id> --title "<task title>" [--branch main] [--no-move]`.
- Archive without committing: `factory finish <change> --no-commit`.
