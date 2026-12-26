# AI Factory

Reusable template workspace for the AI software factory: **intent-driven-template / OpenSpec** (durable specification and task truth), **Kangentic** (visual board, worktrees, workflows and automations) and **OpenCode role agents** (operating contract).

Status: template overlay and automation CLI prepared (factory `0.2.8`, Kangentic tested `v0.75.0`, OpenCode `2.6.7` tested, intent-driven-template at `70bd9429fe1242eb5ec1c6baaa92109d755f5ad7`).

**Hosted docs:** [Documentation](https://depechie.github.io/kangentic-ai-factory/) · [Setup guide](https://depechie.github.io/kangentic-ai-factory/setup.html)

## What is in the template

`template/` is the overlay copied into an app repository:

- `factory/AGENTS.md` — role/write-scope/status contract plus factory CLI guide.
- `factory/board.recipe.json` — nine-column Kangentic board recipe with human gates; model-neutral so columns inherit the host's OpenCode defaults.
- `factory/workflow-brief.md` — manual Workflows-page fallback; normally replaced by `factory start`.
- `factory/setup.md` — OpenCode CLI guard wrapper, host setup, Kangentic global settings, first-open notes, v0.75.0 workarounds and the automated change flow.
- `factory/bin/factory` — project CLI:
  - `factory doctor` checks overlay files, board recipe, OpenCode CLI guard wrapper, optional global Kangentic agents, MCP reachability and active `tasks.md` files.
  - `factory lint [<change>|--all]` validates task IDs, metadata, cycles, file overlaps and the three-file limit.
  - `factory approve-plan <change>` validates and lints the approved planning worktree, commits and merges its change into the integration branch and moves the planning card to Done (`--no-move` leaves the card to drag manually).
  - `factory start <change>` deterministically parses `tasks.md`, creates the planned Kangentic workflow through MCP (one card per unchecked task, `waitsFor` links from `depends-on`, `Executing -> Verify -> Ready to Merge`) and starts it. `--dry-run` / `--no-start` inspect without starting.
  - `factory watch <change> --auto-merge` polls the workflow, commits each Ready to Merge task worktree and merges it into the integration branch, and keeps a fallback nudge for Executing/Verify sessions that sit at zero tool calls (expected not to fire once the On-enter reviewer prompts work). It never pauses/resumes the workflow: Kangentic only lets the owner drag workflow cards to Done in the app, so the watcher prints when a merged card still needs that drag and keeps polling until the workflow completes. Without `--auto-merge` it only reports and fallback-nudges.
  - `factory merge-task <task-id>` performs the commit/merge step for one card and reports if the owner still needs to drag it to Done.
  - `factory finish <change>` ticks `tasks.md`, runs strict validation, archives the change, syncs living specs and commits the archive on the integration branch (`--no-commit` leaves it uncommitted).
- `factory/scripts/lint_tasks.py` — standalone deterministic `tasks.md` linter.
- `factory/scripts/opencode_guard.py` — host CLI wrapper that pre-creates each new Kangentic OpenCode session with its configured model so OpenCode's startup race cannot save the free fallback model.
- `.agents/` + `.opencode/agents/` — upstream role files/skills plus the factory `architect`, `developer` and `reviewer` roles and adapters.
- `openspec/schemas/intent-driven/` — upstream schema; `openspec/config.yaml` placeholder context/rules.
- `.factory/lock.json` — intent-driven-template commit, factory version, tested Kangentic version.

Top-level commands in this workspace (wrapper around `template/factory/bin/factory`):

```bash
./bin/factory init /path/to/new-app        # apply overlay, create kangentic.json if absent
./bin/factory init /path/to/existing-app --force  # overwrite factory-owned files only
./bin/factory sync /path/to/existing-app --check  # preview ownership-aware updates
./bin/factory sync /path/to/existing-app          # sync factory files, 3-way merge shared/upstream
```

Ownership classes are in `ownership.json`:

- **factory-owned** — `factory/**` and factory roles/adapters; replaced by `sync`.
- **upstream-owned** — upstream skills, schema and specialist agents; unchanged files replace, locally edited files 3-way merge.
- **shared-patched** — `AGENTS.md`, `openspec/config.yaml`, `opencode.json`; 3-way merge, conflicts write `*.factory-new` and return nonzero.
- **project-owned** — `adr/`, `openspec/changes/`, `openspec/specs/`, `.factory/**`, `kangentic.json`; never overwritten.

## Host prerequisite: OpenCode CLI guard wrapper

OpenCode 2.6.x (2.6.7 tested) can create a fresh standalone session before its provider/model catalog finishes loading. It then saves the built-in free fallback model, and Kangentic's resume path omits the model override, so the wrong model sticks to every later turn. `OPENCODE_DISABLE_MODELS_FETCH=1` speeds startup but **does not close this race**.

The template ships `factory/scripts/opencode_guard.py`. It pre-creates the new session with the model from `OPENCODE_CONFIG_CONTENT` through OpenCode's background API before exec'ing the real CLI; resumes are unchanged. Install it on each machine and point Kangentic at it:

```bash
install -m 755 factory/scripts/opencode_guard.py ~/.local/bin/opencode-guard
# In Kangentic Settings -> Agents, set OpenCode CLI path to ~/.local/bin/opencode-guard
# (or set agent.cliPaths.opencode in Kangentic's global config.json and restart the app)
```

The overlay cannot set a machine's global Kangentic CLI path automatically; `factory init` and `factory doctor` warn until the wrapper is configured. Recommended extra speedup: keep `OPENCODE_DISABLE_MODELS_FETCH=1` in the shell env Kangentic inherits (macOS: add `export OPENCODE_DISABLE_MODELS_FETCH=1` to `~/.zshenv` and `launchctl setenv OPENCODE_DISABLE_MODELS_FETCH 1`). Always verify the actual OpenCode session model, not only `applied_model`; restart or repair any session already saved on the free model.

## Local model preferences

The shipped board recipe sets no `modelOverride`: auto-spawn columns use the host's configured OpenCode default. To pin role-specific models on one machine without putting them in the public template:

1. Copy `template/factory/board.recipe.json` to `local/board.recipe.json` (ignored by git) and add `modelOverride` / `effortOverride` on the columns you want to pin.
2. `./bin/factory init /path/to/app` automatically seeds `kangentic.json` from `local/board.recipe.json` when present. You can also pass `--board-recipe /path/to/recipe.json` explicitly.
3. For an existing project, edit its project-owned `kangentic.json` directly; `factory sync` never overwrites it.

Global Workflow and Automation agents in Kangentic **Settings → Workflows** are optional per machine: only needed for manual Workflows-page planning or Agent-evaluation automation conditions respectively. The automated flow does not use either.

## Recommended change flow

```bash
# after the human approves the OpenSpec change and tasks.md
factory doctor
factory lint <change>
factory start <change>
factory watch <change> --auto-merge
factory finish <change>
```

`factory watch --auto-merge` commits and merges task worktrees but leaves each Ready to Merge card for the owner to drag to Done in Kangentic; that is a Kangentic MCP limitation, not a manual git step. `factory finish` leaves the final archive commit local; review it and push/release with the project's own commands. The CLI never pushes or publishes.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The test suite covers task lint rules, deterministic workflow planning, Kangentic workflow/session parsing, nudge prompts, archive/finish behavior with a fake `openspec`, and `init`/3-way `sync` behavior.

## Diagrams

Open `index.html` in a browser as the documentation starting point. Each diagram is a single static 1280×720 file drawn with the project-local Diagram Design skill, using its shipped editorial default skin (minimal light, Instrument Serif / Geist / Geist Mono; Google Fonts link, with system fallbacks).

| File | Diagram Design type | What it explains |
| --- | --- | --- |
| [`diagrams/01-factory-overview.html`](diagrams/01-factory-overview.html) | Architecture | The three planes: agents and the human owner, Kangentic's board and worktrees, and the project repo's OpenSpec, spec, ADR and factory files |
| [`diagrams/02-factory-gates.html`](diagrams/02-factory-gates.html) | Steps | The board gates from Architect to Ready to Merge, with Plan Approval as the human pivot and archive handled by `factory finish` |
| [`diagrams/03-task-delivery-loop.html`](diagrams/03-task-delivery-loop.html) | Flowchart | One task card: waitsFor deps, Executing, Verify PASS / FAIL loop (max 2), watcher auto-merge and owner Done drag |
| [`diagrams/04-template-ownership.html`](diagrams/04-template-ownership.html) | Tree | The four ownership classes that make the template update-friendly: upstream, factory, shared patched and project-owned |

## Layout

```text
kangentic-ai-factory/
  bin/factory                  # workspace wrapper for template commands
  ownership.json               # ownership manifest used by init/sync
  index.html
  README.md
  template/                    # overlay applied to app repositories
    .agents/                   # upstream + factory role files and skills
    .opencode/agents/          # upstream + factory adapters
    .factory/lock.json         # versions/provenance recorded per project
    adr/README.md
    factory/                   # AGENTS.md, board recipe, setup, brief, CLI, scripts
    openspec/                  # schema, config placeholder, archive/specs keep files
    AGENTS.md, opencode.json
  tests/test_factory.py        # stdlib unittest coverage for the CLI
  diagrams/
    01-factory-overview.html
    02-factory-gates.html
    03-task-delivery-loop.html
    04-template-ownership.html
  scripts/
    skill-box.sh               # on-demand container wrapper for the Diagram Design skill
  .opencode/skills/diagram-design/  # project-local skill copy; no host install
```

## Diagram Design without host installs

The skill is project-local under `.opencode/skills/diagram-design/` and is fetched, updated and checked through an ephemeral container (`mcr.microsoft.com/devcontainers/typescript-node:22-bookworm`). Nothing is installed globally on the Mac.

```bash
# Fetch or update the project-local skill through an ephemeral container
./scripts/skill-box.sh fetch diagram-design main

# Run Diagram Design checks on a diagram inside the container
./scripts/skill-box.sh check diagrams/01-factory-overview.html
./scripts/skill-box.sh geometry diagrams/01-factory-overview.html
```

The fetched copy records its upstream commit in `.opencode/skills/diagram-design/.upstream-commit`. The four diagrams were checked with `self_check.py` and `verify_geometry.py` and rendered with the existing local Chrome for visual review.

## Source material

- Agent definitions: `template/.agents/agents/` and `template/.opencode/agents/`
- intent-driven template: https://github.com/intent-driven-dev/intent-driven-template
- Kangentic: https://github.com/kangentic/kangentic and https://kangentic.com/
- Diagram Design: https://diagramdesign.dev/ and https://github.com/cathrynlavery/diagram-design
