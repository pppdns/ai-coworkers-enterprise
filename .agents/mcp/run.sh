#!/usr/bin/env bash
# Launch one coding-agent MCP server over stdio:
#   .agents/mcp/run.sh <gitea|redmine|redmine-community|bookstack|mattermost|playwright|postgres>
# Or print the HTTP headers for one served over HTTP: .agents/mcp/run.sh headers phoenix
# Every coding tool's MCP config calls this script, so versions and flags live in one place.
# Tokens come from .agents/mcp/.env (run .agents/mcp/tokens.sh first). See .agents/AGENTS.md.
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/../.." && pwd)"
if [[ "${1:-}" != playwright ]]; then
  [[ -f "$DIR/.env" ]] || { echo ".agents/mcp/.env missing: run .agents/mcp/tokens.sh" >&2; exit 1; }
  set -a; . "$DIR/.env"; set +a
fi

# Pinned versions. Bump deliberately; prefer releases at least a week old.
GITEA_MCP=docker.gitea.com/gitea-mcp-server:1.13.0
REDMINE_MCP=redmine-mcp-server==2.22.0
BOOKSTACK_MCP=bookstack-mcp@5.7.1
MATTERMOST_MCP=mcp-server-mattermost==0.6.1
PLAYWRIGHT_MCP=@playwright/mcp@0.0.85
TOOLBOX=us-central1-docker.pkg.dev/database-toolbox/toolbox/toolbox:1.18.0

case "${1:-}" in
  gitea)
    exec docker run -i --rm \
      -e GITEA_ACCESS_TOKEN -e GITEA_HOST=http://host.docker.internal:3000 -e GITEA_READONLY=true \
      "$GITEA_MCP" /app/gitea-mcp -t stdio ;;
  redmine)
    # The platform's own server (packages/mcp-redmine), read-only, as the admin key's account.
    # --isolated: its own cached environment, so the workspace's .venv is left alone.
    export REDMINE_URL=http://localhost:3080
    exec uv run --directory "$ROOT" --frozen --isolated --package coworkers-mcp-redmine coworkers-mcp-redmine ;;
  redmine-community)
    # Wiki pages, time entries, projects and the rest our server doesn't cover yet (MS4).
    export REDMINE_URL=http://localhost:3080 REDMINE_MCP_TRANSPORT=stdio REDMINE_MCP_READ_ONLY=true
    export ATTACHMENTS_DIR="$DIR/.attachments"
    exec uvx --from "$REDMINE_MCP" redmine-mcp-server ;;
  bookstack)
    export BOOKSTACK_BASE_URL=http://localhost:6875   # read-only unless BOOKSTACK_ENABLE_WRITE=true
    exec npx -y "$BOOKSTACK_MCP" ;;
  mattermost)
    # No read-only mode: the client asks before write tools (see .claude/settings.json).
    export MATTERMOST_URL=http://localhost:8065 MATTERMOST_LOG_LEVEL=WARNING
    exec uvx --from "$MATTERMOST_MCP" mcp-server-mattermost ;;
  playwright)
    exec npx -y "$PLAYWRIGHT_MCP" --isolated ;;
  postgres)
    # The platform's database as a read-only role, on the stack's network (Postgres has no host port).
    export POSTGRES_HOST=postgres POSTGRES_PORT=5432 POSTGRES_DATABASE=coworkers_platform \
      POSTGRES_USER=coworkers_platform_ro POSTGRES_PASSWORD="$POSTGRES_RO_PASSWORD"
    exec docker run -i --rm --network coworkers-dev_default \
      -e POSTGRES_HOST -e POSTGRES_PORT -e POSTGRES_DATABASE -e POSTGRES_USER -e POSTGRES_PASSWORD \
      "$TOOLBOX" --prebuilt postgres --stdio ;;
  headers)
    # For clients that take an HTTP server's headers from a command (Claude Code: headersHelper).
    [[ "${2:-}" == phoenix ]] || { echo "usage: .agents/mcp/run.sh headers phoenix" >&2; exit 2; }
    printf '{"Authorization": "Bearer %s"}\n' "$PHOENIX_MCP_API_KEY" ;;
  *)
    echo "usage: .agents/mcp/run.sh <gitea|redmine|redmine-community|bookstack|mattermost|playwright|postgres> | headers phoenix" >&2
    exit 2 ;;
esac
