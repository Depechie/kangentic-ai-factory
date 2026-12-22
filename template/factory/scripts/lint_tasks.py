#!/usr/bin/env python3
"""Lint the AI Factory tasks.md contract.

Checks:
- every task is a top-level checkbox `- [ ] <id> <title>` with metadata
- required metadata: description, files, verify, depends-on
- <= 3 files per task
- unique ids, known dependencies, no cycles
- tasks with a shared file must have a dependency path between them
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

TASK_RE = re.compile(r"^-\s+\[([ xX])\]\s+(\S+)\s+(.+?)\s*$")
META_RE = re.compile(r"^\s{2,}-\s+([A-Za-z0-9_-]+):\s*(.*?)\s*$")
HEADING_RE = re.compile(r"^#{1,6}\s+")
REQUIRED_META = ("description", "files", "verify", "depends-on")
KNOWN_META = set(REQUIRED_META)


class TaskLintError(Exception):
    """Raised when a tasks.md file cannot be parsed at all."""


@dataclass
class Task:
    id: str
    title: str
    line: int
    checked: bool = False
    description: str | None = None
    files_raw: str | None = None
    verify: str | None = None
    depends_raw: str | None = None
    files: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    raw_lines: list[str] = field(default_factory=list)

    @property
    def raw_block(self) -> str:
        return "\n".join(self.raw_lines).rstrip()


@dataclass
class LintResult:
    tasks: list[Task]
    errors: list[str]
    warnings: list[str]
    path: Path

    @property
    def ok(self) -> bool:
        return not self.errors


def _parse_depends(value: str) -> list[str]:
    raw = value.strip()
    if not raw or raw.lower() in {"none", "-", "n/a"}:
        return []
    return [part for part in re.split(r"[,\s]+", raw.strip("` ")) if part]


def _parse_files(value: str) -> list[str]:
    values = re.findall(r"`([^`]+)`", value)
    if not values:
        values = [part.strip() for part in value.split(",") if part.strip()]
    return values


def parse_tasks_text(text: str, path: Path | None = None) -> LintResult:
    errors: list[str] = []
    warnings: list[str] = []
    tasks: list[Task] = []
    current: Task | None = None

    for lineno, raw_line in enumerate(text.splitlines(), 1):
        task_match = TASK_RE.match(raw_line)
        if task_match:
            if current is not None:
                tasks.append(current)
            checked = task_match.group(1).lower() == "x"
            task = Task(
                id=task_match.group(2),
                title=task_match.group(3).strip(),
                line=lineno,
                checked=checked,
                raw_lines=[raw_line],
            )
            current = task
            continue

        if HEADING_RE.match(raw_line):
            if current is not None:
                tasks.append(current)
                current = None
            continue

        if current is not None:
            if not raw_line.strip():
                continue
            meta = META_RE.match(raw_line)
            if meta:
                key, value = meta.group(1), meta.group(2)
                current.raw_lines.append(raw_line)
                if key not in KNOWN_META:
                    errors.append(
                        f"line {lineno} (task {current.id}): unknown metadata key '{key}'"
                    )
                    continue
                if key == "description":
                    current.description = value
                elif key == "files":
                    current.files_raw = value
                elif key == "verify":
                    current.verify = value
                elif key == "depends-on":
                    current.depends_raw = value
                continue
            if raw_line.startswith((" ", "\t")):
                current.raw_lines.append(raw_line)
                continue
            # A non-indented line outside a heading/task ends the task block.
            tasks.append(current)
            current = None

    if current is not None:
        tasks.append(current)

    if not tasks:
        errors.append("no checkbox tasks found (expected `- [ ] 1.1 ...`)")

    seen: dict[str, Task] = {}
    for task in tasks:
        if task.id in seen:
            errors.append(
                f"line {task.line}: duplicate task id '{task.id}'"
            )
        else:
            seen[task.id] = task
        if not task.title:
            errors.append(f"line {task.line}: task {task.id} has no title")
        for key in REQUIRED_META:
            if key == "description" and not task.description:
                errors.append(f"line {task.line}: task {task.id} missing 'description'")
            elif key == "files" and not task.files_raw:
                errors.append(f"line {task.line}: task {task.id} missing 'files'")
            elif key == "verify" and not task.verify:
                errors.append(f"line {task.line}: task {task.id} missing 'verify'")
            elif key == "depends-on" and task.depends_raw is None:
                errors.append(f"line {task.line}: task {task.id} missing 'depends-on'")
        if task.files_raw:
            task.files = _parse_files(task.files_raw)
            if not task.files:
                errors.append(f"line {task.line}: task {task.id} has no file paths in files")
            if len(task.files) > 3:
                errors.append(
                    f"line {task.line}: task {task.id} lists {len(task.files)} files; max is 3"
                )
        if task.depends_raw is not None:
            task.depends_on = _parse_depends(task.depends_raw)

    known_ids = set(seen)
    for task in tasks:
        for dep in task.depends_on:
            if dep == task.id:
                errors.append(f"task {task.id} depends on itself")
            elif dep not in known_ids:
                errors.append(f"task {task.id} depends on unknown task '{dep}'")

    # Cycle detection with path reporting.
    adjacency = {task.id: list(task.depends_on) for task in tasks}
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str, stack: list[str]) -> None:
        if node in visited:
            return
        if node in visiting:
            cycle_start = stack.index(node) if node in stack else 0
            cycle = " -> ".join(stack[cycle_start:] + [node])
            errors.append(f"dependency cycle: {cycle}")
            return
        visiting.add(node)
        stack.append(node)
        for dep in adjacency.get(node, []):
            if dep in known_ids:
                visit(dep, stack)
        stack.pop()
        visiting.remove(node)
        visited.add(node)

    for task in tasks:
        visit(task.id, [])

    # Shared file ownership: two tasks may share a file only when one
    # transitively depends on the other.
    def reachable(start: str) -> set[str]:
        result: set[str] = set()
        stack = list(adjacency.get(start, []))
        while stack:
            node = stack.pop()
            if node in result:
                continue
            result.add(node)
            stack.extend(adjacency.get(node, []))
        return result

    reach = {task.id: reachable(task.id) for task in tasks}
    for idx, first in enumerate(tasks):
        for second in tasks[idx + 1 :]:
            shared = sorted(set(first.files) & set(second.files))
            if not shared:
                continue
            if second.id in reach[first.id] or first.id in reach[second.id]:
                continue
            errors.append(
                "tasks "
                f"{first.id} and {second.id} share file(s) {', '.join(shared)} "
                "without a dependency edge"
            )

    return LintResult(tasks=tasks, errors=errors, warnings=warnings, path=path or Path("tasks.md"))


def lint_file(path: Path) -> LintResult:
    if not path.exists():
        return LintResult(
            tasks=[],
            errors=[f"tasks file not found: {path}"],
            warnings=[],
            path=path,
        )
    return parse_tasks_text(path.read_text(encoding="utf-8"), path)


def format_result(result: LintResult) -> str:
    lines = []
    if result.errors:
        lines.append(f"{result.path}: {len(result.errors)} error(s)")
        lines.extend(f"  - {error}" for error in result.errors)
    else:
        unchecked = [t for t in result.tasks if not t.checked]
        checked = [t for t in result.tasks if t.checked]
        lines.append(
            f"{result.path}: valid ({len(result.tasks)} tasks, "
            f"{len(unchecked)} open, {len(checked)} done)"
        )
    for warning in result.warnings:
        lines.append(f"  warning: {warning}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lint an AI Factory tasks.md file")
    parser.add_argument("path", help="Path to tasks.md or an openspec change directory")
    parser.add_argument("--json", action="store_true", help="Print JSON")
    args = parser.parse_args(argv)

    path = Path(args.path)
    if path.is_dir():
        path = path / "tasks.md"
    result = lint_file(path)
    if args.json:
        print(
            json.dumps(
                {
                    "ok": result.ok,
                    "path": str(result.path),
                    "errors": result.errors,
                    "warnings": result.warnings,
                    "tasks": [
                        {
                            "id": task.id,
                            "title": task.title,
                            "line": task.line,
                            "checked": task.checked,
                            "files": task.files,
                            "verify": task.verify,
                            "depends_on": task.depends_on,
                        }
                        for task in result.tasks
                    ],
                },
                indent=2,
            )
        )
    else:
        print(format_result(result))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
