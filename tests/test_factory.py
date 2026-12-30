#!/usr/bin/env python3
"""Tests for the AI Factory template CLI and task lint."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.dont_write_bytecode = True
AI_FACTORY = Path(__file__).resolve().parents[1]
TEMPLATE = AI_FACTORY / "template"
FACTORY_CLI_PATH = TEMPLATE / "factory" / "bin" / "factory"
LINT_PATH = TEMPLATE / "factory" / "scripts" / "lint_tasks.py"


def load_module(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def load_factory():
    scripts = str(TEMPLATE / "factory" / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    return load_module("factory_cli", FACTORY_CLI_PATH)


lint_tasks = load_module("lint_tasks_test", LINT_PATH)
factory_cli = load_factory()

VALID_TASKS = """\
## 1. Work

- [ ] 1.1 First task
  - description: Do the first thing.
  - files: `lib/a.dart`, `test/a_test.dart`
  - verify: `flutter test test/a_test.dart`
  - depends-on: none

- [ ] 1.2 Second task
  - description: Do the second thing.
  - files: `lib/b.dart`, `test/b_test.dart`
  - verify: `flutter test test/b_test.dart`
  - depends-on: none

## 2. Validate

- [ ] 2.1 Combined check
  - description: Validate both.
  - files: `test/a_test.dart`, `test/b_test.dart`
  - verify: `flutter test`
  - depends-on: 1.1, 1.2
"""


class LintTests(unittest.TestCase):
    def test_valid_parallel_tasks(self):
        result = lint_tasks.parse_tasks_text(VALID_TASKS)
        self.assertTrue(result.ok, result.errors)
        self.assertEqual([t.id for t in result.tasks], ["1.1", "1.2", "2.1"])
        self.assertEqual(result.tasks[2].depends_on, ["1.1", "1.2"])
        self.assertEqual(result.tasks[0].files, ["lib/a.dart", "test/a_test.dart"])

    def test_missing_metadata_and_cycle(self):
        text = """\
## 1. Work

- [ ] 1.1 First
  - description: No files or verify here.
  - depends-on: 1.2

- [ ] 1.2 Second
  - description: Depends on first.
  - files: `lib/b.dart`
  - verify: `true`
  - depends-on: 1.1
"""
        result = lint_tasks.parse_tasks_text(text)
        self.assertFalse(result.ok)
        joined = "\n".join(result.errors)
        self.assertIn("missing 'files'", joined)
        self.assertIn("missing 'verify'", joined)
        self.assertIn("dependency cycle", joined)

    def test_independent_shared_file_rejected(self):
        text = VALID_TASKS.replace("`lib/b.dart`", "`lib/a.dart`")
        result = lint_tasks.parse_tasks_text(text)
        self.assertFalse(result.ok)
        self.assertTrue(any("share file" in error for error in result.errors))

    def test_more_than_three_files_rejected(self):
        text = VALID_TASKS.replace(
            "`lib/a.dart`, `test/a_test.dart`",
            "`a.dart`, `b.dart`, `c.dart`, `d.dart`",
        )
        result = lint_tasks.parse_tasks_text(text)
        self.assertFalse(result.ok)
        self.assertTrue(any("max is 3" in error for error in result.errors))


class WorkflowPlanTests(unittest.TestCase):
    def test_plan_from_tasks_md(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            change_dir = root / "openspec" / "changes" / "demo-change"
            change_dir.mkdir(parents=True)
            (change_dir / "tasks.md").write_text(VALID_TASKS, encoding="utf-8")
            plan = factory_cli.build_workflow_plan(root, "demo-change")
            self.assertEqual(plan["title"], "Implement demo-change")
            self.assertEqual([t["key"] for t in plan["tasks"]], ["t1-1", "t1-2", "t2-1"])
            self.assertEqual(plan["tasks"][0]["routeStart"], "Executing")
            self.assertEqual(plan["tasks"][0]["routeLast"], "Ready to Merge")
            self.assertEqual(
                plan["links"],
                [
                    {"blocker": "t1-1", "blocked": "t2-1"},
                    {"blocker": "t1-2", "blocked": "t2-1"},
                ],
            )
            self.assertIn("Task id: 1.1", plan["tasks"][0]["description"])
            self.assertIn("files: `lib/a.dart`", plan["tasks"][0]["description"])
            self.assertLessEqual(max(len(t["description"]) for t in plan["tasks"]), 27500)

    def test_plan_skips_checked_tasks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            change_dir = root / "openspec" / "changes" / "demo-change"
            change_dir.mkdir(parents=True)
            (change_dir / "tasks.md").write_text(
                VALID_TASKS.replace("- [ ] 1.1", "- [x] 1.1"), encoding="utf-8"
            )
            plan = factory_cli.build_workflow_plan(root, "demo-change")
            self.assertEqual([t["key"] for t in plan["tasks"]], ["t1-2", "t2-1"])
            self.assertEqual(plan["links"], [{"blocker": "t1-2", "blocked": "t2-1"}])


class WorkflowParsingTests(unittest.TestCase):
    def test_parse_get_workflow(self):
        text = """\
