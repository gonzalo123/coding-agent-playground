"""In-memory fakes for the Docker SDK and the sandbox workers. Only imported from tests."""

import json
import uuid
from types import SimpleNamespace

import httpx
from docker.errors import APIError, NotFound
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse


class FakeContainer:
    def __init__(self, docker, name, kwargs):
        self.docker, self.name, self.kwargs = docker, name, kwargs
        self.id = uuid.uuid4().hex
        self.labels = kwargs.get("labels", {})
        self.status = "running"

    def reload(self):
        pass

    def stop(self, timeout=10):
        self.docker._check("stop")
        self.status = "exited"

    def remove(self, force=False):
        self.docker._check("remove")
        self.docker.containers_by_name.pop(self.name, None)
        for net in self.docker.networks_by_name.values():
            net.members.discard(self.name)


class FakeNetwork:
    def __init__(self, docker, name, labels):
        self.docker, self.name, self.labels = docker, name, labels
        self.members: set[str] = set()

    @property
    def containers(self):
        return [SimpleNamespace(name=n) for n in sorted(self.members)]

    def reload(self):
        pass

    def connect(self, name):
        self.docker._check("connect")
        if name not in self.docker.existing and name not in self.docker.containers_by_name:
            raise NotFound(f"container {name}")
        self.members.add(name)

    def disconnect(self, name, force=False):
        self.docker._check("disconnect")
        if name not in self.members:
            raise APIError(f"{name} is not connected")
        self.members.discard(name)

    def remove(self):
        self.docker._check("network_remove")
        if self.members:
            raise APIError("network has active endpoints")
        self.docker.networks_by_name.pop(self.name, None)


class _Containers:
    def __init__(self, docker):
        self.d = docker

    def run(self, image, **kwargs):
        self.d._check("run")
        c = FakeContainer(self.d, kwargs["name"], {"image": image, **kwargs})
        self.d.containers_by_name[c.name] = c
        self.d.networks_by_name[kwargs["network"]].members.add(c.name)
        return c

    def get(self, name):
        try:
            return self.d.containers_by_name[name]
        except KeyError:
            raise NotFound(name) from None

    def list(self, all=False, filters=None):
        return [c for c in self.d.containers_by_name.values() if _match(c.labels, filters)]


class _Networks:
    def __init__(self, docker):
        self.d = docker

    def create(self, name, driver="bridge", labels=None):
        self.d._check("network_create")
        net = FakeNetwork(self.d, name, labels or {})
        self.d.networks_by_name[name] = net
        return net

    def get(self, name):
        try:
            return self.d.networks_by_name[name]
        except KeyError:
            raise NotFound(name) from None

    def list(self, filters=None):
        return [n for n in self.d.networks_by_name.values() if _match(n.labels, filters)]


class FakeService:
    def __init__(self, docker, name, task_template, labels):
        self.docker, self.name, self.task_template, self.labels = docker, name, task_template, labels
        self.id = uuid.uuid4().hex
        self.task_states = list(docker.initial_tasks)

    def tasks(self):
        return [{"Status": dict(t)} for t in self.task_states]

    def remove(self):
        self.docker._check("service_remove")
        self.docker.services_by_name.pop(self.name, None)


class _Services:
    def __init__(self, docker):
        self.d = docker

    def get(self, name_or_id):
        for svc in self.d.services_by_name.values():
            if name_or_id in (svc.name, svc.id):
                return svc
        raise NotFound(name_or_id)

    def list(self, filters=None):
        return [s for s in self.d.services_by_name.values() if _match(s.labels, filters)]


def _match(labels, filters):
    if not filters:
        return True
    key, _, value = filters["label"].partition("=")
    return labels.get(key) == value


