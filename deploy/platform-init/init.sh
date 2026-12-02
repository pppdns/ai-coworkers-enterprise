#!/bin/sh
# One-shot, on every start: create what's missing for the platform and Phoenix (M30, M12).
#  - random secrets in two volumes, never printed:
#      /phoenix-secrets   secret, admin_secret      (Phoenix; the bootstrap reads admin_secret)
#      /platform-secrets  redaction_key, secrets_key, console_key (the app; the bootstrap adds
#                         phoenix_api_key)
#  - the coworkers_platform role and database, and in it a phoenix schema owned by a phoenix role
#    that the platform role can't use.
# Runs in postgres:16-alpine as the postgres superuser of the shared server.
set -eu

APP_UID=10001  # the user in the app image (Dockerfile)

# gen FILE PREFIX: 32 random bytes as hex, behind PREFIX, unless FILE already holds a value.
gen() {
  if [ ! -s "$1" ]; then
    printf '%s%s' "$2" "$(od -An -tx1 -N32 /dev/urandom | tr -d ' \n')" > "$1.tmp"
    mv "$1.tmp" "$1"
    echo "created $1"
  fi
}

gen /phoenix-secrets/secret ""
gen /phoenix-secrets/admin_secret "a1"  # Phoenix wants a digit and a lowercase letter in it
chmod 0755 /phoenix-secrets
chmod 0444 /phoenix-secrets/secret /phoenix-secrets/admin_secret  # Phoenix runs as 65532

gen /platform-secrets/redaction_key ""
gen /platform-secrets/secrets_key ""  # the secrets store's AES-256 key (M12)
gen /platform-secrets/console_key ""  # signs the web console's sessions (R16)
chown -R "$APP_UID:$APP_UID" /platform-secrets
chmod 0700 /platform-secrets
chmod 0400 /platform-secrets/redaction_key /platform-secrets/secrets_key /platform-secrets/console_key

# On an empty volume, postgres first runs a temporary server on its Unix socket only, and its
# socket-based healthcheck passes meanwhile. Wait until it accepts TCP: initialization is done.
tries=0
until pg_isready -q -h "$PGHOST" -t 2; do
  tries=$((tries + 1))
  [ "$tries" -lt 150 ] || { echo "postgres never accepted TCP connections" >&2; exit 1; }
  sleep 2
done

psql -v ON_ERROR_STOP=1 -q \
  -v platform_pw="$PLATFORM_DB_PASSWORD" -v phoenix_pw="$PHOENIX_DB_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE coworkers_platform LOGIN'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'coworkers_platform') \gexec
SELECT 'CREATE ROLE phoenix LOGIN'
 WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'phoenix') \gexec
-- The Compose file is the source of the passwords, so set them on every start.
ALTER ROLE coworkers_platform PASSWORD :'platform_pw';
ALTER ROLE phoenix PASSWORD :'phoenix_pw';
SELECT 'CREATE DATABASE coworkers_platform OWNER coworkers_platform'
 WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'coworkers_platform') \gexec
REVOKE ALL ON DATABASE coworkers_platform FROM PUBLIC;
-- CREATE too: Phoenix runs CREATE SCHEMA IF NOT EXISTS, which Postgres checks even when
-- the schema exists. It lets the role add schemas, not use the platform's.
GRANT CONNECT, CREATE ON DATABASE coworkers_platform TO phoenix;
\connect coworkers_platform
CREATE SCHEMA IF NOT EXISTS phoenix AUTHORIZATION phoenix;
REVOKE ALL ON SCHEMA phoenix FROM PUBLIC;
-- Only the platform role (the owner) may use the platform's schema; not Phoenix.
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SQL
echo "platform database ready"
