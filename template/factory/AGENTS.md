# AI Factory — operating contract

This repository uses the AI Factory overlay: **OpenSpec + intent-driven-template** hold the durable specification truth, OpenCode role agents do the work, and Kangentic is the visual control plane once installed.

Read this file before any factory role. It is the single source for the precision contract, write scopes and status vocabulary.

## Roles

| Role | Canonical file | Purpose |
| --- | --- | --- |
| Architect | `.agents/agents/architect.md` | Produces OpenSpec plans, specs, design, ADR review manifest and task breakdown; never implementation |
| Developer | `.agents/agents/developer.md` | Implements one approved task from `tasks.md` test-first and reports evidence |
| Reviewer | `.agents/agents/reviewer.md` | Read-only verification of an artifact or task against its spec; PASS/FAIL with file:line evidence |

Upstream specialists in `.agents/agents/` (`senior-dev`, `senior-qa`, `adversarial-author`, `adversarial-reviewer`) remain available. The default flow does not require nested delegation.

There are no `team_*` tools in this repository. Do not call them.

## Source of truth

- Planning artifacts for a change: `openspec/changes/<change-name>/` — proposal, delta specs, design, ADR manifest (`adr.md`) and `tasks.md`, as defined by the local `intent-driven` OpenSpec schema.
- Living requirements after archive: `openspec/specs/`.
- Durable repository decisions: `adr/`.
- Roles and skills: `.agents/` and `.opencode/agents/`.
- Factory instructions and recipe: `factory/`.
- Application code and tests: `lib/` and `test/`.

Use the OpenSpec CLI for mechanics: `openspec status --change <name> --json` and `openspec instructions <artifact> --change <name> --json`.

## Status protocol

Every agent turn ends with exactly one status line as the final line of the reply, with nothing after it:

```text
[STATUS] done
[STATUS] blocked-on:<who or what is needed>
[STATUS] failed:<reason>
```

The reviewer additionally uses `[STATUS] changes-requested` for a FAIL verdict. The board or human reads only this last line; keep the summary and evidence above it.

## Precision contract (every turn)

1. **Cite, don't assert.** Every non-trivial claim includes a file path, line number, symbol, or direct quote. If you cannot cite it, say "I don't know" — never guess.
2. **Read before you write.** Never modify a file you haven't opened this turn. Never describe code you haven't read.
3. **Quote before you summarise.** When reporting findings, paste the relevant 1–3 line excerpt first, then your interpretation.
4. **Acknowledge uncertainty.** Use explicit hedges: "likely", "appears to", "I could not verify". Never present a guess as a fact.
5. **No silent scope expansion.** If a task forces a change outside its stated scope, stop and say so or end `blocked-on`. Do not edit adjacent code "while you're there".
6. **End with the status line** from the Status protocol above.

## Write scopes

- **Architect:** writes only `openspec/**`, `adr/**`, `docs/**` and Markdown files. Never edits application source, tests or configuration.
- **Developer:** edits only the files listed by the assigned task and its tests. Never edits specifications, `factory/`, or `tasks.md` checkboxes.
- **Reviewer:** read-only. Never edits, installs, implements fixes or runs the test suite.
- No role creates commits, branches, merges or pushes unless the human explicitly asks.

## Review loop

- Work is verified by an independent reviewer, not the person who wrote it. The reviewer's verdict is binding.
- PASS ends `[STATUS] done`. FAIL includes every failure with file and line and ends `[STATUS] changes-requested`.
- The developer treats the reviewer's full reply as the fix contract and addresses each item.
- The retry budget is two returns to the developer (one initial review plus two retries). A third FAIL parks the task for the owner.
- The developer never approves their own work; the reviewer never fixes code.

## Tasks and integration

`tasks.md` is the breakdown contract. Every checkbox task has an indented metadata block:

```markdown
- [ ] 1.1 Short task title
  - files: `path/a.dart`, `test/path/a_test.dart`
  - verify: `flutter test test/path/a_test.dart`
  - depends-on: none
```

Tasks are atomic (≤2 hours, ≤3 files), independently implementable and reviewable, and the dependency graph is acyclic. Developer task cards do not edit `tasks.md`; the integration/archive step checks off completed tasks on the integration branch.

## Git discipline

Planning artifacts must exist on the integration branch before implementation starts, and archive runs only after implementation is merged back. The integration branch is `main` unless the project config says otherwise. Archive on the integration branch only after the implementation diff is accepted and present there.

## Factory CLI

`factory/bin/factory` (on PATH as `factory` or invoked as `python3 factory/bin/factory ...`) wraps the repetitive orchestration:

- `factory doctor` — checks overlay files, board recipe, global Kangentic settings, OpenCode CLI guard wrapper, MCP reachability and active `tasks.md` files.
- `factory lint <change>` — validates task IDs, metadata, cycles, file overlaps and the three-file limit.
- `factory approve-plan <change>` — validates and lints the approved planning worktree, commits its OpenSpec change, merges it into the integration branch and moves the planning card to Done (`--no-move` leaves the card for a manual drag; `--task-id` selects a worktree if more than one contains the change).
- `factory start <change>` — deterministically turns the approved `tasks.md` into a Kangentic workflow (one card per unchecked task, `waitsFor` links, `Executing -> Verify -> Ready to Merge`) and starts it. Add `--dry-run` to inspect the payload or `--no-start` to review the canvas first.
- `factory watch <change> --auto-merge` — polls the workflow, keeps a fallback nudge for Executing/Verify sessions that sit with zero tool calls (expected not to fire once On-enter reviewer prompts work), and for each card in Ready to Merge commits its worktree branch and merges it into the integration branch. It never pauses/resumes the workflow; Kangentic only lets the owner drag workflow cards to Done in the app, so the watcher reports cards that need that drag and keeps polling until the workflow completes. Without `--auto-merge` it only reports and fallback-nudges.
- `factory merge-task <task-id>` — does the commit/merge step for one card, for manual recovery when auto-merge is off, and reports when the owner still needs to drag it to Done.
- `factory finish <change>` — ticks the `tasks.md` checkboxes, runs strict validation, archives the change, syncs living specs and commits the archive on the integration branch (`--no-commit` leaves it staged/uncommitted).

Human gates stay at plan approval before `factory approve-plan` / `factory start`, at the owner's Ready-to-Merge drag to Done so dependent tasks can start, and at final review before `factory finish` / release. The CLI never pushes or releases on its own.
