# Sourced by the hook scripts in this folder. Reads the hook's JSON input once.
# Desktop-app worktree sessions run hooks from the main checkout ($CLAUDE_PROJECT_DIR), so the
# checkout the session works in comes from the input's `cwd`. Works with macOS's bash 3.2.
# Run by hand there is no input: a terminal is skipped here; other shells pass </dev/null, or `cat` waits.
HOOK_INPUT=""
[ -t 0 ] || HOOK_INPUT="$(cat 2>/dev/null || true)"

# Prints the session's working directory from the hook input; empty if absent.
hook_cwd() {
  if command -v jq >/dev/null 2>&1; then
    printf '%s' "$HOOK_INPUT" | jq -r '.cwd // empty' 2>/dev/null
  else
    printf '%s' "$HOOK_INPUT" | sed -n 's/.*"cwd"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p'
  fi
}

# Git top level of the session's checkout, else $CLAUDE_PROJECT_DIR, else the current directory.
checkout_root() {
  local dir
  dir="$(hook_cwd)"
  git -C "${dir:-$PWD}" rev-parse --show-toplevel 2>/dev/null || printf '%s' "${CLAUDE_PROJECT_DIR:-$PWD}"
}
