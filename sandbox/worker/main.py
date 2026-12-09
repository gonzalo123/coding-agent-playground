"""FastAPI application: control API, initialization and lifecycle of the sandbox worker."""

import asyncio
import contextlib
import hmac
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, StringConstraints

from worker.agent import (
    FAILED,
    READY,
    STARTING,
    STOPPED,
    AgentSession,
    NoActiveRun,
    NotReady,
    WorkerState,
)
from worker.config import ConfigError, load_config, redact
from worker.events import EventBuffer, format_sse
from worker.git_diff import compute_diff, init_repo
from worker.questions import InvalidAnswer, QuestionClosed, UnknownQuestion
from worker.services import ServiceManager, load_workspace_config


class PromptBody(BaseModel):
    prompt: Annotated[str, StringConstraints(min_length=1, max_length=20000)]


class AnswerItem(BaseModel):
    selected: list[str] = []
    text: str | None = None


class AnswerBody(BaseModel):
    answers: list[AnswerItem]


async def initialize(app: FastAPI) -> None:
    cfg, st, events, services = app.state.cfg, app.state.worker, app.state.events, app.state.services
    try:
        ws = load_workspace_config(cfg.app_dir / ".workspace.yaml")
        st.base_commit = await asyncio.to_thread(init_repo, cfg.app_dir, cfg.base_commit_file)
        await services.run_setup(ws.setup)
        for name, spec in ws.services.items():
            await services.start(name, spec)
        await services.wait_healthy(
            [f"http://127.0.0.1:{ws.services['backend'].port}/api/health",
             f"http://127.0.0.1:{ws.services['frontend'].port}/"],
            cfg.services_start_timeout_seconds)
        st.preview_ready = True
        await events.publish("preview_ready", {"port": ws.preview_port})
        await app.state.session.connect()
        st.state = READY
        await events.publish("workspace_ready", {})
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 - any init error leaves the workspace FAILED
        st.state = FAILED
        await events.publish("workspace_failed", {"message": f"{type(e).__name__}: {e}"})


def create_app(client_factory: Callable[[Any], Any] | None = None) -> FastAPI:
    cfg = load_config()
    if not cfg.worker_token:
        raise ConfigError("WORKER_TOKEN is required")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_task = asyncio.create_task(initialize(app))
        yield
        app.state.worker.state = STOPPED
        init_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await init_task
        await app.state.session.close()
        await app.state.services.stop_all()

    app = FastAPI(lifespan=lifespan)
    worker = WorkerState(workspace_id=cfg.workspace_id, state=STARTING)
    events = EventBuffer(cfg.workspace_id, cfg.event_buffer_size, cfg.secrets)

    @app.middleware("http")
    async def require_token(request: Request, call_next):
        # Shared token set by the manager; /health stays open for the image HEALTHCHECK.
        # Compared as bytes: compare_digest raises TypeError on non-ASCII str.
        if request.url.path != "/health":
            expected = f"Bearer {cfg.worker_token}".encode()
            given = request.headers.get("authorization", "").encode("latin-1")
            if not hmac.compare_digest(given, expected):
                return JSONResponse({"detail": "Unauthorized"}, status_code=401)
        return await call_next(request)

    app.state.cfg = cfg
    app.state.worker = worker
    app.state.events = events
    app.state.session = AgentSession(cfg, worker, events, client_factory)
    app.state.services = ServiceManager(
        cfg.app_dir,
        {"PREVIEW_ALLOWED_HOSTS": cfg.preview_allowed_hosts,
         "PREVIEW_PUBLIC_PORT": cfg.preview_public_port},
        cfg.secrets,
    )

    @app.get("/health")
    async def health():
        return {"status": "ok", "state": worker.state}

    @app.get("/state")
    async def state():
        return {"workspace_id": worker.workspace_id, "state": worker.state,
                "run_id": worker.run_id, "base_commit": worker.base_commit,
                "preview_ready": worker.preview_ready}

    @app.post("/prompt", status_code=202)
    async def prompt(body: PromptBody):
        try:
            return {"run_id": await app.state.session.start_run(body.prompt)}
        except NotReady as e:
            raise HTTPException(409, f"worker is {e}, not READY") from e

    @app.get("/events")
    async def stream_events(after: int | None = None,
                            last_event_id: Annotated[str | None, Header()] = None):
        cursor = after or 0
        if after is None and last_event_id and last_event_id.isdigit():
            cursor = int(last_event_id)

        async def body():
            async for event in events.stream(cursor):
                yield ": keepalive\n\n" if event is None else format_sse(event)

        return StreamingResponse(body(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    @app.post("/questions/{question_id}/answer")
    async def answer(question_id: str, body: AnswerBody):
        try:
            app.state.session.questions.answer(
                question_id, [a.model_dump() for a in body.answers])
        except UnknownQuestion as e:
            raise HTTPException(404, "unknown question") from e
        except QuestionClosed as e:
            raise HTTPException(409, str(e)) from e
        except InvalidAnswer as e:
            raise HTTPException(422, str(e)) from e
        return {"status": "answered"}

    @app.post("/cancel", status_code=202)
    async def cancel():
        try:
            app.state.session.request_cancel()
        except NoActiveRun as e:
            raise HTTPException(409, "no active run") from e
        return {"status": "cancelling"}

    @app.get("/diff")
    async def diff():
        if worker.base_commit is None:
            raise HTTPException(409, "workspace is not initialized")
        result = await asyncio.to_thread(compute_diff, cfg.app_dir, worker.base_commit)
        for key in ("patch", "status"):
            result[key] = redact(result[key], cfg.secrets)
        return result

    @app.get("/logs")
    async def logs(service: Literal["backend", "frontend"], tail: Annotated[int, Query(ge=1, le=2000)] = 200):
        return {"service": service, "lines": app.state.services.logs(service, tail)}

    return app
