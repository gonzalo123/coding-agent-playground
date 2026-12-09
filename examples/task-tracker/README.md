# Task Tracker

Small demo app: FastAPI backend (in-memory data) and React + TypeScript + Tailwind frontend (Vite).

## Run

```sh
# backend (http://127.0.0.1:8000)
cd backend && uv sync --frozen
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

# frontend (http://localhost:5173, proxies /api to the backend)
cd frontend && pnpm install --frozen-lockfile
pnpm dev
```

Tests: `cd backend && uv run pytest`. Frontend check: `cd frontend && pnpm build`.

Preview behind a gateway: set `PREVIEW_ALLOWED_HOSTS` (comma-separated extra hosts) and
`PREVIEW_PUBLIC_PORT` (port the browser uses, for HMR) before `pnpm dev`.

`.workspace.yaml` describes setup, services, preview and tests for the Playground (schema version 1).