class FakeDocker:
    """Surface used by app.sandbox. `fail_on` names an operation that raises APIError."""

    def __init__(self, existing=("playground-backend", "preview-gateway"), fail_on=None):
        self.existing = set(existing)
        self.fail_on = fail_on
        self.containers_by_name: dict[str, FakeContainer] = {}
        self.networks_by_name: dict[str, FakeNetwork] = {}
        self.containers = _Containers(self)
        self.networks = _Networks(self)
        # Swarm: services, the task states a new service starts with, and the low-level API.
        self.services_by_name: dict[str, FakeService] = {}
        self.initial_tasks: list[dict] = [{"State": "running"}]
        self.services = _Services(self)
        self.api = SimpleNamespace(create_service=self._create_service)

    def _create_service(self, task_template, name=None, labels=None, **kwargs):
        self._check("service_create")
        svc = FakeService(self, name, task_template, labels or {})
        svc.create_kwargs = kwargs
        self.services_by_name[name] = svc
        return {"ID": svc.id}

    def _check(self, op):
        if self.fail_on == op:
            raise APIError(f"boom: {op}")


class FakeWorker:
    """ASGI app imitating the sandbox worker API; one instance per workspace."""

    def __init__(self, token=None):
        self.token = token
        self.state = "READY"
        self.base_commit = "abc123"
        self.calls: list[tuple[str, str]] = []
        self.auth_seen: list[str | None] = []
        self.questions: set[str] = set()
        self.events: list[dict] = []
        self.event_headers: list[str | None] = []
        self.cut_after: int | None = None  # drop the SSE connection after n frames
        self.app = self._build()

    def _build(self):
        app = FastAPI()

        @app.middleware("http")
        async def record(request: Request, call_next):
            self.calls.append((request.method, request.url.path))
            self.auth_seen.append(request.headers.get("authorization"))
            return await call_next(request)

        @app.get("/health")
        async def health():
            return {"status": "ok", "state": self.state}

        @app.get("/state")
        async def state():
            return {"workspace_id": "x", "state": self.state, "run_id": None,
                    "base_commit": self.base_commit, "preview_ready": True}

        @app.post("/prompt", status_code=202)
        async def prompt(request: Request):
            body = await request.json()
            if self.state != "READY":
                raise HTTPException(409, f"worker is {self.state}, not READY")
            if not body.get("prompt"):
                raise HTTPException(422, "empty")
            return {"run_id": "run-1"}

        @app.post("/questions/{qid}/answer")
        async def answer(qid: str):
            if qid not in self.questions:
                raise HTTPException(404, "unknown question")
            self.questions.discard(qid)
            return {"status": "answered"}

        @app.post("/cancel", status_code=202)
        async def cancel():
            return {"status": "cancelling"}

        @app.get("/diff")
        async def diff():
            return {"patch": "", "status": ""}

        @app.get("/logs")
        async def logs(service: str, tail: int = 200):
            return {"service": service, "lines": [f"tail={tail}"]}

        @app.get("/events")
        async def events(request: Request):
            last = request.headers.get("last-event-id")
            self.event_headers.append(last)
            cursor = int(last) if last and last.isdigit() else 0
            pending = [e for e in self.events if e["id"] > cursor]

            async def body():
                for n, e in enumerate(pending):
                    if self.cut_after is not None and n >= self.cut_after:
                        return
                    yield f"id: {e['id']}\nevent: {e['type']}\ndata: {json.dumps(e)}\n\n"
                yield ": keepalive\n\n"

            return StreamingResponse(body(), media_type="text/event-stream")

        return app


class HostTransport(httpx.AsyncBaseTransport):
    """Dispatches requests by host name to fake workers; unknown hosts refuse the connection."""

    def __init__(self):
        self.workers: dict[str, FakeWorker] = {}

    def add(self, host: str, worker: FakeWorker):
        self.workers[host] = worker

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        worker = self.workers.get(request.url.host)
        if worker is None:
            raise httpx.ConnectError("connection refused", request=request)
        return await httpx.ASGITransport(app=worker.app).handle_async_request(request)
