# Sandbox worker

FastAPI worker that runs inside the sandbox container. It keeps one `ClaudeSDKClient`
session over a copy of `examples/task-tracker/`, runs the app services (backend, frontend),
streams events over SSE and computes a Git diff against the initial commit.

## Build and run

```sh
docker build -f sandbox/Dockerfile -t sandbox:dev .        # from the repo root
# Networks that intercept TLS: pass the CA bundle as a build secret (not stored in the image)
docker build --secret id=extra_ca,src=ca.pem -f sandbox/Dockerfile -t sandbox:dev .

docker run --rm -d --name sbx --cap-drop ALL --security-opt no-new-privileges \
  --memory 2g --cpus 2 --pids-limit 512 -e WORKSPACE_ID=ws-1 -e WORKER_TOKEN=change-me \
  -p 127.0.0.1:9000:9000 -p 127.0.0.1:5173:5173 sandbox:dev
```

Tests: `cd sandbox && uv run pytest` (unit and API, no Docker);
`RUN_DOCKER_TESTS=1 uv run pytest -m docker` (container tests; set `SANDBOX_EXTRA_CA` for the
build secret above if needed).

## Environment variables

| Variable | Default | Notes |
|---|---|---|
| `WORKSPACE_ID` | required | worker exits with an error if missing |
| `WORKER_TOKEN` | required | bearer token for every endpoint except `/health`; redacted from events and logs |
| `WORKER_PORT` | 9000 | informational; the image `CMD` uses 9000 |
| `APP_DIR` | `/workspace/app` | |
| `BASE_COMMIT_FILE` | `/workspace/.base_commit` | SHA of the initial commit, outside the repo |
| `AGENT_MAX_TURNS` | 40 | |
| `RUN_TIMEOUT_SECONDS` | 900 | |
| `QUESTION_TIMEOUT_SECONDS` | 600 | |
| `EVENT_BUFFER_SIZE` | 2000 | |
| `SERVICES_START_TIMEOUT_SECONDS` | 120 | |
| `PREVIEW_ALLOWED_HOSTS`, `PREVIEW_PUBLIC_PORT` | empty | forwarded to the app services |
| `CLAUDE_CODE_USE_BEDROCK`, `AWS_REGION`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `ANTHROPIC_MODEL`, `ANTHROPIC_API_KEY` | | provider credentials allowlist, read by the SDK |

## Internal API (port 9000, no authentication: internal control network only)

`GET /health`, `GET /state`, `POST /prompt`, `GET /events` (SSE, `Last-Event-ID` or `?after=`),
`POST /questions/{id}/answer`, `POST /cancel`, `GET /diff`, `GET /logs?service=&tail=`.
Errors use FastAPI's `{"detail": ...}`. States: `STARTING`, `READY`, `RUNNING`,
`WAITING_FOR_USER`, `FAILED`, `STOPPED`. Event types: `workspace_ready`, `workspace_failed`,
`preview_ready`, `agent_started`, `assistant_text`, `tool_started`, `tool_completed`,
`question_required`, `question_answered`, `agent_completed`, `agent_error`, `agent_cancelled`.

## Credentials and isolation limits

- The credentials are plain environment variables of the container: the agent (which can run
  `Bash`) and any code it writes can read them. Redaction of values of 8+ characters in events and
  logs only prevents accidental leaks.
- The SDK CLI is started with an explicit minimal `env` (provider credentials, model variables,
  `PATH`, `HOME`, `LANG`), but the SDK merges it over the worker's own environment, so it does not
  strip variables already present in the container. The CLI needs the credentials to run
  inference, so the agent can still see them through `Bash`. Real mitigation: short-lived,
  least-privilege STS credentials, and container network/capabilities (workspace manager).
  Path confinement and an inference proxy are not implemented.
- `GET /diff` redacts known secret values in `patch` and `status`; tool events are redacted by
  exact substring only.
- Application services get a minimal environment and never the provider credentials.
- The agent and the worker share the container and the user; the agent could interfere with the
  worker. The container is the isolation boundary (non-root, no capabilities, resource limits);
  Bash commands are not filtered.
- Network access is not restricted (inference and dependency installs need Internet).
- Free-text answers to `AskUserQuestion` are rejected (`FREE_TEXT_SUPPORTED = False`) until
  verified against the real provider.
