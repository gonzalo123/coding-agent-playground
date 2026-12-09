"""In-memory workspace registry: ports, state machine, provisioning and worker monitor."""

import asyncio
import logging
import secrets
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import httpx

from app.aws import AwsProfileError, resolve_profile
from app.config import PREVIEW_PORTS, Settings
from app.models import WorkspaceOut
from app.sandbox import is_sandbox_running, start_sandbox, stop_sandbox, worker_url

log = logging.getLogger(__name__)

MAX_WORKSPACES = len(PREVIEW_PORTS)
WORKER_STATES = {"READY", "RUNNING", "WAITING_FOR_USER"}
LIVE_STATES = WORKER_STATES | {"STARTING"}


class InvalidTransition(Exception):
    pass


class LimitReached(Exception):
    pass


class DestroyError(Exception):
    pass


def now() -> str:
    return datetime.now(UTC).isoformat()


def can_transition(old: str, new: str) -> bool:
    if old == new:
        return True
    if old == "STOPPED":
        return False
    if new == "STOPPED":
        return True
    if old == "FAILED":
        return False
    if old == "CREATING":
        return new in {"STARTING", "FAILED"}
    return new in WORKER_STATES | {"FAILED"}  # STARTING and the worker states


@dataclass
class Workspace:
    id: str
    user_id: str
    project_id: str
    preview_port: int
    worker_token: str = field(repr=False)
    status: str = "CREATING"
    base_commit: str | None = None
    container_id: str | None = None
    created_at: str = field(default_factory=now)
    last_activity_at: str = field(default_factory=now)
    error: str | None = None
    provision_task: asyncio.Task | None = field(default=None, repr=False)
    monitor_task: asyncio.Task | None = field(default=None, repr=False)

    @property
    def network_name(self) -> str:
        return f"cap-{self.id}"

    def touch(self) -> None:
        self.last_activity_at = now()

    def transition(self, new: str) -> None:
        if not can_transition(self.status, new):
            raise InvalidTransition(f"{self.status} -> {new}")
        self.status = new

    def fail(self, message: str) -> None:
        if can_transition(self.status, "FAILED"):
            self.status = "FAILED"
            self.error = message

    def to_out(self, public_host: str) -> WorkspaceOut:
        return WorkspaceOut(
            id=self.id, user_id=self.user_id, project_id=self.project_id, status=self.status,
            base_commit=self.base_commit, preview_port=self.preview_port,
            preview_url=f"http://{public_host}:{self.preview_port}",
            created_at=self.created_at, last_activity_at=self.last_activity_at, error=self.error)


class WorkspaceManager:
    def __init__(self, settings: Settings, docker, http: httpx.AsyncClient,
                 poll_interval: float = 2.0):
        self.settings, self.docker, self.http = settings, docker, http
        self.poll_interval = poll_interval
        self.workspaces: dict[str, Workspace] = {}
        self._lock = asyncio.Lock()

    def get(self, workspace_id: str) -> Workspace | None:
        return self.workspaces.get(workspace_id)

    def list(self) -> list[Workspace]:
        return sorted(self.workspaces.values(), key=lambda w: w.created_at)

    async def create(self, user_id: str, project_id: str) -> Workspace:
        async with self._lock:
            if len(self.workspaces) >= MAX_WORKSPACES:
                raise LimitReached(f"Maximum number of workspaces reached ({MAX_WORKSPACES})")
            used = {w.preview_port for w in self.workspaces.values()}
            port = min(p for p in PREVIEW_PORTS if p not in used)
            ws = Workspace(id=f"ws-{secrets.token_hex(4)}", user_id=user_id,
                           project_id=project_id, preview_port=port,
                           worker_token=secrets.token_urlsafe(32))
            self.workspaces[ws.id] = ws
        ws.provision_task = asyncio.create_task(self._provision(ws))
        return ws

    async def _provision(self, ws: Workspace) -> None:
        try:
            settings = await self._settings_for_sandbox()
            ws.container_id = await start_sandbox(ws, settings, self.docker)
        except AwsProfileError:
            log.error("provisioning of %s failed: AWS profile did not resolve", ws.id)
            ws.fail("Failed to resolve AWS credentials")
            return
        except Exception:
            log.exception("provisioning of %s failed", ws.id)
            ws.fail("Failed to start sandbox")  # detail only in the log
            return
        ws.transition("STARTING")
        ws.monitor_task = asyncio.create_task(self._monitor(ws))

    async def _settings_for_sandbox(self) -> Settings:
        """Explicit AWS keys win; otherwise AWS_PROFILE becomes temporary keys for this workspace."""
        creds = self.settings.credentials
        if self.settings.aws_profile and not (
                creds.get("AWS_ACCESS_KEY_ID") and creds.get("AWS_SECRET_ACCESS_KEY")):
            resolved = await resolve_profile(self.settings.aws_profile)
            # No half-set explicit keys next to resolved ones; an explicit AWS_REGION wins.
            rest = {k: v for k, v in creds.items() if not k.startswith("AWS_") or k == "AWS_REGION"}
            return replace(self.settings, credentials={**resolved, **rest})
        return self.settings

    async def destroy(self, ws: Workspace) -> None:
        # Let an in-flight provisioning finish first so no resource is created after the stop.
        if ws.provision_task is not None:
            await asyncio.wait([ws.provision_task])
        if ws.monitor_task is not None:
            ws.monitor_task.cancel()
            await asyncio.wait([ws.monitor_task])
        try:
            await stop_sandbox(ws, self.settings, self.docker)
        except Exception as e:
            log.error("failed to remove resources of %s: %s", ws.id, e)
            ws.fail("Failed to remove sandbox resources")
            raise DestroyError(str(e)) from e
        ws.transition("STOPPED")
        self.workspaces.pop(ws.id, None)  # frees the port

    async def shutdown(self) -> None:
        for ws in list(self.workspaces.values()):
            for task in (ws.provision_task, ws.monitor_task):
                if task is not None:
                    task.cancel()

    async def _container_running(self, ws: Workspace) -> bool:
        try:
            return await is_sandbox_running(ws, self.settings, self.docker)
        except Exception:  # noqa: BLE001 - Docker hiccup: assume alive and retry
            return True

    async def _monitor(self, ws: Workspace) -> None:
        started = time.monotonic()
        responded = False
        url = f"{worker_url(ws.preview_port)}/state"
        headers = {"Authorization": f"Bearer {ws.worker_token}"}
        while ws.status in LIVE_STATES:
            try:
                r = await self.http.get(url, headers=headers, timeout=2)
                r.raise_for_status()
                data = r.json()
            except (httpx.HTTPError, ValueError):
                if not await self._container_running(ws):
                    ws.fail("Sandbox container is not running")
                    return
                if not responded and time.monotonic() - started > self.settings.startup_timeout_seconds:
                    ws.fail(f"Sandbox worker did not respond within "
                            f"{self.settings.startup_timeout_seconds:g}s")
                    return
            else:
                responded = True
                ws.base_commit = data.get("base_commit") or ws.base_commit
                new = data.get("state")
                if new == "FAILED":
                    ws.fail("Sandbox worker reported FAILED")
                    return
                if new in WORKER_STATES and can_transition(ws.status, new):
                    ws.status = new
            await asyncio.sleep(self.poll_interval)
