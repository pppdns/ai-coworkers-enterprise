#!/usr/bin/env bash
# SessionStart: one line when the shared development environment needs action; silent when it's fine.
# Checks that every service of the `coworkers-dev` stack is running (one-shot jobs may have exited 0)
# and that this checkout has the coding-agent MCP tokens.
source "$(dirname "$0")/common.sh"
root="$(checkout_root)"
cd "$root" || exit 0
start='docker compose -p coworkers-dev up -d --wait'
msgs=""

if ! command -v docker >/dev/null 2>&1; then
  msgs="Docker isn't installed, so the development tools can't run (README.md, Install)."
elif ! docker info >/dev/null 2>&1; then
  msgs="Docker isn't running: start it, then \`$start\`."
else
  down="$(
    { docker compose -p coworkers-dev config --services 2>/dev/null | sed 's/^/want /'
      docker compose -p coworkers-dev ps -a --format '{{.Service}} {{.State}} {{.ExitCode}}' 2>/dev/null | sed 's/^/have /'
    } | awk '$1=="want"{want[$2]=1} $1=="have"{ok[$2]=($3=="running" || ($3=="exited" && $4=="0"))}
             END{for (s in want) if (!ok[s]) printf "%s ", s}'
  )"
  [ -z "$down" ] || msgs="Not running in the shared coworkers-dev stack: ${down% }. Start it with \`$start\` (other worktrees share it; see AGENTS.md before resetting it)."
fi

[ -f "$root/.agents/mcp/.env" ] \
  || msgs="${msgs:+$msgs }No coding-agent MCP tokens in this checkout: run \`.agents/mcp/tokens.sh\` once the stack is up."

[ -z "$msgs" ] || echo "Environment: $msgs"
exit 0
