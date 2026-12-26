#!/usr/bin/env python3
"""Guard wrapper for the OpenCode CLI used by Kangentic.

OpenCode 2 can create a fresh interactive session before the standalone server
finishes loading its provider/model catalog. When that happens it silently saves
the built-in free fallback model, and Kangentic's resume path omits the model
override, so the wrong model sticks to every later turn.

This wrapper pre-creates the session with the model from
OPENCODE_CONFIG_CONTENT through OpenCode's background API before exec'ing the
real CLI. Existing sessions are returned unchanged by that API, so resume
launches are unaffected. Marker: opencode-guard-v1
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

OPENCODE_GUARD_MARKER = "opencode-guard-v1"


def session_id_from_args(argv: list[str]) -> str | None:
    for index, arg in enumerate(argv):
        if arg == "--session" and index + 1 < len(argv):
            return argv[index + 1]
        if arg.startswith("--session="):
            value = arg.split("=", 1)[1].strip()
            if value:
                return value
    return None


def model_ref(raw: object) -> dict[str, str] | None:
    if isinstance(raw, str):
        provider, separator, model = raw.strip().partition("/")
        if not separator or not provider or not model:
            return None
        return {"providerID": provider, "id": model}
    if isinstance(raw, dict):
        provider = raw.get("providerID")
        model = raw.get("id") or raw.get("model") or raw.get("modelID")
        if not isinstance(provider, str) or not provider.strip():
            return None
        if not isinstance(model, str) or not model.strip():
            return None
        ref = {"providerID": provider.strip(), "id": model.strip()}
        variant = raw.get("variant")
        if isinstance(variant, str) and variant.strip():
            ref["variant"] = variant.strip()
        return ref
    return None


def build_session_body(session_id: str, config: dict, directory: str) -> dict | None:
    model = model_ref(config.get("model"))
    if model is None or not session_id:
        return None
    agent = config.get("default_agent")
    return {
        "id": session_id,
        "agent": agent if isinstance(agent, str) and agent else "build",
        "model": model,
        "location": {"directory": directory},
    }


def real_opencode_path() -> str | None:
    override = os.environ.get("OPENCODE_REAL_BIN", "").strip()
    if override:
        return override
    wrapper = Path(__file__).resolve()
    found = shutil.which("opencode")
    if found and Path(found).resolve() != wrapper:
        return found
    candidates = [
        Path("/opt/homebrew/bin/opencode"),
        Path("/usr/local/bin/opencode"),
        Path.home() / ".opencode" / "bin" / "opencode",
    ]
    candidates.extend(
        sorted(
            Path("/opt/homebrew/Cellar/opencode-v2").glob("*/bin/opencode"),
            reverse=True,
        )
    )
    for candidate in candidates:
        if candidate.exists() and candidate.resolve() != wrapper:
            return str(candidate)
    return None


def precreate_session(real_opencode: str, body: dict) -> tuple[bool, str]:
    payload = json.dumps(body)
    result = None
    for attempt in range(2):
        try:
            result = subprocess.run(
                [real_opencode, "api", "POST", "/api/session", "-d", payload],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                timeout=20,
                check=False,
            )
            if result.returncode == 0:
                return True, ""
        except (OSError, subprocess.TimeoutExpired) as exc:
            result = None
            detail = str(exc)
        if attempt == 0:
            try:
                subprocess.run(
                    [real_opencode, "service", "start"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass
    if result is not None:
        return False, (result.stderr or result.stdout or "").strip()[:300]
    return False, detail


def main(argv: list[str]) -> None:
    real = real_opencode_path()
    if real is None:
        sys.stderr.write("opencode-guard: real opencode binary not found\n")
        raise SystemExit(127)

    session_id = session_id_from_args(argv)
    if "--standalone" in argv and session_id:
        raw_config = os.environ.get("OPENCODE_CONFIG_CONTENT")
        config = None
        if raw_config:
            try:
                parsed = json.loads(raw_config)
                if isinstance(parsed, dict):
                    config = parsed
            except json.JSONDecodeError:
                config = None
        if config is not None:
            body = build_session_body(session_id, config, os.getcwd())
            if body is not None:
                ok, detail = precreate_session(real, body)
                if not ok:
                    sys.stderr.write(
                        "opencode-guard: could not pre-bind session model "
                        f"({detail}); launching OpenCode normally\n"
                    )

    os.execv(real, [real, *argv])


if __name__ == "__main__":
    main(sys.argv[1:])
