# check=skip=SecretsUsedInArgOrEnv
# (CHECKY_AUTH and CHECKY_AUTH_STATE are a switch and a file path, no secret: the secrets are in app.env.)
# The public dashboard: the Next.js server and the Python command line it runs for a question.
# The same image runs `checky watch` as a second container (deploy/compose.yaml).
# Build from the repository root:  docker build -f deploy/Dockerfile -t checky .
# The data (boards, export, usage log) is not in the image; it is the volume /data (docs/adr/0227).

FROM node:22.22.0-bookworm-slim AS web
WORKDIR /app/dashboard
RUN npm install -g pnpm@11.19.0
COPY dashboard/package.json dashboard/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY dashboard/ ./
# The build reads no export: every page is rendered on request (force-dynamic).
RUN NEXT_TELEMETRY_DISABLED=1 pnpm build && pnpm prune --prod

FROM python:3.13.11-slim-bookworm AS py
COPY --from=ghcr.io/astral-sh/uv:0.9.17 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src/ src/
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.13.11-slim-bookworm
# Node is one binary; the Debian base of both images is the same.
COPY --from=web /usr/local/bin/node /usr/local/bin/node
# Git for `checky watch`, which fetches the clones on the volume (docs/adr/0243). The Ask page needs none.
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    # the clones on the volume may belong to another user than the one of the container
    && git config --system --add safe.directory '*'
RUN useradd --uid 10001 --create-home --home-dir /home/checky checky
WORKDIR /app
COPY --from=py /app/.venv /app/.venv
COPY config/ /app/config-deploy/
COPY deploy/models.yaml /app/config-deploy/models.yaml
COPY --from=web /app/dashboard/package.json /app/dashboard/next.config.ts /app/dashboard/
COPY --from=web /app/dashboard/.next /app/dashboard/.next
COPY --from=web /app/dashboard/node_modules /app/dashboard/node_modules
COPY --from=web /app/dashboard/public /app/dashboard/public
# The login page reads two font files at start, because nothing behind the login reaches it.
COPY --from=web /app/dashboard/src/fonts /app/dashboard/src/fonts

# What follows a verdict on a decision has a usage log and a budget per day of its own (docs/adr/0270).
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    CHECKY_ROOT=/app \
    CHECKY_CONFIG=/app/config-deploy \
    CHECKY_ASK_CMD='["/app/.venv/bin/checky","ask"]' \
    CHECKY_DATA=/data \
    CHECKY_BOARDS=/data/boards \
    CHECKY_RESULTS_DIR=/data/results \
    CHECKY_USAGE_LOG=/data/llm-usage.jsonl \
    CHECKY_REVIEW_USAGE_LOG=/data/review-usage.jsonl \
    CHECKY_REVIEW_BUDGET_ANTHROPIC_PER_DAY_USD=400 \
    CHECKY_REVIEW_BUDGET_TYPESAFE_PER_DAY_USD=400 \
    CHECKY_AUTH_STATE=/data/auth-state.json \
    CHECKY_TRIAGE_FILE=/data/triage.json \
    CHECKY_ENV_FILE=/nonexistent \
    CHECKY_AUTH=on \
    CHECKY_REUSE_SAVED_ONLY=1

USER 10001
WORKDIR /app/dashboard
EXPOSE 3000
CMD ["node", "node_modules/next/dist/bin/next", "start"]
