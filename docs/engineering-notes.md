# Coding Agent Playground engineering notes

These notes cover setup, architecture and validation of the original PoC. Shell commands use the repository root as the starting directory. The [article](../README.md) includes a subsequent browser demo with Bedrock.

A proof of concept of an interactive, agentic development environment built on the
[Claude Agent SDK](https://github.com/anthropics/claude-agent-sdk-python). You create a
workspace (an isolated container with a small Python + React application), chat with an agent that
edits the real code, answer the clarifying questions the model generates (`AskUserQuestion`),
watch the result through hot reload in an iframe and inspect the Git diff.

> **Read this first: known and accepted limitations of this PoC.**
>
> - On Docker Desktop, a sandbox can reach host-published services. The host-header check does not provide access control.
> - **The API has NO authentication.** Anyone who can reach port 8000 (or the UI) can create
>   workspaces and run an agent with your provider credentials, and a workspace can list and read
>   the others.
> - **It is NOT suitable for real multi-user use.** Local demos only.
> - **The agent can read the provider credentials and the worker token** (they are in the sandbox
>   environment, and the agent has a shell).
> - **Egress is open**, including the cloud metadata endpoint (IMDS) of the host or VM.
> - The Docker socket is mounted in the backend: it is root-equivalent on the host.
> - Swarm mode relies on `enable_icc=false` on `docker_gwbridge` to keep a sandbox away from the
>   backend and gateway; that dependency was **not tested** in Swarm. The backend credentials are
>   visible with `docker service inspect`. Swarm was verified on a **single node** (Docker Desktop) only.
>
> Details in [Known limitations](#known-limitations) and [Security considerations](#security-considerations).

![Playground with the grilling form](images/03-grilling-form.png)

*Screenshots in this README were taken by Playwright against the **deterministic test agent**
(a script, not Claude). The real-model run is described in [Validation status](#validation-status).*

## Objectives

- Show what the Claude Agent SDK gives you for building an interactive coding environment, and what
  you still have to build around it (see [What Claude Agent SDK provides, and what we had to build](#what-claude-agent-sdk-provides-and-what-we-had-to-build)).
- Keep it small and readable: one worker, one manager, one UI, one demo application.
- Be reproducible: `docker compose up --build` and open a URL.

## Architecture

```mermaid
flowchart LR
    Browser["Browser<br/>React UI + preview iframe"]
    subgraph Host["Docker host (compose)"]
        FE["playground-frontend<br/>nginx :8080"]
        BE["playground-backend<br/>FastAPI :8000<br/>Docker socket"]
        GW["preview-gateway<br/>nginx"]
        EDGE["preview-edge<br/>nginx stream :8101-8105"]
        subgraph S1["sandbox-8101 (network cap-ws1)"]
            W1["worker :9000<br/>ClaudeSDKClient"]
            A1["app: backend + Vite :5173"]
        end
        subgraph S2["sandbox-8102 (network cap-ws2)"]
            W2["worker :9000"]
            A2["app: backend + Vite :5173"]
        end
    end
    Provider["Bedrock / Anthropic API"]
    Browser -->|"/api, SSE"| FE --> BE
    BE -->|"Docker API: create / remove"| S1
    BE -->|"HTTP + SSE relay, bearer token"| W1
    BE --> W2
    Browser -->|"iframe localhost:8101"| EDGE --> GW -->|"proxy + HMR WebSocket"| A1
    GW --> A2
    W1 -->|inference| Provider
    W2 -->|inference| Provider
```

- **Playground** (`playground/`): React UI (nginx), FastAPI backend that creates one sandbox
  container per workspace through the Docker Engine API, relays the worker's HTTP and SSE API, and
  an nginx gateway that publishes each preview on its own port (8101-8105).
- **Sandbox** (`sandbox/`): image with Python, Node, uv and pnpm, a copy of `examples/task-tracker/`
  and the worker (FastAPI) that owns the SDK session, starts the application services and computes
  the Git diff.
- **Demo application** (`examples/task-tracker/`): FastAPI + React/Vite, described by `.workspace.yaml`.

**Swarm variant** (`stack.yml`, [playground/SWARM.md](../playground/SWARM.md)): with
`SANDBOX_BACKEND=swarm` each sandbox is a one-replica Swarm service. The backend, gateway and
frontend are services of the stack `cap`; five fixed overlay networks `cap-slot-8101..8105` connect
the backend and gateway to the sandbox of each slot, and a `cap-control` network links frontend and
backend. `preview-edge` is not used: ports are published in host mode.

```mermaid
flowchart LR
    Browser --> FE["frontend service"] --> BE["backend service<br/>SANDBOX_BACKEND=swarm"]
    Browser -->|"8101-8105 (host mode)"| GW["gateway service"]
    BE -->|"create_service"| SW[("Swarm manager")]
    SW --> SB1["sandbox-8101 service<br/>overlay cap-slot-8101"]
    SW --> SB2["sandbox-8102 service<br/>overlay cap-slot-8102"]
    BE -->|"worker API"| SB1
    GW --> SB1
    GW --> SB2
```

## Requirements

- Docker with Compose v2 (tested with Docker Engine 29.10.1 on Docker Desktop, macOS).
- Credentials for a model provider: AWS Bedrock or the Anthropic API (see below). Without them
  everything starts, but a prompt ends with an authentication error from the agent.
- For the tests: [uv](https://docs.astral.sh/uv/) and [pnpm](https://pnpm.io/) (pnpm 11.1.1,
  Node 22.13+ or 24 on the host).
- Architecture: built and tested only on **linux/arm64** (Docker Desktop on Apple silicon). No
  claim is made about linux/amd64.

## AWS Bedrock configuration

Bedrock is the default (`CLAUDE_CODE_USE_BEDROCK=1` in `.env.example`). Put short-lived STS
credentials with minimal privileges in `.env`:

```sh
CLAUDE_CODE_USE_BEDROCK=1
AWS_REGION=eu-west-1
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_SESSION_TOKEN=...
ANTHROPIC_MODEL=          # optional; a Bedrock model id or inference profile
```

Alternatively set `AWS_PROFILE=<profile>` (and, if it is not `$HOME/.aws`, `AWS_CONFIG_DIR=/abs/path`)
instead of the keys, compose mode only, and start the stack with the opt-in file that mounts
it (`~/.aws` is not mounted otherwise):

```sh
docker compose -f compose.yaml -f compose.aws.yaml up --build -d   # or COMPOSE_FILE=compose.yaml:compose.aws.yaml in .env
```

The backend mounts that directory **read-only** (it is root-equivalent through `docker.sock`, so it sees your `~/.aws`), resolves the profile (SSO,
assume-role, `credential_process`) to temporary credentials when each workspace is created, and
gives the sandbox only `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` and
`AWS_REGION`: **the agent can read those temporary credentials**, but never sees the profile or
`~/.aws`. Explicit keys take priority. The credentials expire and existing workspaces keep the old
ones; with SSO, run `aws sso login` on the host first (the mount is read-only, so the backend
probably cannot refresh its cache; not tested). Resolution times out after 30 s (the workspace
fails with "Failed to resolve AWS credentials"). A `credential_process` that depends on binaries that are not in the
backend image will not work. `docker inspect` / `docker service inspect` of a sandbox shows the
credentials (the `Env` travels in the container/service spec), with a profile too; they expire. **Swarm mode (`stack.yml`) does not support `AWS_PROFILE`**; use keys.

Do not commit `.env` (it is in `.gitignore`). The backend forwards only this allowlist to each
sandbox: `CLAUDE_CODE_USE_BEDROCK`, `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`,
`AWS_SESSION_TOKEN`, `ANTHROPIC_MODEL`, `ANTHROPIC_API_KEY`. **Code running in the sandbox, including the agent
through its shell, can read them.**

## Anthropic API configuration (alternative)

Remove `CLAUDE_CODE_USE_BEDROCK` from `.env` and set `ANTHROPIC_API_KEY=...`. Same warning: the
sandbox can read the key.

## Installation and startup

```sh
cp .env.example .env      # add credentials
docker compose up --build
# open http://localhost:8080
```

![Initial screen](images/01-initial.png)

![A workspace with the Task Tracker preview](images/02-preview.png)

*Both screenshots were taken with the deterministic test agent environment, not with Claude.*

Use `localhost`, not `127.0.0.1`: the preview gateway only lets `PLAYGROUND_ORIGIN` (default
`http://localhost:<FRONTEND_PORT>`) embed the previews. If port 8080 is taken, set `FRONTEND_PORT`
and `PLAYGROUND_ORIGIN` in `.env`. The Playground listens on `127.0.0.1` only.

Behind a network that intercepts TLS (a corporate proxy), `docker compose up --build` fails while
installing npm packages. Build the images once with the CA as a build secret (it is not stored in
the images) and compose reuses the cached layers:

```sh
docker build --secret id=extra_ca,src=ca.pem -f sandbox/Dockerfile -t coding-agent-playground-sandbox:dev .
docker build --secret id=extra_ca,src=ca.pem -t codingagentplayground-playground-frontend playground/frontend
```

At most 5 workspaces exist at once (one per preview port); the sixth is rejected with
"Maximum number of workspaces reached (5)".

## Cleanup

```sh
docker compose down -v --remove-orphans
# anything left over, by label:
docker rm -f $(docker ps -aq --filter label=com.coding-agent-playground.managed=true)
docker network rm $(docker network ls -q --filter label=com.coding-agent-playground.managed=true)
# images
docker rmi coding-agent-playground-sandbox:dev
```

On start and stop the backend removes every labelled resource it finds.

## Workspace lifecycle

`POST /api/workspaces` returns `202` with the workspace in `CREATING`. The backend then creates a
dedicated bridge network `cap-<id>`, starts `sandbox-<port>` (non-root user, `--cap-drop=ALL`,
`no-new-privileges`, 2 GB memory without swap, 2 CPUs, 512 pids, no volumes, no published ports),
and attaches the backend and gateway to that network. Inside, the worker runs `git init` and
commits the baseline, runs the `setup` commands of `.workspace.yaml`, starts the application
services, waits until they are healthy, connects the SDK client and reports `READY`.

The backend polls the worker's `/state`; statuses are `CREATING`, `STARTING`, `READY`, `RUNNING`,
`WAITING_FOR_USER`, `FAILED` and `STOPPED`. `DELETE /api/workspaces/{id}` removes the container
and network and frees the preview port. Workspace state is in memory only: restarting the backend
removes all workspaces.

## ClaudeSDKClient

The worker creates **one `ClaudeSDKClient` per workspace** and keeps it connected for the whole
life of the sandbox. Each prompt is a `client.query()` followed by consuming `receive_response()`;
because the client is the same, context is preserved between prompts (scenario D). Options
(`sandbox/worker/agent.py`): `cwd` is the application directory, `tools` restricts the available
tools to Read, Glob, Grep, Edit, Write, Bash and AskUserQuestion, `allowed_tools=[]` so that
`can_use_tool` decides every call, `setting_sources=[]` (no user or project settings, hooks or
skills), no MCP servers, `max_turns` 40, and the Claude Code preset system prompt with an appended
instruction block. A watchdog interrupts a run after 900 s.

## AskUserQuestion: interactive grilling

`AskUserQuestion` is a tool the model calls to ask the user structured questions. The SDK routes it
to the `can_use_tool` callback; **the callback does not return until the user answers**, so the
same model run stays suspended and then continues. The worker implements the callback with an
`asyncio.Future` per question.

```mermaid
sequenceDiagram
    participant B as Browser (React)
    participant P as Playground backend
    participant W as Sandbox worker
    participant S as SDK / Claude
    B->>P: POST /prompt
    P->>W: POST /prompt (bearer token)
    W->>S: client.query(prompt)
    S-->>W: tool_use AskUserQuestion
    W->>W: can_use_tool creates a Future and awaits it
    W-->>P: SSE question_required
    P-->>B: SSE relay, form rendered
    B->>P: POST /questions/{id}/answer
    P->>W: POST /questions/{id}/answer
    W->>W: validate, Future.set_result(answers)
    W->>S: PermissionResultAllow(updated_input: questions + answers)
    S-->>W: the same run continues (no new query), edits files
    W-->>P: SSE tool_*, question_answered, agent_completed
    P-->>B: UI updates, Vite HMR refreshes the iframe
```

The accepted answer format (`{"questions": [...], "answers": {question text: label | [labels]}}`)
was observed against Bedrock; see `sandbox/sdk_validation/FINDINGS.md`. Free-text answers are
implemented but **disabled** (`FREE_TEXT_SUPPORTED = False`) because they were never exercised
against the provider. An unanswered question times out after 600 s and Stop cancels it.

## Server-sent events

The worker keeps a bounded ring buffer (2000 events) of numbered events and serves it at
`GET /events`, honouring `Last-Event-ID`; it sends a keepalive comment every 15 s. The backend
relays the stream line by line, adds a `workspace_created` event and, if the worker connection
drops, reconnects with the last id it saw (and emits `workspace_failed` if the workspace is gone).
The UI uses the browser's `EventSource`, which reconnects with `Last-Event-ID` by itself; after a
page reload the full buffer is replayed and the chat is rebuilt. nginx is configured without
buffering for `/api`. Events: `workspace_created`, `preview_ready`, `workspace_ready`,
`agent_started`, `assistant_text`, `tool_started`, `tool_completed`, `question_required`,
`question_answered`, `agent_completed`, `agent_cancelled`, `agent_error`, `workspace_failed`.
Tool inputs and outputs are truncated and secrets are redacted by exact substring only.

## Live preview: iframe and Vite HMR

Each workspace has a preview port (8101-8105) published on `127.0.0.1` by `preview-edge`, which
forwards to the `preview-gateway` nginx, which proxies to `sandbox-<port>:5173`, including the
`vite-hmr` WebSocket. The UI is served from `http://localhost:8080` and the preview from
`http://localhost:81xx`: **different origins**, which is what keeps the preview from reading the
UI. The gateway sends `Content-Security-Policy: frame-ancestors <PLAYGROUND_ORIGIN>` so that only
the UI can embed it; the UI itself sends `frame-ancestors 'none'` and a `frame-src` limited to
8101-8105. The iframe has `sandbox="allow-scripts allow-same-origin allow-forms allow-popups"`
(the previewed app is a real origin of its own). When the agent edits a file, Vite pushes the
update over the WebSocket and the iframe changes without a full reload; the e2e test checks this
with a JavaScript marker that survives the update.

## Git diff

On start the worker commits the initial state of the application and stores the SHA outside the
repository. `GET /diff` runs `git add --intent-to-add -A` (so new files show up without being
committed) and compares the working tree with that base commit, returning the file list with
status and line counts plus the patch. The base commit never changes during a workspace's life, so
changes accumulate across prompts.

## Example prompts (acceptance scenarios)

- **A, visual change:** "Change the application title to My Task Manager and give completed tasks a
  green background. Run the relevant checks."
- **B, interactive grilling:** "Add a priority system to the task tracker. Before implementing anything,
  use AskUserQuestion to interview me about the requirements."
- **C, full stack:** "Add a due date to tasks. Update both the backend and frontend, add the necessary
  tests and make overdue tasks visually distinguishable."
- **D, multi-turn:** after A in the same workspace, ask a follow-up; the context is kept.
- **E, isolation:** two workspaces: a change in one does not appear in the other.
- **F, cancellation:** Stop during a run or while a question is pending; the workspace returns to READY.

Scenarios A, B, D, E and F are automated with the deterministic test agent; C is not automated.
Which of them were run with the real model is stated in [Validation status](#validation-status).

![Git diff](images/04-git-diff.png)

*Taken with the deterministic test agent, not Claude.*

![Logs](images/05-logs.png)

*Taken with the deterministic test agent, not Claude.*

## Tests

| Suite | Command |
|---|---|
| Install | `uv sync --frozen --all-packages` |
| Lint (from the root) | `ruff check .` |
| Sandbox worker, unit and API (SDK faked) | `cd sandbox && uv run pytest` |
| Sandbox, real container | `cd sandbox && RUN_DOCKER_TESTS=1 uv run pytest -m docker` |
| Backend, unit (Docker faked) | `cd playground/backend && uv run pytest` |
| Backend, real compose stack | `cd playground/backend && RUN_DOCKER_TESTS=1 uv run pytest -m docker` |
| Backend, real Swarm (one node) | `cd playground/backend && RUN_SWARM_TESTS=1 uv run pytest -m docker_swarm` |
| Frontend | `cd playground/frontend && pnpm install --frozen-lockfile && pnpm test && pnpm build` |
| Demo app | `cd examples/task-tracker/backend && uv run pytest`; `cd ../frontend && pnpm install --frozen-lockfile && pnpm build` |
| End to end (Playwright, deterministic agent) | `cd tests && uv run playwright install chromium && uv run pytest -m e2e -v` |
| Screenshots | `cd tests && uv run pytest -m screenshots -v` |
| Smoke with the real SDK (opt-in, costs tokens) | `cd tests && RUN_REAL_SDK_TESTS=1 uv run pytest -m smoke_real_sdk -v -s` |

Behind TLS interception set `SANDBOX_EXTRA_CA=/path/to/ca.pem` for the Docker suites. The e2e
tests need ports 8000, 8080 and 8101-8105 free (set `FRONTEND_PORT` to move the UI), build their
own images and project (`cap-e2e`), and remove everything on exit.

**What the e2e tests are.** They put a scripted agent (`tests/e2e/fake_agent/`) in the sandbox
image through a separate Dockerfile and a compose override. It follows the real `AskUserQuestion`
format and `can_use_tool` flow, but it is a script: the e2e tests validate the infrastructure
(manager, SSE relay, UI, iframe, HMR, diff, isolation, cancellation) and prove nothing about how
Claude behaves. The scripted agent is not in `compose.yaml`, in the normal sandbox image or in any
product code path; the normal image does not contain `/opt/e2e`.

**Smoke test.** It runs once against the normal stack with real credentials: create a workspace,
send a prompt that makes the model ask one question, answer it with the first option, wait for
`agent_completed`, check the event invariants and the diff, and run the `tests` commands of
`.workspace.yaml` inside the sandbox. It is skipped (with the reason) unless `RUN_REAL_SDK_TESTS=1`
and credentials are present.

## What Claude Agent SDK provides, and what we had to build

Provided by the SDK (verified in `sandbox/sdk_validation/FINDINGS.md` against Bedrock):

- A long-lived `ClaudeSDKClient` with multi-turn context, `query()`, `receive_response()` and `interrupt()`.
- The agent loop and the built-in tools (Read, Glob, Grep, Edit, Write, Bash, AskUserQuestion),
  bundled in the wheel as the Claude Code CLI (no separate Node install needed for the SDK).
- The `can_use_tool` permission callback, which the SDK awaits for as long as it takes, and the
  structured `AskUserQuestion` input; the run continues in place once the callback returns.
- Cancellation: after `interrupt()` the turn ends and the SDK cancels a pending callback.

What this PoC had to build around it:

- **A network API for the session:** the worker (HTTP + SSE), per-workspace bearer token, state
  machine, run watchdog and cancellation.
- **The question registry:** one `Future` per question, validation of answers, timeout, cancel.
- **Event model:** mapping SDK messages to numbered events, a replayable ring buffer, redaction, relay and reconnection.
- **The workspace:** Git baseline and diff, starting and health-checking the application, `.workspace.yaml`.
- **Provisioning and isolation:** the manager (Docker and Swarm), networks, limits, ports, labels, orphan cleanup.
- **Live preview:** gateway, HMR WebSocket proxying, CSP and iframe sandboxing.
- **The UI:** chat, question form, preview, diff, logs.

## What this PoC deliberately does not implement

- **Real authentication and authorization:** out of scope for a local demo; the API is open and
  `user_id` is a label, not an identity.
- **Databases:** workspace state is in memory; a demo of the SDK does not need persistence.
- **Distributed persistence:** a single backend instance; restarting it removes all workspaces.
- **Remote pull requests:** the result is a local diff; integrating with a Git host adds
  credentials and scope without testing the SDK integration.
- **An inference proxy:** the sandbox receives the provider credentials directly (and can read
  them); a proxy that keeps credentials out of the sandbox is the right production design.
- **Production infrastructure:** no TLS, quotas, monitoring, autoscaling, multi-node validation or private registry support.

## Known limitations

- No isolation from the host and no authentication (see the top of this file).
- The agent can read the credentials and the worker token; redaction of events is by exact
  substring only.
- Read/Write/Edit are not confined to the workspace directory; `.workspace.yaml` and `.git` are
  editable by the agent. The container limits are the boundary.
- Egress and IMDS access from the sandbox are not restricted.
- `enable_icc=false` on `docker_gwbridge` is relied on in Swarm and was not tested. Backend
  credentials are in clear in `docker service inspect`; overlay networks are not encrypted;
  without `SANDBOX_PLACEMENT`, sandboxes may run on the manager next to `docker.sock`.
- Swarm: verified on a single node (Docker Desktop) only; not on a multi-node cluster, a Linux
  host or with a private registry.
- Free-text answers to questions are disabled; provider-side limits on a question pending longer
  than 300 s are unknown (tested up to 300 s).
- Recreating `preview-gateway` while workspaces exist detaches the `cap-*` networks.
- The `Logs` view of the UI waits up to 3 s after switching service.
- Maximum 5 workspaces (one per preview port).
- Only linux/arm64 was built and tested.

## Security considerations

- **Docker socket:** `playground-backend` mounts `/var/run/docker.sock` and runs as root; that is
  root on the host. Demo on a local machine only.
- **Credentials reach the sandbox** and can be read by any code running there, including the
  agent through its shell. Use short-lived, minimal-privilege STS credentials.
- **Network:** each workspace has its own bridge network, so two sandboxes cannot reach each
  other, and the backend API and gateway listen only on their ingress address, not on the `cap-*`
  networks. This does **not** protect against the host-published ports (see the top of this file).
  Outbound traffic is unrestricted.
- **Shared kernel:** containers share the host kernel; they are not a hard security boundary.
- **Untrusted repository code and prompt injection:** the agent executes commands and the
  application code it edits; content in the repository or fetched from the network can steer it.
- **Processes share the container:** the worker, the agent's shell and the application services
  run in the same container as the same user.
- **No authentication**, `TrustedHostMiddleware` is not an access control.
- Binds: the Playground listens on `127.0.0.1` by default; in Swarm ports are published on all
  interfaces of the manager (see [playground/SWARM.md](../playground/SWARM.md)).

## Evolution towards production

Authentication in front of the API and per-user ownership of workspaces; an inference proxy so
sandboxes never hold credentials; egress policy and IMDS blocking; a sandbox runtime with stronger
isolation (gVisor or microVMs); persisted workspace state; Docker secrets; encrypted overlays and
multi-node validation; confining file tools to the workspace; published and scanned images.

## Deploying on Docker Swarm

See [playground/SWARM.md](../playground/SWARM.md) (requirements, `stack.yml`, `stack.env.example`,
verified capabilities and limitations). `docker compose up` remains the main way to run it.

## Validation status

Run on 2026-12-09 on Docker Engine 29.10.1 (Docker Desktop, linux/arm64, macOS), Python 3.13.11.
The categories are kept apart on purpose: **unit tests** fake the SDK or Docker, **Docker
integration** uses real containers without a model, **e2e** uses the deterministic test agent (a
script, not Claude), and the **smoke test** is the only run against real Claude.

| What | Command | Environment | Result |
|---|---|---|---|
| Lint | `ruff check .` (root) | host | passed |
| Sandbox worker, unit and API (fake SDK) | `cd sandbox && uv run pytest` | host | 66 passed, 2 skipped (the Docker tests) |
| Backend, unit (fake Docker) | `cd playground/backend && uv run pytest` | host | 55 passed, 17 skipped (Docker and Swarm tests) |
| Demo app backend | `cd examples/task-tracker/backend && uv run pytest` | host | 13 passed |
| Playground frontend | `cd playground/frontend && pnpm test && pnpm build` | host | 17 tests passed (3 files); build OK |
| Demo app frontend | `cd examples/task-tracker/frontend && pnpm build` | host | build OK |
| Docker integration, sandbox | `cd sandbox && RUN_DOCKER_TESTS=1 uv run pytest -m docker` | real Docker, no model | 2 passed |
| Docker integration, compose stack | `cd playground/backend && RUN_DOCKER_TESTS=1 uv run pytest -m docker` | real Docker, no model | 11 passed |
| Docker integration, Swarm | `cd playground/backend && RUN_SWARM_TESTS=1 uv run pytest -m docker_swarm` | real single-node Swarm (Docker Desktop), no model | 6 passed |
| e2e, scenarios A, B, D, E, F, reload, limit, orphans | `cd tests && uv run pytest -m e2e -v` | real stack, Chromium, **deterministic test agent** | 9 passed |
| Screenshots | `cd tests && uv run pytest -m screenshots -v` | as above | 1 passed; five 1440x900 PNGs in `docs/images/` (test agent, not Claude) |
| Smoke with the real SDK | `cd tests && RUN_REAL_SDK_TESTS=1 uv run pytest -m smoke_real_sdk -v -s` | normal stack, **real Claude on AWS Bedrock** (temporary STS credentials) | 1 passed in 29 s (see below) |
| Smoke without credentials | `cd tests && uv run pytest -m smoke_real_sdk -v -rs` | host | 1 skipped, with the reason |
| From scratch | copy of the non-ignored files in a temporary directory, `cp .env.example .env`, `docker compose up --build -d`, health, create workspace to `READY`, preview 200, delete, `docker compose down -v --remove-orphans` | real stack | passed; no containers or networks with the `managed` label left. The images were first built with the TLS-interception build secret (see Installation) because a plain build fails on this network |
| Normal image has no test agent | `docker run --rm --entrypoint ls coding-agent-playground-sandbox:dev /opt` | image from the from-scratch run | lists only `worker` |

**What the smoke test showed with real Claude (Bedrock, one run).** The model asked the question
through `AskUserQuestion` (event `question_required`), the test answered it with the first option
through the API, the same run continued (a single `agent_started`; `question_required`,
`question_answered` and `agent_completed` share the `run_id`), the diff was not empty, and the
`tests` commands of `.workspace.yaml` (backend pytest, frontend build) exited 0 when run in the
sandbox afterwards. It does **not** show: that the agent itself ran those tests (the test ran them
afterwards), the browser UI with the real model in this run, hot reload after a real agent edit,
a second prompt keeping context with the real model, free-text answers, or runs longer than the
tested limits. The UI form with real model questions and Stop were checked by hand with Bedrock
earlier (spec 05 hand-off) but not re-run in this validation.

**The 14 steps of the completion criterion.**

| # | Step | Verified with |
|---|---|---|
| 1 | Start the Playground | compose stack: e2e, from scratch and smoke (real stack) |
| 2 | Create a workspace | e2e (test agent); smoke (real stack) |
| 3 | Python + React app in an iframe | e2e (test agent); earlier manual run in the browser |
| 4 | Send a prompt | e2e (test agent); smoke (real Claude, through the API) |
| 5 | Questions from `AskUserQuestion` | smoke (real Claude); e2e (test agent) |
| 6 | Answer them from React | e2e (test agent); real Claude in the browser only in the earlier manual run |
| 7 | Resume the same run | smoke (real Claude); e2e (test agent) |
| 8 | Modify the real code | smoke (real Claude, non-empty diff); e2e (test agent) |
| 9 | Run the tests | smoke: the test ran them in the sandbox after the run; not checked that the agent ran them |
| 10 | See changes through hot reload | e2e (test agent) only; **not verified with real Claude** |
| 11 | Git diff | smoke (real Claude); e2e (test agent) |
| 12 | Second prompt keeps context | e2e (test agent) only; **not verified with real Claude** |
| 13 | Independent second workspace | e2e (test agent) |
| 14 | Destroy without orphans | e2e, Docker integration, from scratch |

Not verified anywhere: other architectures, a multi-node Swarm, a Linux host (the host-published
ports behaviour may differ), a private registry, the plain `docker compose up --build` on a network
without TLS interception, and `enable_icc=false` in Swarm.

## Third-party licenses

Direct dependencies and the licences declared by their metadata, obtained from the installed
packages (`importlib.metadata`), `pnpm licenses list` and the official image pages. The project
itself is MIT ([LICENSE](../LICENSE)). Terms of use for the models are not paraphrased here: see
[Anthropic's Commercial Terms of Service](https://www.anthropic.com/legal/commercial-terms) (the
SDK's own text says its use is governed by them) and, for Bedrock, the
[AWS Service Terms](https://aws.amazon.com/service-terms/).

| Component | Where | Licence (as declared) |
|---|---|---|
| `claude-agent-sdk` 0.2.190 | sandbox | MIT (metadata and its `LICENSE` file); use governed by Anthropic's Commercial Terms, see above |
| Claude Code CLI (bundled in the `claude-agent-sdk` wheel, `_bundled/claude`) | sandbox | Not stated in the wheel metadata; see the SDK's `LICENSE` and Anthropic's terms above |
| `fastapi` 0.166.0 | sandbox, backend, demo app | MIT |
| `uvicorn` 0.56.0 | sandbox, backend, demo app | BSD-3-Clause |
| `pyyaml` 6.0.4 | sandbox | MIT |
| `docker` (Python SDK) 7.2.0 | backend | Apache-2.0 |
| `httpx` 0.29.0 | backend, tests of sandbox and demo app | BSD-3-Clause |
| `pytest` 9.2.0, `pytest-asyncio` 1.5.0 | tests | MIT, Apache-2.0 |
| `pytest-playwright` 0.10.0, `playwright` 1.61.0 | system tests | Apache-2.0, Apache-2.0 (Playwright downloads Chromium, which has its own licences) |
| `react`, `react-dom` 19.x | both frontends | MIT |
| `vite`, `tailwindcss`, `@vitejs/plugin-react`, `@tailwindcss/vite`, `vitest` | both frontends (dev) | MIT per `pnpm licenses list` |
| `typescript` 7.x | both frontends (dev) | Apache-2.0 per `pnpm licenses list` |
| nginx 1.28.0-alpine (image) | gateway, edge | [2-clause BSD-like licence](https://nginx.org/LICENSE) of nginx; Alpine and other components in the image have their own licences |
| Docker Engine / Docker Desktop | host | Docker Engine: Apache-2.0; Docker Desktop has its own [subscription terms](https://www.docker.com/legal/docker-subscription-service-agreement/) |
| Node.js 22 / 24 (images `node:22.22.0-slim`, `node:24.13.0-alpine`) | sandbox, frontend build | MIT ([Node.js licence](https://github.com/nodejs/node/blob/main/LICENSE), which also lists bundled third-party licences) |
| Python 3.13 (image `python:3.13-slim`) | sandbox, backend | [PSF License](https://docs.python.org/3/license.html) |
| `uv` 0.9.29 | image build, tests | Not verified here (the PyPI metadata of 0.9.29 declares none); see the [uv repository](https://github.com/astral-sh/uv) |

The Python table was generated with
`python -I -c "from importlib.metadata import metadata; ..."` on the root environment and on
`examples/task-tracker/backend`; the pnpm ones with `pnpm licenses list` in `playground/frontend` and
`examples/task-tracker/frontend`. Licences of images and tools that are not packages
(nginx, Docker, Node.js, Python, uv) come from their public documentation and were not
re-verified from the images' contents.

## License

MIT, see [LICENSE](../LICENSE).
