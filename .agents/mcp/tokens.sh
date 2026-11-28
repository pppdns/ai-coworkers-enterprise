#!/usr/bin/env bash
# Mint API tokens for the coding-agent MCP servers and write them to .agents/mcp/.env (gitignored).
# Run after every `docker compose -p takehome up`; a reset (`down -v`) wipes the tokens.
# All tokens belong to the admin accounts from README.md. Re-running replaces them.
# Side effect: enables personal access tokens in Mattermost (off in the seed).
set -euo pipefail

cd "$(dirname "$0")"
ENV_FILE=.env
NAME=dev-mcp
PASS='Foo-Admin-2026!'
GITEA=http://localhost:3000
MM=http://localhost:8065
REDMINE=http://localhost:3080

need() { command -v "$1" >/dev/null || { echo "missing: $1" >&2; exit 1; }; }
need curl; need jq; need docker; need openssl

# --- Gitea: read-only scopes; the MCP server also runs with GITEA_READONLY.
GA=(-sf -u "foo-admin:$PASS")
curl "${GA[@]}" -X DELETE "$GITEA/api/v1/users/foo-admin/tokens/$NAME" >/dev/null 2>&1 || true
GITEA_TOKEN=$(curl "${GA[@]}" -H 'Content-Type: application/json' \
  -d "{\"name\":\"$NAME\",\"scopes\":[\"read:repository\",\"read:issue\",\"read:user\",\"read:organization\",\"read:notification\",\"read:misc\"]}" \
  "$GITEA/api/v1/users/foo-admin/tokens" | jq -r .sha1)

# --- Redmine: the admin's API key is part of the seed, so it survives resets.
REDMINE_API_KEY=$(curl -sf -u "admin:$PASS" "$REDMINE/users/current.json" | jq -r .user.api_key)

# --- Mattermost: personal access token for admin.
SESSION=$(curl -sf -i -X POST "$MM/api/v4/users/login" -d "{\"login_id\":\"admin\",\"password\":\"$PASS\"}" \
  | awk -F': ' 'tolower($1)=="token"{print $2}' | tr -d '\r')
MA=(-sf -H "Authorization: Bearer $SESSION")
curl "${MA[@]}" -X PUT "$MM/api/v4/config/patch" -d '{"ServiceSettings":{"EnableUserAccessTokens":true}}' >/dev/null
MM_USER=$(curl "${MA[@]}" "$MM/api/v4/users/me" | jq -r .id)
for id in $(curl "${MA[@]}" "$MM/api/v4/users/$MM_USER/tokens?per_page=200" | jq -r ".[] | select(.description==\"$NAME\") | .id"); do
  curl "${MA[@]}" -X POST "$MM/api/v4/users/tokens/revoke" -d "{\"token_id\":\"$id\"}" >/dev/null
done
MATTERMOST_TOKEN=$(curl "${MA[@]}" -X POST "$MM/api/v4/users/$MM_USER/tokens" -d "{\"description\":\"$NAME\"}" | jq -r .token)
curl "${MA[@]}" -X POST "$MM/api/v4/users/logout" >/dev/null || true

# --- BookStack: no API to create tokens, so insert one for admin (user 1) with a bcrypt secret.
BOOKSTACK_TOKEN_ID=$(openssl rand -hex 16)
BOOKSTACK_TOKEN_SECRET=$(openssl rand -hex 16)
HASH=$(docker exec -e S="$BOOKSTACK_TOKEN_SECRET" takehome-wiki-1 php -r 'echo password_hash(getenv("S"), PASSWORD_BCRYPT);')
docker exec -i takehome-wiki-db-1 mariadb -ubookstack -pbookstackpass bookstack <<SQL
DELETE FROM api_tokens WHERE name = '$NAME';
INSERT INTO api_tokens (name, token_id, secret, user_id, expires_at, created_at, updated_at)
VALUES ('$NAME', '$BOOKSTACK_TOKEN_ID', '$HASH', 1, '2099-12-31', NOW(), NOW());
SQL

for v in GITEA_TOKEN REDMINE_API_KEY MATTERMOST_TOKEN; do
  [[ -n "${!v}" && "${!v}" != null ]] || { echo "failed to get $v" >&2; exit 1; }
done

umask 077
cat >"$ENV_FILE" <<EOF
# Written by .agents/mcp/tokens.sh. Local dev tokens only; never commit.
GITEA_ACCESS_TOKEN=$GITEA_TOKEN
REDMINE_API_KEY=$REDMINE_API_KEY
MATTERMOST_TOKEN=$MATTERMOST_TOKEN
BOOKSTACK_TOKEN_ID=$BOOKSTACK_TOKEN_ID
BOOKSTACK_TOKEN_SECRET=$BOOKSTACK_TOKEN_SECRET
EOF
echo "wrote .agents/mcp/$ENV_FILE (Gitea, Redmine, Mattermost, BookStack)"
