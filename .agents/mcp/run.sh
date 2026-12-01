#!/usr/bin/env bash
# Launch one coding-agent MCP server over stdio:
#   .agents/mcp/run.sh <gitea|redmine|redmine-community|bookstack|mattermost|playwright|postgres>
#   .agents/mcp/run.sh <seed-mattermost|seed-gitea|seed-redmine|seed-bookstack>  (no tokens needed)
# Since R8d every tool server reads the development seed's tools (dev/compose.yaml, ports 1xxxx).
# Or print the HTTP headers for one served over HTTP: .agents/mcp/run.sh headers phoenix
# Every coding tool's MCP config calls this script, so versions and flags live in one place.
# Tokens come from .agents/mcp/.env (run .agents/mcp/tokens.sh first). See .agents/AGENTS.md.
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/../.." && pwd)"
if [[ "${1:-}" != playwright && "${1:-}" != seed-* ]]; then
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
      -e GITEA_ACCESS_TOKEN -e GITEA_HOST=http://host.docker.internal:13000 -e GITEA_READONLY=true \
      "$GITEA_MCP" /app/gitea-mcp -t stdio ;;
  redmine)
    # The platform's own server (packages/mcp-redmine), read-only, as the admin key's account.
    # --isolated: its own cached environment, so the workspace's .venv is left alone.
    export REDMINE_URL=http://localhost:13080
    exec uv run --directory "$ROOT" --frozen --isolated --package coworkers-mcp-redmine coworkers-mcp-redmine ;;
  redmine-community)
    # Wiki pages, time entries, projects and the rest our server doesn't cover yet (MS4).
    export REDMINE_URL=http://localhost:13080 REDMINE_MCP_TRANSPORT=stdio REDMINE_MCP_READ_ONLY=true
    export ATTACHMENTS_DIR="$DIR/.attachments"
    exec uvx --from "$REDMINE_MCP" redmine-mcp-server ;;
  bookstack)
    export BOOKSTACK_BASE_URL=http://localhost:16875   # read-only unless BOOKSTACK_ENABLE_WRITE=true
    exec npx -y "$BOOKSTACK_MCP" ;;
  mattermost)
    # No read-only mode, and Claude Code allows its write tools without asking (.claude/settings.json):
    # the rule is to ask the user before posting. It writes as the seed's admin into the seed's chat.
    export MATTERMOST_URL=http://localhost:18065 MATTERMOST_LOG_LEVEL=WARNING
    exec uvx --from "$MATTERMOST_MCP" mcp-server-mattermost ;;
  playwright)
    exec npx -y "$PLAYWRIGHT_MCP" --isolated ;;
  seed-*)
    # The platform's own servers, read-only, against the development seed's tools (R7; the
    # coworkers-seed project, `scripts/seed up`). The seed's admin logins are dev constants
    # (packages/devseed/src/coworkers_devseed/stack.py), so each launch signs in for itself
    # and nothing goes stale after a reset.
    ADMIN=sysadmin ADMIN_PW='Seed-Admin-2026!'
    up() { curl -s -o /dev/null --max-time 5 "$1" || { echo "the seed's $2 isn't up: run scripts/seed up $2" >&2; exit 1; }; }
    run_ours() { exec uv run --directory "$ROOT" --frozen --isolated --package "coworkers-mcp-$1" "coworkers-mcp-$1"; }
    case "$1" in
      seed-redmine)
        export REDMINE_URL=http://localhost:13080; up "$REDMINE_URL" redmine
        REDMINE_API_KEY=$(curl -sf -u "$ADMIN:$ADMIN_PW" "$REDMINE_URL/my/account.json" | jq -r .user.api_key)
        export REDMINE_API_KEY
        run_ours redmine ;;
      seed-gitea)
        export GITEA_URL=http://localhost:13000; up "$GITEA_URL" gitea
        # A token per launch, never deleted: revoking one would break other sessions' servers.
        GITEA_TOKEN=$(curl -sf -u "$ADMIN:$ADMIN_PW" -H 'Content-Type: application/json' \
          "$GITEA_URL/api/v1/users/$ADMIN/tokens" \
          -d "{\"name\":\"seed-mcp-$(date +%s)-$$\",\"scopes\":[\"read:repository\",\"read:user\",\"read:organization\",\"read:issue\"]}" | jq -r .sha1)
        export GITEA_TOKEN
        run_ours gitea ;;
      seed-bookstack)
        # The admin's fixed dev token (admins.py).
        export BOOKSTACK_URL=http://localhost:16875; up "$BOOKSTACK_URL" bookstack
        export BOOKSTACK_TOKEN=seedadmintokenid0000000000000001:seedadmintokensecret000000000001
        run_ours bookstack ;;
      seed-mattermost)
        # Reads as one person (MATTERMOST_AS); Mattermost has no account that sees every place.
        export MATTERMOST_URL=http://localhost:18065 MATTERMOST_TEAM=meterwise; up "$MATTERMOST_URL" mattermost
        export MATTERMOST_AS="${SEED_MATTERMOST_AS:-rosa.lindqvist}"
        MATTERMOST_TOKEN=$(curl -sf -i "$MATTERMOST_URL/api/v4/users/login" \
          -d "{\"login_id\":\"$ADMIN\",\"password\":\"$ADMIN_PW\"}" | tr -d '\r' | awk 'tolower($1)=="token:" {print $2}')
        export MATTERMOST_TOKEN
        run_ours mattermost ;;
      *) echo "no such seed server: $1" >&2; exit 2 ;;
    esac ;;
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
    echo "usage: .agents/mcp/run.sh <gitea|redmine|redmine-community|bookstack|mattermost|playwright|postgres|seed-<tool>> | headers phoenix" >&2
    exit 2 ;;
esac
