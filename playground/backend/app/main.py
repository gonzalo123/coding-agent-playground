"""FastAPI application: Playground API (prefix /api)."""

import logging
import re
from contextlib import asynccontextmanager
from typing import Annotated

import docker as docker_sdk
import httpx
from fastapi import APIRouter, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.config import Settings, load_settings
from app.models import CreateWorkspace, WorkspaceOut
from app.relay import forward, stream_events, valid_question_id
from app.sandbox import cleanup_all, worker_url
from app.workspaces import DestroyError, LimitReached, Workspace, WorkspaceManager

log = logging.getLogger(__name__)

ID_RE = re.compile(r"^ws-[0-9a-f]{8}$")
MAX_ANSWER_BYTES = 64 * 1024
NOT_READY_STATES = {"CREATING", "STARTING", "FAILED"}


def create_app(settings: Settings | None = None, docker_client=None,
               http_client: httpx.AsyncClient | None = None) -> FastAPI:
    settings = settings or load_settings()
    docker = docker_client or docker_sdk.from_env()
    http = http_client or httpx.AsyncClient(timeout=10)
    manager = WorkspaceManager(settings, docker, http)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await cleanup_all(docker, settings)  # state is in memory: labelled resources are orphans
        yield
        await manager.shutdown()
        try:
            await cleanup_all(docker, settings)
        except Exception:
            log.exception("cleanup at shutdown failed")
        if http_client is None:
            await http.aclose()

    app = FastAPI(title="Coding Agent Playground", lifespan=lifespan)
    app.state.manager = manager
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    api = APIRouter(prefix="/api")

    def out(ws: Workspace) -> WorkspaceOut:
        return ws.to_out(settings.preview_public_host)

    def find(workspace_id: str) -> Workspace:
        ws = manager.get(workspace_id) if ID_RE.match(workspace_id) else None
        if ws is None:
            raise HTTPException(404, "Workspace not found")
        return ws

    @api.get("/health")
    async def health():
        return {"status": "ok"}

    @api.post("/workspaces", status_code=202)
    async def create_workspace(body: CreateWorkspace | None = None) -> WorkspaceOut:
        body = body or CreateWorkspace()
        try:
            ws = await manager.create(body.user_id, body.project_id)
        except LimitReached as e:
            raise HTTPException(409, str(e)) from e
        return out(ws)

    @api.get("/workspaces")
    async def list_workspaces() -> list[WorkspaceOut]:
        return [out(w) for w in manager.list()]

    @api.get("/workspaces/{workspace_id}")
    async def get_workspace(workspace_id: str) -> WorkspaceOut:
        return out(find(workspace_id))

    @api.delete("/workspaces/{workspace_id}", status_code=204)
    async def delete_workspace(workspace_id: str):
        ws = find(workspace_id)
        try:
            await manager.destroy(ws)
        except DestroyError as e:
            log.error("failed to remove resources of %s: %s", ws.id, e)
            raise HTTPException(502, "Failed to remove sandbox resources") from e
        return Response(status_code=204)

    @api.post("/workspaces/{workspace_id}/prompt")
    async def prompt(workspace_id: str, request: Request):
        ws = find(workspace_id)
        if ws.status in NOT_READY_STATES:
            raise HTTPException(409, "Workspace is not ready")
        return await forward(http, ws, "POST", "/prompt", body=await request.body())

    @api.get("/workspaces/{workspace_id}/events")
    async def events(workspace_id: str, last_event_id: Annotated[str | None, Header()] = None):
        ws = find(workspace_id)

        def alive() -> bool:
            return manager.get(ws.id) is ws and ws.status != "FAILED"

        gen = stream_events(http, ws, alive, out(ws).preview_url, last_event_id)
        return StreamingResponse(gen, media_type="text/event-stream", headers={
            "Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @api.post("/workspaces/{workspace_id}/questions/{question_id}/answer")
    async def answer(workspace_id: str, question_id: str, request: Request):
        ws = find(workspace_id)
        if not valid_question_id(question_id):
            raise HTTPException(404, "Question not found")
        body = await request.body()
        if len(body) > MAX_ANSWER_BYTES:
            raise HTTPException(413, "Answer too large")
        return await forward(http, ws, "POST", f"/questions/{question_id}/answer", body=body)

    @api.post("/workspaces/{workspace_id}/cancel")
    async def cancel(workspace_id: str):
        return await forward(http, find(workspace_id), "POST", "/cancel")

    @api.get("/workspaces/{workspace_id}/diff")
    async def diff(workspace_id: str):
        return await forward(http, find(workspace_id), "GET", "/diff", timeout=60)

    @api.get("/workspaces/{workspace_id}/logs")
    async def logs(workspace_id: str, service: str, tail: Annotated[int, Query()] = 200):
        return await forward(http, find(workspace_id), "GET", "/logs",
                             params={"service": service, "tail": tail})

    @api.get("/workspaces/{workspace_id}/health")
    async def workspace_health(workspace_id: str):
        ws = find(workspace_id)
        try:
            r = await http.get(f"{worker_url(ws.preview_port)}/health", timeout=2,
                               headers={"Authorization": f"Bearer {ws.worker_token}"})
            ok = r.status_code == 200
            ws.touch()
        except httpx.HTTPError:
            ok = False
        return {"status": "ok" if ok else "unavailable", "workspace_status": ws.status}

    app.include_router(api)
    return app