Workflow "Implement demo" (id 35547b0b-823b-4213-94c3-0bd5dc2fe87e), running, revision 4.
Plan approval: set per task (planApproval on each task). No task's route has a plan column.
2 of 3 done.
Tasks:
- #2 [demo] 1.1 First task. In Done. Route: Executing > Verify > Ready to Merge. Plan approval: none.
- #4 [demo] 2.1 Full validation. In Verify. Route: Executing > Verify > Ready to Merge. Waits for #2, #3.
"""
        info = factory_cli.parse_workflow_get(text)
        self.assertEqual(info.title, "Implement demo")
        self.assertEqual(info.state, "running")
        self.assertEqual(info.done, "2 of 3 done")
        self.assertEqual(len(info.tasks), 2)
        self.assertEqual(info.tasks[1].id, 4)
        self.assertEqual(info.tasks[1].column, "Verify")
        self.assertEqual(info.tasks[1].change_task_id, "2.1")
        self.assertEqual(info.tasks[1].short_title, "Full validation")

    def test_session_stuck_detection(self):
        running_zero = """\
Sessions for "task" (2 sessions):

  #1: suspended | started: 2026-12-20T18:10:25Z | ended: 2026-12-20T18:10:56Z | tool calls: 15 | runtime: 0s
  #2: running | started: 2026-12-20T18:11:00Z | permissions: acceptEdits | cost: $0.0000 | tokens: 0 | tool calls: 0
