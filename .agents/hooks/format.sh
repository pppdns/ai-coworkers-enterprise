#!/usr/bin/env bash
# PostToolUse (Edit|Write|MultiEdit): format the Python file the tool just wrote with ruff.
# Silent, and never blocks the edit: a file ruff can't parse is left for scripts/check to report.
source "$(dirname "$0")/common.sh"
file="$(printf '%s' "$HOOK_INPUT" | jq -r '.tool_input.file_path // empty' 2>/dev/null)"
case "$file" in *.py) ;; *) exit 0 ;; esac
[ -f "$file" ] || exit 0
root="$(git -C "$(dirname "$file")" rev-parse --show-toplevel 2>/dev/null)" || exit 0
[ -f "$root/pyproject.toml" ] || exit 0
# --force-exclude keeps ruff's exclude list (spike scripts, copied skills) in force for named files.
cd "$root" && uv run --no-sync --quiet ruff format --quiet --force-exclude "$file" >/dev/null 2>&1
exit 0
