# syntax=docker/dockerfile:1
# The platform app: one image, a role per container (S1). Built by docker compose.
FROM ghcr.io/astral-sh/uv:0.13.9 AS uv

FROM python:3.14.10-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
# Dependencies first, so code changes don't reinstall them.
COPY pyproject.toml uv.lock .python-version ./
COPY packages/platform/pyproject.toml packages/platform/
COPY packages/mcp-redmine/pyproject.toml packages/mcp-redmine/
COPY packages/mcp-gitea/pyproject.toml packages/mcp-gitea/
COPY packages/mcp-github/pyproject.toml packages/mcp-github/
COPY packages/mcp-linear/pyproject.toml packages/mcp-linear/
COPY packages/mcp-bookstack/pyproject.toml packages/mcp-bookstack/
COPY packages/mcp-mattermost/pyproject.toml packages/mcp-mattermost/
COPY packages/mcp-wikijs/pyproject.toml packages/mcp-wikijs/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package coworkers-platform --no-install-workspace
COPY packages/ packages/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package coworkers-platform --no-editable

FROM python:3.14.10-slim
# A fixed UID: platform-init gives this user the platform-secrets volume.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --link --from=build /app/.venv /app/.venv
# The built-in agents and policies (M41); the loader reads them here. The eval suites stay out
# (.dockerignore), and the team file is a setting, COWORKERS_TEAM_FILE (R12).
COPY --link agents/ /app/agents/
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    COWORKERS_CONFIG_DIR=/app/agents
USER 10001
ENTRYPOINT ["coworkers-platform"]
CMD ["--help"]