"""
        self.assertEqual(factory_cli.latest_session(running_zero), ("#2 2026-12-20T18:11:00Z", "running", 0))
        finished = "  #1: suspended | started: x | ended: y | tool calls: 20 | runtime: 0s"
        self.assertEqual(factory_cli.latest_session(finished), ("#1 x", "suspended", 20))

    def test_nudge_prompts_reference_roles(self):
        task = factory_cli.WorkflowTask(
            id=2, title="[demo] 1.1 First task", column="Executing"
        )
        prompt = factory_cli.nudge_prompt("demo", task)
        self.assertIn(".agents/agents/developer.md", prompt)
        self.assertIn("openspec/changes/demo/tasks.md", prompt)
        self.assertIn("[STATUS]", prompt)
        verify_task = factory_cli.WorkflowTask(
            id=2, title="[demo] 1.1 First task", column="Verify"
        )
        verify_prompt = factory_cli.nudge_prompt("demo", verify_task)
        self.assertIn(".agents/agents/reviewer.md", verify_prompt)
        self.assertIn("changes-requested", verify_prompt)


class WatchRecoveryTests(unittest.TestCase):
    running = (
        'Workflow "Implement demo" (id wf-1), running, revision 1.\n'
        '- #10 [demo] 1.1 Example. In Executing. Route: Executing > Verify > Ready to Merge.\n'
    )

    def test_watch_distinguishes_sessions_and_nudges_only_once(self):
        cases = [
            ("running", 0, "idle", "No structured transcript found.", 1, "no tool activity"),
            ("running", 0, "active", "", 0, ""),
            ("running", 17, "idle", "[STATUS] blocked-on: task 1.1", 0, "blocked-on: task 1.1"),
            ("exited", 0, "idle", "", 0, "no live agent (exited)"),
        ]
        for status, calls, disposition, transcript, expected_sends, message in cases:
            with self.subTest(status=status, calls=calls, disposition=disposition):
                client = Mock()
                results = {
                    "kangentic_get_workflow": self.running,
                    "kangentic_list_sessions": f"#1: {status} | started: now | tool calls: {calls}",
                    "kangentic_get_activity_intervals": json.dumps({"openIntervals": [{"disposition": disposition}]}),
                    "kangentic_get_transcript": transcript,
                    "kangentic_send_session_message": '{"status":"delivered"}',
                }
                client.call.side_effect = lambda name, _args: results[name]
                with (patch.object(factory_cli.time, "sleep", side_effect=[None, None, KeyboardInterrupt]),
                      patch.object(factory_cli.time, "monotonic", side_effect=[0, 46, 92]),
                      patch("builtins.print") as output):
                    factory_cli.watch_workflow(Path.cwd(), client, "Implement demo", "demo")
                sends = [args for args in client.call.call_args_list if args.args[0] == "kangentic_send_session_message"]
                self.assertEqual(len(sends), expected_sends)
                if sends:
                    self.assertEqual(sends[0].args[1]["deliverWhen"], "idle")
                if message:
                    self.assertIn(message, str(output.call_args_list))

    def test_reconnects_after_app_restart_and_rereads_config(self):
        client = Mock()
        client.call.side_effect = factory_cli.McpConnectionError("offline")
        reconnected = Mock()
        reconnected.call.return_value = self.running.replace("running", "complete")
        with (patch.object(factory_cli, "KangenticClient", return_value=reconnected) as connect,
              patch.object(factory_cli.time, "sleep"), patch("builtins.print") as output):
            result = factory_cli.watch_workflow(Path.cwd(), client, "Implement demo", "demo")
        self.assertEqual(result, 0)
        connect.assert_called_once_with(Path.cwd())
        self.assertIn(call("Reconnected to Kangentic.", flush=True), output.call_args_list)

    def test_done_without_merge_confirmation_is_reported(self):
        client = Mock()
        ready = self.running.replace("In Executing.", "In Ready to Merge.")
        done = self.running.replace("running", "complete").replace("In Executing.", "In Done.")
        client.call.side_effect = [ready, done]
        with (patch.object(factory_cli, "merge_worktree_task", return_value=(False, False)),
              patch.object(factory_cli.time, "sleep"), patch("builtins.print") as output):
            result = factory_cli.watch_workflow(Path.cwd(), client, "Implement demo", "demo", auto_merge=True)
        self.assertEqual(result, 0)
        self.assertIn("integration unconfirmed", str(output.call_args_list))
        self.assertIn("reached Done without merge confirmation", str(output.call_args_list))
        self.assertNotIn("drag it to Done", str(output.call_args_list))

    def test_merge_blocker_is_reported_once_and_retried(self):
        client = Mock()
        ready = self.running.replace("In Executing.", "In Ready to Merge.")
        done = self.running.replace("running", "complete").replace("In Executing.", "In Done.")
        client.call.side_effect = [ready, ready, ready, done]
        blocked = factory_cli.FactoryError("repository has staged changes")
        with (patch.object(factory_cli, "merge_worktree_task", side_effect=[blocked, blocked, (True, True)]) as merge,
              patch.object(factory_cli.time, "sleep"), patch("builtins.print") as output):
            result = factory_cli.watch_workflow(Path.cwd(), client, "Implement demo", "demo", auto_merge=True)
        self.assertEqual(result, 0)
        self.assertEqual(merge.call_count, 3)
        messages = [entry.args[0] for entry in output.call_args_list]
        self.assertEqual(sum("merge blocked" in message for message in messages), 1)
        self.assertTrue(any("drag it to Done" in message for message in messages))


class TaskMergeTests(unittest.TestCase):
    def test_merge_preserves_unrelated_edits_and_blocks_unsafe_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()

            def git(*args, cwd=root):
                return factory_cli.run_cmd(["git", *args], cwd=cwd).stdout.strip()

            git("init", "-q", "-b", "main")
            git("config", "user.email", "test@example.com")
            git("config", "user.name", "Test")
            local_file = root / "board.json"
            task_file = root / "task.txt"
            local_file.write_text("old board\n", encoding="utf-8")
            task_file.write_text("old task\n", encoding="utf-8")
            git("add", "board.json", "task.txt")
            git("commit", "-qm", "initial")
            worktree = root / ".kangentic" / "worktrees" / "10"
            git("worktree", "add", "-qb", "task-test", str(worktree))
            (worktree / "task.txt").write_text("reviewed change\n", encoding="utf-8")
            git("commit", "-qam", "reviewed change", cwd=worktree)

            local_file.write_text("new board\n", encoding="utf-8")
            task_file.write_text("overlapping edit\n", encoding="utf-8")
            with self.assertRaisesRegex(factory_cli.FactoryError, "would overwrite tracked edits: task.txt"):
                factory_cli.merge_worktree_task(root, 10)
            self.assertEqual(task_file.read_text(encoding="utf-8"), "overlapping edit\n")

            task_file.write_text("old task\n", encoding="utf-8")
            git("add", "board.json")
            with self.assertRaisesRegex(factory_cli.FactoryError, "has staged changes"):
                factory_cli.merge_worktree_task(root, 10)
            self.assertEqual(git("diff", "--cached", "--name-only"), "board.json")

            git("restore", "--staged", "board.json")
            self.assertEqual(factory_cli.merge_worktree_task(root, 10), (True, True))
            self.assertEqual(task_file.read_text(encoding="utf-8"), "reviewed change\n")
            self.assertEqual(local_file.read_text(encoding="utf-8"), "new board\n")
            self.assertEqual(git("diff", "--name-only"), "board.json")
            self.assertEqual(git("diff", "--cached", "--name-only"), "")
            self.assertEqual(factory_cli.merge_worktree_task(root, 10), (False, True))


class FinishTests(unittest.TestCase):
    def test_finish_ticks_validates_archives_and_commits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
            change_dir = root / "openspec" / "changes" / "demo"
            change_dir.mkdir(parents=True)
            (change_dir / "tasks.md").write_text(VALID_TASKS, encoding="utf-8")
            (root / "openspec" / "specs").mkdir(parents=True)
            (root / "openspec" / "specs" / ".gitkeep").write_text("", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "initial"], cwd=root, check=True)

            fake_bin = Path(tmp) / "bin"
            fake_bin.mkdir()
            openspec = fake_bin / "openspec"
            openspec.write_text(
                """#!/usr/bin/env bash
set -euo pipefail
if [ "$1" = "validate" ]; then
  echo "Change '$2' is valid"
  exit 0
fi
if [ "$1" = "archive" ]; then
  change="$2"
  mkdir -p "openspec/changes/archive/2026-12-20-${change}"
  mv "openspec/changes/${change}/"* "openspec/changes/archive/2026-12-20-${change}/"
  rmdir "openspec/changes/${change}"
  mkdir -p "openspec/specs/${change}-spec"
  echo "# spec" > "openspec/specs/${change}-spec/spec.md"
  echo "archived"
  exit 0
