# Build from the repo root: docker build -f sandbox/Dockerfile -t sandbox:dev .

# --- Stage 1: worker virtualenv -------------------------------------------
FROM python:3.13-slim AS worker-venv
COPY --from=ghcr.io/astral-sh/uv:0.9.29 /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/worker/.venv UV_PYTHON_DOWNLOADS=never
COPY . /src
WORKDIR /src
RUN uv sync --frozen --package sandbox --no-dev

# --- Stage 2: runtime image -----------------------------------------------
FROM python:3.13-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends git curl tini ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Node.js (pinned) copied from the official multi-arch image, pnpm and uv pinned.
COPY --from=node:22.22.0-slim /usr/local/bin/node /usr/local/bin/node
COPY --from=node:22.22.0-slim /usr/local/lib/node_modules /usr/local/lib/node_modules
# Optional build secret `extra_ca`: a PEM bundle for networks that intercept TLS
# (docker build --secret id=extra_ca,src=ca.pem ...). Never stored in the image.
RUN --mount=type=secret,id=extra_ca,required=false \
    if [ -f /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi \
 && ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && npm install -g pnpm@11.1.1 \
 && npm cache clean --force
COPY --from=ghcr.io/astral-sh/uv:0.9.29 /uv /uvx /usr/local/bin/

RUN useradd --uid 10001 --create-home --home-dir /home/sandbox --shell /usr/sbin/nologin sandbox \
 && mkdir -p /workspace && chown sandbox:sandbox /workspace

# Worker code: owned by root, not writable by the sandbox user.
COPY --from=worker-venv /opt/worker/.venv /opt/worker/.venv
COPY sandbox/worker /opt/worker/worker

ENV HOME=/home/sandbox \
    LANG=C.UTF-8 \
    PYTHONPATH=/opt/worker \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH=/opt/worker/.venv/bin:/usr/local/bin:/usr/bin:/bin

# The application, with its dependencies already installed (the `setup` of .workspace.yaml).
USER sandbox
COPY --chown=sandbox:sandbox examples/task-tracker /workspace/app
RUN --mount=type=secret,id=extra_ca,required=false,uid=10001 \
    if [ -f /run/secrets/extra_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/extra_ca; fi \
 && cd /workspace/app/backend && uv sync --frozen \
 && cd /workspace/app/frontend && pnpm install --frozen-lockfile

WORKDIR /workspace
EXPOSE 9000 5173
HEALTHCHECK --interval=10s --timeout=3s --start-period=60s --retries=3 \
  CMD curl -f http://127.0.0.1:9000/health || exit 1

ENTRYPOINT ["tini", "--"]
CMD ["uvicorn", "worker.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "9000"]
