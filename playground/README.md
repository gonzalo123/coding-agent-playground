# Playground backend

FastAPI backend that creates one sandbox container per workspace (Docker Engine API), proxies
the sandbox worker API under `/api` (including the SSE relay) and publishes each preview through
an nginx gateway on ports 8101-8105. A React UI (`playground/frontend`) is served by nginx. Docker Swarm deployment: see [SWARM.md](SWARM.md).

> **WARNING (known, accepted PoC limitation).** There is NO isolation from the host and NO
> authentication on the API. A sandbox reaches the host-published ports (`host.docker.internal:8000`
> and `:8101-8105` on Docker Desktop) and, forging `Host: localhost` (bypasses TrustedHost), can list
> and read other workspaces. Not suitable for real multi-user use; local demos only.

## Start

```sh
cp .env.example .env      # add provider credentials (see below)
docker compose up --build -d
curl -s http://127.0.0.1:8000/api/health
curl -s -X POST http://127.0.0.1:8000/api/workspaces      # 202, workspace in CREATING
curl -s http://127.0.0.1:8000/api/workspaces               # wait for status READY
# preview: http://localhost:8101 (8102... for the next workspaces)
```

At most 5 workspaces can exist at once (one per preview port); the sixth `POST` returns 409.
Networks that intercept TLS: build the sandbox image once with the CA as a build secret
(`docker build --secret id=extra_ca,src=ca.pem -f sandbox/Dockerfile -t coding-agent-playground-sandbox:dev .`);
`docker compose up --build` then reuses the cached layers.

Tests: `uv sync --frozen --all-packages && cd playground/backend && uv run pytest` (no Docker);
`RUN_DOCKER_TESTS=1 uv run pytest -m docker` runs the real stack (it overwrites and then restores
the root `.env`; set `SANDBOX_EXTRA_CA` as above if needed).

## Frontend

React + TypeScript + Tailwind (pnpm) in `playground/frontend`, served by the `playground-frontend`
container (nginx), which also proxies `/api` to the backend (SSE without buffering). After
`docker compose up --build -d` open **`http://localhost:8080`** (`FRONTEND_PORT`). Use `localhost`,
not `127.0.0.1`: the preview gateway only allows `PLAYGROUND_ORIGIN` (default
`http://localhost:<FRONTEND_PORT>`) in `frame-ancestors`. If you change `FRONTEND_PORT`, also set
`PLAYGROUND_ORIGIN` in `.env`. Behind TLS interception, build the image once with
`docker build --secret id=extra_ca,src=ca.pem -t codingagentplayground-playground-frontend playground/frontend`.

Development: `cd playground/frontend && pnpm install && pnpm dev` (Vite on 5173, `/api` proxied to
`127.0.0.1:8000`). For the preview iframe to work, set `PLAYGROUND_ORIGIN=http://localhost:5173` in
`.env` and recreate `preview-gateway` (`docker compose up -d preview-gateway`), then open
`http://localhost:5173`. Tests: `pnpm test`; build and typecheck: `pnpm build`.

Agent chat messages are rendered as safe Markdown (`react-markdown` + GFM; no raw HTML, no images, only
http/https/mailto links; blocked links are shown as plain text and valid ones show their destination in
the `title`). This deliberately departs from spec 05, which kept agent text as plain
text; user messages, tool output, diff and logs remain plain text.

## Credentials

Compose passes `.env` to the backend, and the backend passes only these variables to each sandbox
(when defined and not empty): `CLAUDE_CODE_USE_BEDROCK`, `AWS_REGION`, `AWS_ACCESS_KEY_ID`,
`AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `ANTHROPIC_MODEL`, `ANTHROPIC_API_KEY`. With
`ANTHROPIC_API_KEY`, remove `CLAUDE_CODE_USE_BEDROCK`. **Code running in the sandbox (including
the agent through its shell) can read these credentials**: use short-lived STS credentials with
minimal privileges.

**`AWS_PROFILE` (compose only).** Instead of the three keys you can set `AWS_PROFILE=<profile>` in
`.env` and start the stack with `docker compose -f compose.yaml -f compose.aws.yaml up --build -d`
(or `COMPOSE_FILE=compose.yaml:compose.aws.yaml` in `.env`); without `compose.aws.yaml` nothing is
mounted. That file mounts `${AWS_CONFIG_DIR:-$HOME/.aws}` (use an absolute path) **read-only in
`playground-backend` only**, never in a sandbox, the gateway or the frontend. When creating each
workspace the backend resolves the profile with botocore (SSO, assume-role, `credential_process`)
and passes the sandbox only `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` and
`AWS_REGION` (from the profile, unless set in `.env`); the sandbox never gets `AWS_PROFILE` or
`~/.aws`. Explicit keys in `.env` take priority. If the profile does not resolve, the workspace
ends in `FAILED` ("Failed to resolve AWS credentials"); the detail is only in the backend log.
Consequences: **the backend, root-equivalent through `docker.sock`, sees your `~/.aws` (read-only)**;
the sandbox receives temporary credentials that **the agent can read**; they expire, and workspaces
already created keep the old ones (create a new workspace after renewing your login). Because the
mount is read-only, botocore cannot rewrite its SSO/CLI caches (not tested with SSO): an SSO token that needs refreshing
must be renewed on the host first (`aws sso login`). Resolution times out after 30 s (workspace `FAILED`).
A `credential_process` that depends on binaries that are not in the backend image will not work.
`docker inspect` / `docker service inspect` of a sandbox shows the credentials (the `Env` travels in the
spec), also with a profile; they expire. **Swarm mode (`stack.yml`) does not support
`AWS_PROFILE`** in this change: nothing is mounted there; use explicit keys.

## Security notes

- **The Docker socket is privileged.** `playground-backend` mounts `/var/run/docker.sock`, which is
  equivalent to root on the host, and runs as root inside its container for that reason. Only that
  container mounts it (not the gateway, not the sandboxes). This is for local demos only; the API
  has no authentication.
- Each sandbox runs with the image user (not root), `--cap-drop=ALL`, `no-new-privileges`, 2 GB
  memory (no swap), 2 CPUs, 512 pids, no volumes and no published ports. Image, limits and
  network are fixed by the manager; the API cannot change them.
- One bridge network per workspace (`cap-<id>`) shared by its sandbox, the backend and the
  gateway, so two sandboxes cannot reach each other. The backend API (`python -m app.serve`) and
  the gateway (`15-listen-ip.sh`) listen only on their ingress (compose) network address, never
  on the `cap-*` addresses, so a sandbox cannot reach the Playground API or the previews of other
  workspaces (checked from inside a sandbox by `test_sandbox_cannot_reach_backend_or_other_workspaces`).
  The worker API additionally requires a per-workspace token (`WORKER_TOKEN`, generated by the
  manager and mandatory in the worker) on everything except `/health`. The token is in the
  sandbox environment, so code in the sandbox can read it.
- The API validates the `Host` header (`ALLOWED_HOSTS`, default
  `playground-backend,localhost,127.0.0.1`). Docker error details go to the backend log only.
- Outbound network access from the sandbox is **not** restricted (it needs Internet for inference
  and dependencies).
- The workspace state is in memory: on backend start and stop every labelled resource is removed.

If the container cannot use the Docker socket on your system, add `group_add` with the socket
GID to the `playground-backend` service.

## Cleanup

```sh
docker compose down -v --remove-orphans
docker rm -f $(docker ps -aq --filter label=com.coding-agent-playground.managed=true)
docker network rm $(docker network ls -q --filter label=com.coding-agent-playground.managed=true)
```
