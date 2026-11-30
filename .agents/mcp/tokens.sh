#!/usr/bin/env bash
# Mint API tokens for the coding-agent MCP servers and write them to .agents/mcp/.env (gitignored).
# Run after every `docker compose -p coworkers-dev up`; a reset (`down -v`) wipes the tokens.
# The four systems' tokens belong to the admin accounts from README.md. Re-running replaces them.
# The platform's two (MS0) are low-privilege: a read-only role in the platform's database and a
# Phoenix viewer's API key. They need the platform services up too.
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

# The platform's two come first: they fail when its services aren't up, and nothing is
# revoked yet then.
# --- Platform database: read-only role for the Postgres MCP server. The public schema only;
# Phoenix's schema (traces, which can hold restricted content) stays closed to it.
POSTGRES_RO_PASSWORD=$(openssl rand -hex 16)
docker exec -i coworkers-dev-postgres-1 psql -U mmuser -d coworkers_platform -v ON_ERROR_STOP=1 -q \
  -v pw="$POSTGRES_RO_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE coworkers_platform_ro LOGIN'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'coworkers_platform_ro') \gexec
ALTER ROLE coworkers_platform_ro PASSWORD :'pw';
ALTER ROLE coworkers_platform_ro SET default_transaction_read_only = on;
GRANT CONNECT ON DATABASE coworkers_platform TO coworkers_platform_ro;
GRANT USAGE ON SCHEMA public TO coworkers_platform_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO coworkers_platform_ro;
ALTER DEFAULT PRIVILEGES FOR ROLE coworkers_platform IN SCHEMA public GRANT SELECT ON TABLES TO coworkers_platform_ro;
SQL

# --- Phoenix: a viewer user (read-only in Phoenix's roles) with its own API key, for the Phoenix
# MCP server. Phoenix makes a new user change their password before anything else, so the
# script signs in and re-sets it; the server accepts the same one.
PHX=http://localhost:6006
PHX_EMAIL=dev-mcp@foo.example
PHX_ADMIN=$(docker exec coworkers-dev-phoenix-1 /usr/bin/python3.13 -c \
  'print(open("/run/phoenix-secrets/admin_secret").read().strip())')
PA=(-sf -H "Authorization: Bearer $PHX_ADMIN" -H 'Content-Type: application/json')
for id in $(curl "${PA[@]}" "$PHX/v1/users?limit=1000" | jq -r ".data[] | select(.email==\"$PHX_EMAIL\") | .id"); do
  curl "${PA[@]}" -X DELETE "$PHX/v1/users/$id" >/dev/null   # its old keys go with it
done
PHX_PW=$(openssl rand -hex 16)
curl "${PA[@]}" "$PHX/v1/users" -d "{\"user\":{\"email\":\"$PHX_EMAIL\",\"username\":\"$NAME\",\"role\":\"VIEWER\",\"auth_method\":\"LOCAL\",\"password\":\"$PHX_PW\"},\"send_welcome_email\":false}" >/dev/null
JAR=$(mktemp)
trap 'rm -f "$JAR"' EXIT
PC=(-sf -b "$JAR" -c "$JAR" -H 'Content-Type: application/json')
curl "${PC[@]}" "$PHX/auth/login" -d "{\"email\":\"$PHX_EMAIL\",\"password\":\"$PHX_PW\"}" >/dev/null
PATCH='mutation($p: String!) { patchViewer(input: {currentPassword: $p, newPassword: $p}) { __typename } }'
curl "${PC[@]}" "$PHX/graphql" -d "$(jq -n --arg q "$PATCH" --arg p "$PHX_PW" '{query: $q, variables: {p: $p}}')" >/dev/null
# A password change ends the user's sessions, so sign in again.
curl "${PC[@]}" "$PHX/auth/login" -d "{\"email\":\"$PHX_EMAIL\",\"password\":\"$PHX_PW\"}" >/dev/null
PHOENIX_MCP_API_KEY=$(curl "${PC[@]}" "$PHX/v1/user/api_keys" -d "{\"data\":{\"name\":\"$NAME\"}}" | jq -r .data.key)
curl "${PC[@]}" "$PHX/auth/logout" >/dev/null 2>&1 || true   # GET: Phoenix's logout refuses POST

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
HASH=$(docker exec -e S="$BOOKSTACK_TOKEN_SECRET" coworkers-dev-wiki-1 php -r 'echo password_hash(getenv("S"), PASSWORD_BCRYPT);')
docker exec -i coworkers-dev-wiki-db-1 mariadb -ubookstack -pbookstackpass bookstack <<SQL
DELETE FROM api_tokens WHERE name = '$NAME';
INSERT INTO api_tokens (name, token_id, secret, user_id, expires_at, created_at, updated_at)
VALUES ('$NAME', '$BOOKSTACK_TOKEN_ID', '$HASH', 1, '2099-12-31', NOW(), NOW());
SQL

for v in GITEA_TOKEN REDMINE_API_KEY MATTERMOST_TOKEN PHOENIX_MCP_API_KEY; do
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
POSTGRES_RO_PASSWORD=$POSTGRES_RO_PASSWORD
PHOENIX_MCP_API_KEY=$PHOENIX_MCP_API_KEY
EOF
echo "wrote .agents/mcp/$ENV_FILE (Gitea, Redmine, Mattermost, BookStack, platform database, Phoenix)"