fi
exit 2
""",
                encoding="utf-8",
            )
            os.chmod(openspec, os.stat(openspec).st_mode | stat.S_IXUSR)
            env = os.environ.copy()
            env["PATH"] = f"{fake_bin}:{env['PATH']}"
            result = subprocess.run(
                [sys.executable, str(FACTORY_CLI_PATH), "--root", str(root), "finish", "demo"],
                text=True,
                capture_output=True,
                env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            archived = root / "openspec" / "changes" / "archive" / "2026-12-20-demo" / "tasks.md"
            self.assertTrue(archived.exists())
            self.assertNotIn("- [ ]", archived.read_text(encoding="utf-8"))
            self.assertIn("- [x] 2.1", archived.read_text(encoding="utf-8"))
            log = subprocess.run(
                ["git", "log", "--oneline", "-1"], cwd=root, text=True, capture_output=True
            ).stdout
            self.assertIn("Archive demo", log)
            status = subprocess.run(
                ["git", "status", "--porcelain"], cwd=root, text=True, capture_output=True
            ).stdout
            self.assertEqual(status.strip(), "")


class FakeMcp:
    """Tiny in-process Kangentic MCP double for start/watch integration tests."""

    def __init__(self, move_task_result: str | None = None):
        self.tool_calls: list[tuple[str, dict]] = []
        self.workflow_state = "running"
        self.workflow_text = ""
        self.move_task_result = move_task_result
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                request = json.loads(self.rfile.read(length).decode("utf-8"))
                method = request.get("method")
                if method == "tools/list":
                    result = {
                        "tools": [
                            {"name": name}
                            for name in [
                                "kangentic_save_workflow",
                                "kangentic_start_workflow",
                                "kangentic_get_workflow",
                                "kangentic_list_workflows",
                                "kangentic_list_sessions",
                                "kangentic_send_session_message",
                                "kangentic_pause_workflow",
                                "kangentic_resume_workflow",
                                "kangentic_move_task",
                            ]
                        ]
                    }
                    payload = {"jsonrpc": "2.0", "id": request.get("id"), "result": result}
                elif method == "tools/call":
                    name = request["params"]["name"]
                    arguments = request["params"].get("arguments") or {}
                    outer.tool_calls.append((name, arguments))
                    text = outer.handle_call(name, arguments)
                    result_obj = {"content": [{"type": "text", "text": text}]}
                    if text.startswith("ERROR:"):
                        result_obj["isError"] = True
                    payload = {
                        "jsonrpc": "2.0",
                        "id": request.get("id"),
                        "result": result_obj,
                    }
                else:
                    payload = {
                        "jsonrpc": "2.0",
                        "id": request.get("id"),
                        "error": {"message": f"unknown method {method}"},
                    }
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        host, port = self.server.server_address
        return f"http://{host}:{port}/mcp/test"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def handle_call(self, name: str, arguments: dict) -> str:
        if name == "kangentic_save_workflow":
            return f"Saved draft workflow '{arguments.get('title')}'."
        if name == "kangentic_start_workflow":
            return f"Started \"{arguments.get('workflow')}\"."
        if name == "kangentic_list_workflows":
            if self.workflow_state == "complete":
                return "This project has no unfinished workflows."
            return f'- "Implement demo" (id wf-1): running, 0 of 1 done, revision 1.'
        if name == "kangentic_get_workflow":
            if self.workflow_state == "complete":
                return (
                    'Workflow "Implement demo" (id wf-1), complete, revision 2.\n'
                    "1 of 1 done.\nTasks:\n"
                    "- #10 [demo] 1.1 Task. In Done. Route: Executing > Verify > Ready to Merge.\n"
                )
            return (
                'Workflow "Implement demo" (id wf-1), running, revision 1.\n'
                "0 of 1 done.\nTasks:\n"
                "- #10 [demo] 1.1 Task. In Ready to Merge. Route: Executing > Verify > Ready to Merge.\n"
            )
        if name == "kangentic_list_sessions":
            return (
                'Sessions for "Task" (1 sessions):\n\n'
                "  #1: running | started: now | tool calls: 0 | runtime: 0s\n"
            )
        if name == "kangentic_move_task":
            if self.move_task_result is not None:
                return self.move_task_result
            # Kangentic refuses MCP Done moves for workflow tasks, even while
            # paused. Simulate the owner dragging the card to Done after the merge.
            self.workflow_state = "complete"
            return "ERROR: #10 is locked while Implement demo runs."
        if name == "kangentic_send_session_message":
            return "Message delivered."
        return ""


class ApprovePlanTests(unittest.TestCase):
    def _setup_planning_repo(self, tmp: Path) -> tuple[Path, Path]:
        root = tmp / "repo"
        root.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
        kangentic_dir = root / ".kangentic"
        kangentic_dir.mkdir()
        (kangentic_dir / ".gitignore").write_text(
            "worktrees/\nmcp-config.json\n", encoding="utf-8"
        )
        (root / "README.md").write_text("base\n", encoding="utf-8")
        (root / "kangentic.json").write_text(
            json.dumps({"defaultBaseBranch": "main"}), encoding="utf-8"
        )
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "initial"], cwd=root, check=True)

        worktree = kangentic_dir / "worktrees" / "14"
        worktree.parent.mkdir(parents=True)
        subprocess.run(
            ["git", "worktree", "add", "-q", "-b", "planning-demo", str(worktree), "main"],
            cwd=root,
            check=True,
        )
        change_dir = worktree / "openspec" / "changes" / "demo"
        change_dir.mkdir(parents=True)
        (change_dir / "tasks.md").write_text(VALID_TASKS, encoding="utf-8")
        return root, worktree

    def _fake_openspec_path(self, tmp: Path) -> str:
        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        openspec = bin_dir / "openspec"
        openspec.write_text(
            "#!/usr/bin/env bash\n"
            "if [ \"$1\" = validate ]; then echo \"Change '$2' is valid\"; exit 0; fi\n"
            "exit 2\n",
            encoding="utf-8",
        )
        os.chmod(openspec, os.stat(openspec).st_mode | stat.S_IXUSR)
        return f"{bin_dir}:{os.environ.get('PATH', '')}"

    def test_approve_plan_commits_merges_and_moves_planning_card(self):
        fake = FakeMcp(move_task_result="Moved #14 to Done.")
        try:
            with tempfile.TemporaryDirectory() as tmp_str:
                tmp = Path(tmp_str)
                root, _worktree = self._setup_planning_repo(tmp)
                mcp_dir = root / ".kangentic"
                (mcp_dir / "mcp-config.json").write_text(
                    json.dumps(
                        {
                            "mcpServers": {
                                "kangentic": {
                                    "type": "http",
                                    "url": fake.url,
                                    "headers": {"X-Kangentic-Token": "test-token"},
                                }
                            }
                        }
                    ),
                    encoding="utf-8",
                )
                env = os.environ.copy()
                env["PATH"] = self._fake_openspec_path(tmp)
                result = subprocess.run(
                    [
                        sys.executable,
                        str(FACTORY_CLI_PATH),
                        "--root",
                        str(root),
                        "approve-plan",
                        "demo",
                    ],
                    text=True,
                    capture_output=True,
                    env=env,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((root / "openspec" / "changes" / "demo" / "tasks.md").exists())
                log = subprocess.run(
                    ["git", "log", "--oneline", "-2"],
                    cwd=root,
                    text=True,
                    capture_output=True,
                ).stdout
                self.assertIn("Add OpenSpec change demo", log)
                self.assertEqual(
                    fake.tool_calls,
                    [("kangentic_move_task", {"taskId": "14", "column": "Done"})],
                )
                self.assertIn("Approved planning change 'demo'", result.stdout)
                self.assertIn("Next: python3 factory/bin/factory start demo", result.stdout)
        finally:
            fake.close()

    def test_approve_plan_rejects_changes_outside_planning_scope(self):
        fake = FakeMcp(move_task_result="Moved #14 to Done.")
        try:
            with tempfile.TemporaryDirectory() as tmp_str:
                tmp = Path(tmp_str)
                root, worktree = self._setup_planning_repo(tmp)
                (worktree / "lib").mkdir()
                (worktree / "lib" / "a.dart").write_text("// unexpected\n", encoding="utf-8")
                env = os.environ.copy()
                env["PATH"] = self._fake_openspec_path(tmp)
                result = subprocess.run(
                    [
                        sys.executable,
                        str(FACTORY_CLI_PATH),
                        "--root",
                        str(root),
                        "approve-plan",
                        "demo",
                    ],
                    text=True,
                    capture_output=True,
                    env=env,
                )
                self.assertEqual(result.returncode, 1)
                self.assertIn("outside planning scope", result.stderr)
                self.assertIn("lib/a.dart", result.stderr)
                self.assertFalse((root / "openspec" / "changes" / "demo").exists())
                self.assertEqual(fake.tool_calls, [])
        finally:
            fake.close()

    def test_start_points_to_approve_plan_when_change_only_in_planning_worktree(self):
        with tempfile.TemporaryDirectory() as tmp_str:
            root, _worktree = self._setup_planning_repo(Path(tmp_str))
            result = subprocess.run(
                [
                    sys.executable,
                    str(FACTORY_CLI_PATH),
                    "--root",
                    str(root),
                    "start",
                    "demo",
                ],
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("exists in planning worktree #14", result.stderr)
            self.assertIn("factory approve-plan demo --task-id 14", result.stderr)


class AutomationLoopTests(unittest.TestCase):
    def _setup_repo(self, tmp: Path, *, worktree: bool = False) -> Path:
        root = tmp / "repo"
        root.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
        change_dir = root / "openspec" / "changes" / "demo"
        change_dir.mkdir(parents=True)
        (change_dir / "tasks.md").write_text(VALID_TASKS, encoding="utf-8")
        (root / "README.md").write_text("base\n", encoding="utf-8")
        (root / "kangentic.json").write_text(
            json.dumps({"defaultBaseBranch": "main"}), encoding="utf-8"
        )
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-qm", "initial"], cwd=root, check=True)
        if worktree:
            wt = root / ".kangentic" / "worktrees" / "10"
            wt.parent.mkdir(parents=True)
            subprocess.run(
                ["git", "worktree", "add", "-q", "-b", "demo-task", str(wt), "main"],
                cwd=root,
                check=True,
            )
            (wt / "feature.txt").write_text("task change\n", encoding="utf-8")
            kangentic_dir = root / ".kangentic"
            (kangentic_dir / ".gitignore").write_text("worktrees/\n", encoding="utf-8")
        return root

    def _write_mcp(self, root: Path, fake: FakeMcp) -> None:
        mcp_dir = root / ".kangentic"
        mcp_dir.mkdir(exist_ok=True)
        (mcp_dir / "mcp-config.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "kangentic": {
                            "type": "http",
                            "url": fake.url,
                            "headers": {"X-Kangentic-Token": "test-token"},
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

    def test_start_creates_and_starts_deterministic_workflow(self):
        fake = FakeMcp()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = self._setup_repo(Path(tmp))
                self._write_mcp(root, fake)
                result = subprocess.run(
                    [sys.executable, str(FACTORY_CLI_PATH), "start", "demo"],
                    cwd=root,
                    text=True,
                    capture_output=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                names = [name for name, _ in fake.tool_calls]
                self.assertEqual(names, ["kangentic_save_workflow", "kangentic_start_workflow"])
                payload = fake.tool_calls[0][1]
                self.assertEqual(payload["title"], "Implement demo")
                self.assertEqual(len(payload["tasks"]), 3)
                self.assertEqual(payload["tasks"][0]["routeStart"], "Executing")
                self.assertEqual(payload["tasks"][0]["routeLast"], "Ready to Merge")
                self.assertEqual(
                    payload["links"],
                    [
                        {"blocker": "t1-1", "blocked": "t2-1"},
                        {"blocker": "t1-2", "blocked": "t2-1"},
                    ],
                )
                self.assertEqual(
                    fake.tool_calls[1][1],
                    {"workflow": "Implement demo"},
                )
                self.assertIn("Started", result.stdout)
        finally:
            fake.close()

    def test_watch_auto_merge_commits_merges_and_leaves_done_move_to_owner(self):
        fake = FakeMcp()
        original_handler = fake.handle_call

        def handle_call(name, arguments):
            response = original_handler(name, arguments)
            if name == "kangentic_get_workflow":
                # Respond Ready to Merge once, then simulate the owner drag.
                fake.workflow_state = "complete"
            return response

        fake.handle_call = handle_call
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = self._setup_repo(Path(tmp), worktree=True)
                self._write_mcp(root, fake)
                result = subprocess.run(
                    [
                        sys.executable,
                        str(FACTORY_CLI_PATH),
                        "watch",
                        "demo",
                        "--auto-merge",
                        "--interval",
                        "0.05",
                        "--nudge-after",
                        "0",
                    ],
                    cwd=root,
                    text=True,
                    capture_output=True,
                    timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((root / "feature.txt").exists())
                self.assertEqual((root / "feature.txt").read_text(), "task change\n")
                names = [name for name, _ in fake.tool_calls]
                self.assertNotIn("kangentic_move_task", names)
                self.assertNotIn("kangentic_pause_workflow", names)
                self.assertNotIn("kangentic_resume_workflow", names)
                self.assertIn("drag it to Done", result.stdout)
                log = subprocess.run(
                    ["git", "log", "--oneline", "-3"],
                    cwd=root,
                    text=True,
                    capture_output=True,
                ).stdout
                self.assertIn("Merge task #10", log)
                self.assertIn("Task #10: Task", log)
                self.assertIn("complete", result.stdout.lower())
        finally:
            fake.close()

    def test_missing_worktree_does_not_authorize_done(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._setup_repo(Path(tmp))
            client = Mock()
            with self.assertRaisesRegex(factory_cli.FactoryError, "cannot confirm integration"):
                factory_cli.merge_and_finish_task(root, client, 10, "Task")
            client.call.assert_not_called()

    def test_start_watch_attaches_to_new_workflow(self):
        fake = FakeMcp()
        fake.workflow_state = "complete"
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = self._setup_repo(Path(tmp))
                self._write_mcp(root, fake)
                result = subprocess.run(
                    [sys.executable, str(FACTORY_CLI_PATH), "start", "demo", "--watch"],
                    cwd=root, text=True, capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual([name for name, _ in fake.tool_calls], [
                    "kangentic_save_workflow", "kangentic_start_workflow", "kangentic_get_workflow",
                ])
                self.assertIn("Wait for merge confirmation into main", result.stdout)
        finally:
            fake.close()


class BoardRecipeTests(unittest.TestCase):
    def test_reviewer_columns_prompt_on_enter_instead_of_first_message(self):
        recipe = json.loads(
            (TEMPLATE / "factory" / "board.recipe.json").read_text(encoding="utf-8")
        )
        columns = {column["name"]: column for column in recipe["columns"]}
        for name in ("Spec Review", "Verify"):
            automations = columns[name]["automations"]
            self.assertFalse(automations["firstMessage"]["enabled"])
            on_enter = automations["onEnter"]
            self.assertEqual(len(on_enter), 1)
            self.assertEqual(on_enter[0]["type"], "send_message")
            self.assertEqual(on_enter[0]["mode"], "immediate")
            self.assertEqual(
                on_enter[0]["message"], automations["firstMessage"]["message"]
            )
        for name in ("Architect", "Executing"):
            automations = columns[name]["automations"]
            self.assertNotIn("enabled", automations["firstMessage"])
            self.assertNotIn("onEnter", automations)


class OpenCodeLauncherTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform in {"darwin", "linux"}, "installer requires macOS or Linux")
    def test_installer_uses_absolute_cli_and_preserves_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            bin_dir = home / "OpenCode's bin"
            bin_dir.mkdir()
            cli = bin_dir / "opencode"
            cli.write_text('#!/bin/sh\nprintf "%s\\n" "$OPENCODE_MODELS_PATH" "$@"\n')
            cli.chmod(0o755)
            config_home = home / "config"
            catalog = config_home / "opencode/empty-models.json"
            launcher = home / ".local/bin/opencode-empty-catalog"
            env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(config_home), PATH=str(bin_dir))
            env.pop("OPENCODE_BIN", None)
            command = [sys.executable, str(FACTORY_CLI_PATH), "install-opencode-launcher"]
            with patch.dict(os.environ, {"HOME": str(home)}):
                kangentic_config = factory_cli._kangentic_global_config_path()
            kangentic_config.parent.mkdir(parents=True)
            kangentic_config.write_text('{"agent": {"cliPaths": {"opencode": "/existing/opencode"}}}\n')
            original_config = kangentic_config.read_bytes()

            result = subprocess.run(command, env=env, text=True, capture_output=True, check=True)
            self.assertIn(str(launcher), result.stdout)
            self.assertEqual(json.loads(catalog.read_text()), {})
            result = subprocess.run([launcher, "--version"], env=dict(env, PATH=""),
                                    text=True, capture_output=True, check=True)
            self.assertEqual(result.stdout.splitlines(), [str(catalog), "--version"])
            self.assertEqual(kangentic_config.read_bytes(), original_config)

            launch_text = launcher.read_text()
            launch_mtime = launcher.stat().st_mtime_ns
            subprocess.run(command, env=env, capture_output=True, check=True)
            self.assertEqual(launcher.stat().st_mtime_ns, launch_mtime)

            launcher.write_text(launch_text + "# Previous layout\n")
            result = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("--replace", result.stderr)
            subprocess.run([*command, "--replace"], env=env, capture_output=True, check=True)
            self.assertEqual(launcher.read_text(), launch_text)

            launcher.write_text("#!/bin/sh\n# User's launcher\n")
            result = subprocess.run([*command, "--replace"], env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("not managed by AI Factory", result.stderr)
            self.assertIn("User's launcher", launcher.read_text())

            catalog.write_text('{"provider": {}}\n')
            result = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("expected a regular file containing {}", result.stderr)
            self.assertEqual(json.loads(catalog.read_text()), {"provider": {}})

    @unittest.skipUnless(os.name == "posix", "launcher requires a POSIX shell")
    def test_launch_uses_empty_catalog_and_forwards_arguments(self):
        scripts = TEMPLATE / "factory/scripts"
        with tempfile.TemporaryDirectory() as tmp:
            config_home = Path(tmp) / "config with spaces"
            catalog = config_home / "opencode/empty-models.json"
            catalog.parent.mkdir(parents=True)
            catalog.write_bytes((scripts / "empty-models.json").read_bytes())
            fake_cli = Path(tmp) / "fake opencode"
            fake_cli.write_text('#!/bin/sh\nprintf "%s\\n" "$OPENCODE_MODELS_PATH" "$@"\n')
            fake_cli.chmod(0o755)
            env = dict(os.environ, XDG_CONFIG_HOME=str(config_home), OPENCODE_BIN=str(fake_cli),
                       OPENCODE_MODELS_PATH="previous catalog")
            argv = ["--standalone", "--session", "ses_test", "--prompt", "a prompt with spaces"]
            command = [str(scripts / "opencode-empty-catalog"), *argv]
            result = subprocess.run(command, env=env, text=True, capture_output=True, check=True)
            self.assertEqual(result.stdout.splitlines(), [str(catalog), *argv])
            self.assertEqual(json.loads(catalog.read_text()), {})

            catalog.unlink()
            result = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("cannot read", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_models_fetch_values(self):
        for value in ("1", "true", "TRUE", " true "):
            self.assertTrue(
                factory_cli._opencode_models_fetch_disabled(
                    {"OPENCODE_DISABLE_MODELS_FETCH": value}
                ),
                value,
            )
        for value in ("", "0", "false", "no"):
            self.assertFalse(
                factory_cli._opencode_models_fetch_disabled(
                    {"OPENCODE_DISABLE_MODELS_FETCH": value}
                ),
                value,
            )
        self.assertFalse(factory_cli._opencode_models_fetch_disabled({}))

    @unittest.skipUnless(os.name == "posix", "launcher requires a POSIX shell")
    def test_launcher_config_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wrapper = TEMPLATE / "factory/scripts/opencode-empty-catalog"
            config = root / "config.json"
            config.write_text(
                json.dumps({"agent": {"cliPaths": {"opencode": str(wrapper)}}}),
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(root)}):
                level, detail = factory_cli._opencode_empty_catalog_status(config)
                self.assertEqual(level, "WARN")
                self.assertIn("empty JSON object", detail)
                catalog = root / "opencode/empty-models.json"
                catalog.parent.mkdir()
                catalog.write_text("{}\n", encoding="utf-8")
                self.assertEqual(factory_cli._opencode_empty_catalog_status(config)[0], "PASS")
                catalog.write_text('{"provider": {}}\n', encoding="utf-8")
                self.assertEqual(factory_cli._opencode_empty_catalog_status(config)[0], "WARN")

            old_guard = root / "opencode-guard"
            old_guard.write_text("#!/usr/bin/env python3\n# opencode-guard-v1\n", encoding="utf-8")
            config.write_text(json.dumps({"agent": {"cliPaths": {"opencode": str(old_guard)}}}),
                              encoding="utf-8")
            level, detail = factory_cli._opencode_empty_catalog_status(config)
            self.assertEqual(level, "INFO")
            self.assertIn("session pre-creation guard", detail)
            config.write_text(json.dumps({"agent": {"cliPaths": {}}}), encoding="utf-8")
            level, detail = factory_cli._opencode_empty_catalog_status(config)
            self.assertEqual(level, "INFO")
            self.assertIn("default OpenCode CLI path", detail)


class InitSyncTests(unittest.TestCase):
    def test_init_copy_and_sync_three_way(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "app"
            target.mkdir()
            env = os.environ.copy()
            env["FACTORY_TEMPLATE_ROOT"] = str(TEMPLATE)
            env["FACTORY_OWNERSHIP_MANIFEST"] = str(AI_FACTORY / "ownership.json")
            env["FACTORY_BOARD_RECIPE"] = str(TEMPLATE / "factory" / "board.recipe.json")
            result = subprocess.run(
                [str(AI_FACTORY / "bin" / "factory"), "init", str(target)],
                text=True,
                capture_output=True,
                env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((target / "factory" / "bin" / "factory").exists())
            self.assertTrue((target / "factory" / "board.recipe.json").exists())
            self.assertTrue((target / "kangentic.json").exists())
            self.assertTrue((target / ".factory" / "lock.json").exists())
            self.assertTrue((target / ".agents" / "agents" / "architect.md").exists())
            self.assertTrue((target / "openspec" / "config.yaml").exists())
            self.assertTrue((target / "adr" / "README.md").exists())
            self.assertIn("baseline/", (target / ".factory" / ".gitignore").read_text())

            # Local edit to a shared file against a baseline, then sync a
            # modified template should 3-way merge cleanly.
            app_config = target / "openspec" / "config.yaml"
            app_config.write_text(
                app_config.read_text().replace("<app-name>", "my-app"), encoding="utf-8"
            )
            temp_template = Path(tmp) / "template-copy"
            subprocess.run(["cp", "-R", str(TEMPLATE), str(temp_template)], check=True)
            shutil = __import__("shutil")
            shutil.copy2(
                AI_FACTORY / "ownership.json", temp_template.parent / "ownership.json"
            )
            template_config = temp_template / "openspec" / "config.yaml"
            template_config.write_text(
                template_config.read_text() + "\n# template note\n", encoding="utf-8"
            )
            template_cli = temp_template / "factory" / "bin" / "factory"
            result = subprocess.run(
                [
                    sys.executable,
                    str(template_cli),
                    "sync",
                    str(target),
                    "--template",
                    str(temp_template),
                    "--manifest",
                    str(temp_template.parent / "ownership.json"),
                ],
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            merged = app_config.read_text()
            self.assertIn("my-app", merged)
            self.assertIn("# template note", merged)

            # A conflicting edit creates .factory-new and returns nonzero.
            app_config.write_text(
                app_config.read_text().replace("Example commands:", "Local heading:"),
                encoding="utf-8",
            )
            template_config.write_text(
                template_config.read_text().replace("Example commands:", "Template heading:"),
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(template_cli),
                    "sync",
                    str(target),
                    "--template",
                    str(temp_template),
                    "--manifest",
                    str(temp_template.parent / "ownership.json"),
                ],
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 1)
            self.assertTrue((target / "openspec" / "config.yaml.factory-new").exists())
            self.assertIn("Local heading:", app_config.read_text())

    def test_init_uses_explicit_or_local_board_recipe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "app"
            target.mkdir()
            recipe = root / "local-recipe.json"
            data = json.loads(
                (TEMPLATE / "factory" / "board.recipe.json").read_text(encoding="utf-8")
            )
            for column in data["columns"]:
                if column["name"] in {"Architect", "Executing"}:
                    column["modelOverride"] = "local/model-author"
                elif column["name"] in {"Spec Review", "Verify"}:
                    column["modelOverride"] = "local/model-reviewer"
            recipe.write_text(json.dumps(data, indent=2), encoding="utf-8")

            env = os.environ.copy()
            env["FACTORY_TEMPLATE_ROOT"] = str(TEMPLATE)
            env["FACTORY_OWNERSHIP_MANIFEST"] = str(AI_FACTORY / "ownership.json")
            env.pop("FACTORY_BOARD_RECIPE", None)
            result = subprocess.run(
                [
                    str(AI_FACTORY / "bin" / "factory"),
                    "init",
                    str(target),
                    "--board-recipe",
                    str(recipe),
                ],
                text=True,
                capture_output=True,
                env=env,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            seeded = json.loads((target / "kangentic.json").read_text(encoding="utf-8"))
            models = {
                column["name"]: column.get("modelOverride")
                for column in seeded["columns"]
                if column["name"] in {"Architect", "Spec Review", "Executing", "Verify"}
            }
            self.assertEqual(
                models,
                {
                    "Architect": "local/model-author",
                    "Spec Review": "local/model-reviewer",
                    "Executing": "local/model-author",
                    "Verify": "local/model-reviewer",
                },
            )
            public_recipe = json.loads(
                (target / "factory" / "board.recipe.json").read_text(encoding="utf-8")
            )
            self.assertTrue(
                all(not column.get("modelOverride") for column in public_recipe["columns"])
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
