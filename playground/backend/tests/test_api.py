import asyncio
import uuid

import httpx
import pytest
from app.main import create_app
from tests.fakes import FakeWorker


@pytest.fixture
async def api(env):
    app = create_app(env.settings, env.docker, env.http)
    app.state.manager.poll_interval = 0.01
    workers = {p: FakeWorker() for p in range(8101, 8106)}
    for p, w in workers.items():
        env.transport.add(f"sandbox-{p}", w)
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")
    yield SimpleApi(client, app, workers)
    for ws in list(app.state.manager.list()):
        await app.state.manager.destroy(ws)


class SimpleApi:
    def __init__(self, client, app, workers):
        self.c, self.app, self.workers = client, app, workers

    async def new(self, **body):
        r = await self.c.post("/api/workspaces", json=body)
        assert r.status_code == 202, r.text
        ws = self.app.state.manager.get(r.json()["id"])
        await ws.provision_task
        return r.json()


async def test_health(api):
    assert (await api.c.get("/api/health")).json() == {"status": "ok"}


async def test_create_defaults_and_hidden_fields(api):
    r = await api.c.post("/api/workspaces")
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "CREATING" and body["user_id"] == "demo-user"
    assert body["project_id"] == "task-tracker" and body["preview_url"] == "http://localhost:8101"
    assert not {"container_id", "network_name", "worker_token"} & body.keys()
    assert (await api.c.get(f"/api/workspaces/{body['id']}")).status_code == 200
    assert [w["id"] for w in (await api.c.get("/api/workspaces")).json()] == [body["id"]]


@pytest.mark.parametrize("body", [{"project_id": "other"}, {"user_id": "has space"},
                                  {"image": "alpine"}])
async def test_create_validation(api, body):
    assert (await api.c.post("/api/workspaces", json=body)).status_code == 422


async def test_sixth_workspace_is_409(api):
    for _ in range(5):
        await api.new()
    r = await api.c.post("/api/workspaces")
    assert r.status_code == 409
    assert r.json() == {"detail": "Maximum number of workspaces reached (5)"}


async def test_unknown_and_invalid_ids_are_404(api):
    for wid in ("ws-00000000", "bad%20id", "WS-ABCDEF12"):
        r = await api.c.get(f"/api/workspaces/{wid}")
        assert r.status_code == 404 and r.json() == {"detail": "Workspace not found"}


async def test_prompt_forwards_and_not_ready(api):
    created = await api.c.post("/api/workspaces")
    wid = created.json()["id"]
    r = await api.c.post(f"/api/workspaces/{wid}/prompt", json={"prompt": "hi"})
    assert r.status_code == 409 and r.json() == {"detail": "Workspace is not ready"}
    assert api.workers[8101].calls == []  # the worker was not called
    ws = api.app.state.manager.get(wid)
    await ws.provision_task
    ws.status = "READY"
    before = ws.last_activity_at
    r = await api.c.post(f"/api/workspaces/{wid}/prompt", json={"prompt": "hi"})
    assert r.status_code == 202 and r.json() == {"run_id": "run-1"}
    assert ws.last_activity_at >= before
    assert (await api.c.post(f"/api/workspaces/{wid}/prompt", json={"prompt": ""})).status_code == 422
    api.workers[8101].state = "RUNNING"
    assert (await api.c.post(f"/api/workspaces/{wid}/prompt", json={"prompt": "x"})).status_code == 409


async def test_worker_down_is_502(api, env):
    w = await api.new()
    ws = api.app.state.manager.get(w["id"])
    ws.status = "READY"
    del env.transport.workers["sandbox-8101"]
    r = await api.c.post(f"/api/workspaces/{w['id']}/cancel")
    assert r.status_code == 502 and r.json() == {"detail": "Sandbox worker unavailable"}
    h = await api.c.get(f"/api/workspaces/{w['id']}/health")
    assert h.json()["status"] == "unavailable"


async def test_answer_isolation_between_workspaces(api):
    a, b = await api.new(), await api.new()
    qid = uuid.uuid4().hex
    api.workers[8101].questions.add(qid)
    body = {"answers": [{"selected": ["x"], "text": None}]}
    r = await api.c.post(f"/api/workspaces/{b['id']}/questions/{qid}/answer", json=body)
    assert r.status_code == 404
    assert qid in api.workers[8101].questions
    r = await api.c.post(f"/api/workspaces/{a['id']}/questions/{qid}/answer", json=body)
    assert r.status_code == 200


async def test_answer_non_uuid_and_oversize(api):
    w = await api.new()
    before = len(api.workers[8101].calls)
    r = await api.c.post(f"/api/workspaces/{w['id']}/questions/not-a-uuid/answer", json={})
    assert r.status_code == 404 and len(api.workers[8101].calls) == before
    r = await api.c.post(f"/api/workspaces/{w['id']}/questions/{uuid.uuid4().hex}/answer",
                         content=b"x" * (64 * 1024 + 1))
    assert r.status_code == 413


async def test_diff_logs_cancel_health(api):
    w = await api.new()
    base = f"/api/workspaces/{w['id']}"
    assert (await api.c.get(f"{base}/diff")).json() == {"patch": "", "status": ""}
    assert (await api.c.get(f"{base}/logs", params={"service": "backend", "tail": 5})).json() == {
        "service": "backend", "lines": ["tail=5"]}
    assert (await api.c.post(f"{base}/cancel")).status_code == 202
    h = (await api.c.get(f"{base}/health")).json()
    assert h["status"] == "ok" and h["workspace_status"] in {"STARTING", "READY"}


async def test_delete_and_502(api, env):
    a, b = await api.new(), await api.new()
    r = await api.c.delete(f"/api/workspaces/{a['id']}")
    assert r.status_code == 204
    assert (await api.c.get(f"/api/workspaces/{a['id']}")).status_code == 404
    assert (await api.c.delete(f"/api/workspaces/{a['id']}")).status_code == 404
    env.docker.fail_on = "remove"
    r = await api.c.delete(f"/api/workspaces/{b['id']}")
    assert r.status_code == 502 and r.json() == {"detail": "Failed to remove sandbox resources"}
    assert (await api.c.get(f"/api/workspaces/{b['id']}")).json()["status"] == "FAILED"
    env.docker.fail_on = None
    assert (await api.c.delete(f"/api/workspaces/{b['id']}")).status_code == 204
    await asyncio.sleep(0)


async def test_lifespan_cleans_orphans(env):
    env.docker.networks.create("cap-old", labels={"com.coding-agent-playground.managed": "true"})
    app = create_app(env.settings, env.docker, env.http)
    async with app.router.lifespan_context(app):
        assert env.docker.networks_by_name == {}


async def test_untrusted_host_is_rejected(api):
    r = await api.c.get("/api/health", headers={"Host": "evil.example"})
    assert r.status_code == 400
    for host in ("playground-backend:8000", "localhost:8000", "127.0.0.1:8000"):
        assert (await api.c.get("/api/health", headers={"Host": host})).status_code == 200


async def test_allowed_hosts_from_env():
    from app.config import load_settings
    assert load_settings({"ALLOWED_HOSTS": "a.example, b.example"}).allowed_hosts == (
        "a.example", "b.example")
    assert "playground-backend" in load_settings({}).allowed_hosts


async def test_docker_error_detail_is_not_exposed(api, env):
    ws = await api.new()
    env.docker.fail_on = "remove"
    r = await api.c.delete(f"/api/workspaces/{ws['id']}")
    assert "boom" not in r.text
    assert "boom" not in (await api.c.get(f"/api/workspaces/{ws['id']}")).text
    env.docker.fail_on = None
