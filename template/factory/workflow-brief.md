# Workflow brief

Normally you do **not** create the workflow from the Workflows page. From the repository root, after the human approves the change in Plan Approval, run:

```bash
factory start <change-name>
```

`factory start` parses `openspec/changes/<change-name>/tasks.md` deterministically, creates one planned workflow task per unchecked checkbox with `waitsFor` links from `depends-on`, sets the route to start in **Executing** and end at **Ready to Merge**, saves the workflow through Kangentic MCP and starts it. Use `--dry-run` to print the payload or `--no-start` to leave a draft for review on the canvas.

Keep this brief for the manual fallback when creating a workflow on the Workflows page:

```text
OpenSpec change: <change-name>

Read openspec/changes/<change-name>/tasks.md. Create one planned workflow task per unchecked checkbox, 1-to-1. Do not merge or split tasks.

For each task:
- Title: [<change-name>] <task-id> <short task title>
- Description: change path, task id, the full task description, files, verify and depends-on metadata; read the OpenSpec artifacts before editing; do not edit tasks.md.
- Link waitsFor from depends-on ids.
- Route: To Do -> Executing -> Verify -> Ready to Merge -> Done.
- Start in Executing and end at Ready to Merge (skip Architect, Spec Review, Plan Approval and Archive).

Do not add a terminal Integration & Archive task: after the workflow completes, `factory finish <change-name>` checks off `tasks.md`, validates, archives and syncs the living specs on the integration branch. Do not start the workflow; the human reviews the canvas and presses Start.
```
