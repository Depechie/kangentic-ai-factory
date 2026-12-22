#!/usr/bin/env bash
# On-demand container runner for project-local agent skills.
# Nothing is installed on the host: cloning and helper scripts run in an
# ephemeral devcontainer image with this project mounted at /work.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${SKILL_BOX_IMAGE:-mcr.microsoft.com/devcontainers/typescript-node:22-bookworm}"

if ! command -v docker >/dev/null 2>&1; then
  echo "docker is required for skill-box.sh" >&2
  exit 1
fi

run_box() {
  docker run --rm \
    --user "$(id -u):$(id -g)" \
    -e HOME=/tmp \
    -v "$ROOT":/work \
    -w /work \
    "$IMAGE" \
    bash -lc "$1"
}

cmd="${1:-help}"
shift || true

case "$cmd" in
  fetch)
    name="${1:-diagram-design}"
    ref="${2:-main}"
    case "$name" in
      diagram-design)
        repo="https://github.com/cathrynlavery/diagram-design.git"
        subpath="skills/diagram-design"
        ;;
      *)
        echo "Unknown skill: $name (known: diagram-design)" >&2
        exit 2
        ;;
    esac

    run_box "set -euo pipefail
      tmp=\$(mktemp -d)
      trap 'rm -rf \"\$tmp\"' EXIT
      git clone --depth 1 --branch '$ref' '$repo' \"\$tmp/repo\" >/dev/null 2>&1
      rm -rf '/work/.opencode/skills/$name'
      mkdir -p '/work/.opencode/skills'
      cp -R \"\$tmp/repo/$subpath\" '/work/.opencode/skills/$name'
      git -C \"\$tmp/repo\" rev-parse HEAD > '/work/.opencode/skills/$name/.upstream-commit'
      printf '%s\n' '$ref' > '/work/.opencode/skills/$name/.upstream-ref'
      printf 'Installed $name (%s @ %s)\n' '$ref' \"\$(cat '/work/.opencode/skills/$name/.upstream-commit')\""
    ;;

  check)
    file="${1:?usage: skill-box.sh check <file>}"
    run_box "python3 .opencode/skills/diagram-design/scripts/self_check.py '$file'"
    ;;

  geometry)
    file="${1:?usage: skill-box.sh geometry <file>}"
    run_box "python3 .opencode/skills/diagram-design/scripts/verify_geometry.py '$file'"
    ;;

  python)
    [ "$#" -ge 1 ] || { echo "usage: skill-box.sh python <script> [args...]" >&2; exit 2; }
    script="$1"
    shift
    args=""
    for a in "$@"; do
      args="$args $(printf '%q' "$a")"
    done
    run_box "python3 .opencode/skills/diagram-design/scripts/$script $args"
    ;;

  *)
    cat <<'USAGE'
Usage:
  scripts/skill-box.sh fetch [skill] [git-ref]   Fetch/update a project-local skill in an ephemeral container
  scripts/skill-box.sh check <diagram.html>      Run Diagram Design self_check.py in the container
  scripts/skill-box.sh geometry <diagram.html>   Run Diagram Design verify_geometry.py in the container
  scripts/skill-box.sh python <script> [args...] Run a Diagram Design helper script in the container

Environment:
  SKILL_BOX_IMAGE   Override the ephemeral container image
USAGE
    ;;
esac
