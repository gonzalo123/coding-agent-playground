import asyncio
import json
import os
import socket
import subprocess

import httpx
import pytest
import uvicorn
from tests.fakes import FakeClient
from worker.main import create_app

SECRET = "sk-live-secret-12345"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make_app_dir(tmp_path):
    app = tmp_path / "app"
    (app / "api").mkdir(parents=True)
    (app / "api" / "health").write_text("ok")
    (app / "index.html").write_text("hi")
    bp, fp = free_port(), free_port()
    serve = "python3 -m http.server {} --bind 127.0.0.1"
    (app / ".workspace.yaml").write_text(f"""version: 1
setup:
  - "true"
services:
  backend:
    cwd: .
    command: {serve.format(bp)}
    port: {bp}
  frontend:
    cwd: .
    command: {serve.format(fp)}
    port: {fp}
preview:
  port: {fp}
""")
    return app


def commit_all(app_dir):
    subprocess.run(["git", "add", "-A"], cwd=app_dir, check=True)
    subprocess.run(["git", "commit", "-qm", "agent"], cwd=app_dir, check=True)


class Server:
    def __init__(self, app, port):
        self.app = app
        self.port = port
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                                    log_level="warning"))
        token = os.environ.get("WORKER_TOKEN")
        self.http = httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", timeout=10,
                                      headers={"Authorization": f"Bearer {token}"} if token else {})
        self.clients: list[FakeClient] = []

    @property
    def client(self) -> FakeClient:
        return self.clients[-1]

    async def wait_event(self, type, after=0, timeout=10):
        async with asyncio.timeout(timeout):
            async with self.http.stream("GET", "/events", params={"after": after}) as r:
                async for line in r.aiter_lines():
                    if line.startswith("data:"):
                        e = json.loads(line[5:])
                        if e["type"] == type:
                            return e

    async def wait_state(self, state, timeout=10):
        async with asyncio.timeout(timeout):
            while (await self.http.get("/state")).json()["state"] != state:
                await asyncio.sleep(0.05)

    async def all_events(self, until):
        """Collect events (from the start) up to the first of type `until`."""
        out = []
        async with asyncio.timeout(10):
            async with self.http.stream("GET", "/events") as r:
                async for line in r.aiter_lines():
                    if line.startswith("data:"):
                        out.append(json.loads(line[5:]))
                        if out[-1]["type"] == until:
                            return out


@pytest.fixture
async def make_server(tmp_path, monkeypatch):
    servers = []

    async def make(**env):
        app_dir = make_app_dir(tmp_path)
        monkeypatch.setenv("WORKSPACE_ID", "ws-test")
        monkeypatch.setenv("WORKER_TOKEN", "test-worker-token")
        monkeypatch.setenv("APP_DIR", str(app_dir))
        monkeypatch.setenv("BASE_COMMIT_FILE", str(tmp_path / "base_commit"))
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        clients = []

        def factory(options):
            clients.append(FakeClient(options))
            return clients[-1]

        srv = Server(create_app(client_factory=factory), free_port())
        srv.clients = clients
        srv.app_dir = app_dir
        task = asyncio.create_task(srv.server.serve())
        servers.append((srv, task))
        while not srv.server.started:
            await asyncio.sleep(0.02)
        await srv.wait_state("READY", 30)
        return srv

    yield make
    for srv, task in servers:
        srv.server.should_exit = True
        await srv.http.aclose()
        await asyncio.wait_for(task, 20)


def test_missing_workspace_id(monkeypatch):
    monkeypatch.delenv("WORKSPACE_ID", raising=False)
    from worker.config import ConfigError
    with pytest.raises(ConfigError):
        create_app()


async def test_state_health_and_empty_diff(make_server):
    srv = await make_server()
    assert (await srv.http.get("/health")).json() == {"status": "ok", "state": "READY"}
    st = (await srv.http.get("/state")).json()
    assert st["preview_ready"] is True and st["workspace_id"] == "ws-test" and st["base_commit"]
    assert (await srv.http.get("/diff")).json()["files"] == []
    assert srv.client.connected
    assert (await srv.http.get("/logs", params={"service": "backend"})).status_code == 200
    assert (await srv.http.get("/logs", params={"service": "x"})).status_code == 422
    assert (await srv.http.get("/logs", params={"service": "backend", "tail": 0})).status_code == 422


async def test_prompt_validation(make_server):
    srv = await make_server()
    assert (await srv.http.post("/prompt", json={"prompt": ""})).status_code == 422
    assert (await srv.http.post("/prompt", json={"prompt": "x" * 20001})).status_code == 422


async def test_prompt_flow_event_order(make_server):
    srv = await make_server()
    r = await srv.http.post("/prompt", json={"prompt": "hi"})
    assert r.status_code == 202
    run_id = r.json()["run_id"]
    events = await srv.all_events("agent_completed")
    types = [e["type"] for e in events]
    assert types[-3:] == ["agent_started", "assistant_text", "agent_completed"]
    assert [e["id"] for e in events] == list(range(1, len(events) + 1))
    assert events[-1]["run_id"] == run_id
    await srv.wait_state("READY")


async def test_second_prompt_409_and_cancel_keeps_session(make_server):
    srv = await make_server()
    assert (await srv.http.post("/prompt", json={"prompt": "slow"})).status_code == 202
    await srv.wait_event("assistant_text")
    assert (await srv.http.post("/prompt", json={"prompt": "again"})).status_code == 409
    assert (await srv.http.get("/state")).json()["state"] == "RUNNING"
    assert (await srv.http.post("/cancel")).status_code == 202
    await srv.wait_event("agent_cancelled")
    await srv.wait_state("READY")
    assert (await srv.http.post("/cancel")).status_code == 409
    assert (await srv.http.post("/prompt", json={"prompt": "hi"})).status_code == 202
    await srv.wait_state("READY")
    assert len(srv.clients) == 1 and srv.client.prompts == ["slow", "hi"]


async def test_question_flow(make_server):
    srv = await make_server()
    await srv.http.post("/prompt", json={"prompt": "ask"})
    q = await srv.wait_event("question_required")
    qid = q["payload"]["question_id"]
    assert q["payload"]["questions"][0]["options"][0] == {"label": "Red", "description": "r"}
    await srv.wait_state("WAITING_FOR_USER")
    url = f"/questions/{qid}/answer"
    assert (await srv.http.post("/questions/nope/answer", json={"answers": []})).status_code == 404
    bad = [{"selected": ["Purple"]}, {"selected": ["a"]}]
    assert (await srv.http.post(url, json={"answers": bad})).status_code == 422
    bad = [{"selected": ["Red", "Blue"]}, {"selected": ["a"]}]
    assert (await srv.http.post(url, json={"answers": bad})).status_code == 422
    assert (await srv.http.post(url, json={"answers": [{"selected": ["Red"]}]})).status_code == 422
    good = {"answers": [{"selected": ["Red"], "text": None}, {"selected": ["a", "b"], "text": None}]}
    r = await srv.http.post(url, json=good)
    assert r.status_code == 200 and r.json() == {"status": "answered"}
    assert (await srv.http.post(url, json=good)).status_code == 409
    done = await srv.wait_event("agent_completed")
    assert done["run_id"]
    assert srv.client.prompts == ["ask"]  # same run continued, no new query()
    assert srv.client.ask_result.updated_input["answers"] == {"Colour?": "Red", "Files?": ["a", "b"]}
    await srv.wait_state("READY")


async def test_cancel_with_pending_question(make_server):
    srv = await make_server()
    await srv.http.post("/prompt", json={"prompt": "ask"})
    qid = (await srv.wait_event("question_required"))["payload"]["question_id"]
    assert (await srv.http.post("/cancel")).status_code == 202
    cancelled = await srv.wait_event("question_answered")
    assert cancelled["payload"] == {"question_id": qid, "status": "cancelled"}
    await srv.wait_event("agent_cancelled")
    await srv.wait_state("READY")
    good = {"answers": [{"selected": ["Red"]}, {"selected": ["a"]}]}
    assert (await srv.http.post(f"/questions/{qid}/answer", json=good)).status_code == 409
    assert (await srv.http.post("/prompt", json={"prompt": "hi"})).status_code == 202


async def test_question_timeout(make_server):
    srv = await make_server(QUESTION_TIMEOUT_SECONDS="0.2")
    await srv.http.post("/prompt", json={"prompt": "ask"})
    qid = (await srv.wait_event("question_required"))["payload"]["question_id"]
    e = await srv.wait_event("question_answered")
    assert e["payload"]["status"] == "timeout"
    good = {"answers": [{"selected": ["Red"]}, {"selected": ["a"]}]}
    assert (await srv.http.post(f"/questions/{qid}/answer", json=good)).status_code == 409
    await srv.wait_state("READY")


async def test_run_timeout(make_server):
    srv = await make_server(RUN_TIMEOUT_SECONDS="0.2")
    await srv.http.post("/prompt", json={"prompt": "slow"})
    e = await srv.wait_event("agent_error")
    assert e["payload"]["reason"] == "timeout"
    await srv.wait_state("READY")


async def test_max_turns(make_server):
    srv = await make_server()
    await srv.http.post("/prompt", json={"prompt": "turns"})
    assert (await srv.wait_event("agent_error"))["payload"]["reason"] == "max_turns"
    await srv.wait_state("READY")


async def test_sdk_exception_fails_worker(make_server):
    srv = await make_server()
    await srv.http.post("/prompt", json={"prompt": "boom"})
    e = await srv.wait_event("agent_error")
    assert e["payload"]["reason"] == "sdk_error"
    await srv.wait_state("FAILED")
    assert (await srv.http.post("/prompt", json={"prompt": "hi"})).status_code == 409


async def test_redaction_truncation_and_no_thinking(make_server):
    srv = await make_server(ANTHROPIC_API_KEY=SECRET, AWS_SECRET_ACCESS_KEY="aws-secret-abcdef")
    await srv.http.post("/prompt", json={"prompt": "tools"})
    events = await srv.all_events("agent_completed")
    raw = json.dumps(events)
    assert SECRET not in raw and "secret reasoning" not in raw and "***" in raw
    started = next(e for e in events if e["type"] == "tool_started")
    done = next(e for e in events if e["type"] == "tool_completed")
    assert len(started["payload"]["input"]) == 500 and len(done["payload"]["output"]) == 2000
    logs = (await srv.http.get("/logs", params={"service": "backend"})).text
    assert SECRET not in logs


async def test_sse_resume_two_clients_and_disconnect(make_server):
    srv = await make_server()
    await srv.http.post("/prompt", json={"prompt": "slow"})
    await srv.wait_event("assistant_text")  # events now exist before the clients connect
    a = await srv.all_events("assistant_text")
    b = await srv.all_events("assistant_text")
    assert a == b and a[0]["id"] == 1
    last = a[-1]["id"]
    # reconnect with Last-Event-ID: only newer events, and a dropped client cancels nothing
    got = []
    async with srv.http.stream("GET", "/events", headers={"Last-Event-ID": str(last - 1)}) as r:
        async for line in r.aiter_lines():
            if line.startswith("data:"):
                got.append(json.loads(line[5:])["id"])
                break
    assert got == [last]
    assert (await srv.http.get("/state")).json()["state"] == "RUNNING"
    await srv.http.post("/cancel")
    await srv.wait_state("READY")


async def test_diff_with_new_and_modified_files(make_server):
    srv = await make_server()
    (srv.app_dir / "new.txt").write_text("n\n")
    (srv.app_dir / "index.html").write_text("changed")
    await asyncio.to_thread(commit_all, srv.app_dir)
    files = {f["path"]: f["status"] for f in (await srv.http.get("/diff")).json()["files"]}
    assert files == {"new.txt": "added", "index.html": "modified"}


async def test_diff_redacts_secrets(make_server):
    srv = await make_server(ANTHROPIC_API_KEY=SECRET)
    (srv.app_dir / "leak.txt").write_text(f"key={SECRET}\n")
    await asyncio.to_thread(commit_all, srv.app_dir)
    body = (await srv.http.get("/diff")).text
    assert SECRET not in body and "key=***" in body


def test_build_options_passes_minimal_env(monkeypatch, tmp_path):
    from worker.agent import build_options
    from worker.config import load_config
    monkeypatch.setenv("WORKSPACE_ID", "w")
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    monkeypatch.setenv("UNRELATED_VAR", "x")
    opts = build_options(load_config(), lambda *a: None)
    assert opts.env["AWS_REGION"] == "eu-west-1" and "PATH" in opts.env
    assert "UNRELATED_VAR" not in opts.env and "WORKSPACE_ID" not in opts.env


def test_no_forbidden_constructs():
    import pathlib
    src = "\n".join(p.read_text() for p in pathlib.Path("worker").glob("*.py"))
    assert "bypassPermissions" not in src and "tests.fakes" not in src


async def test_worker_token_is_enforced_when_configured(make_server):
    srv = await make_server(WORKER_TOKEN="shared-token-123")
    assert srv.http.headers["Authorization"] == "Bearer shared-token-123"
    async with httpx.AsyncClient(base_url=str(srv.http.base_url)) as anon:
        assert (await anon.get("/health")).status_code == 200
        assert (await anon.get("/state")).status_code == 401
        assert (await anon.get("/state", headers={"Authorization": "Bearer nope"})).status_code == 401
    assert (await srv.http.get("/state")).status_code == 200


async def test_non_ascii_authorization_is_401_not_500(make_server):
    srv = await make_server()
    async with httpx.AsyncClient(base_url=str(srv.http.base_url)) as anon:
        r = await anon.get("/state", headers={"Authorization": "Bearer caf\xe9".encode("latin-1")})
    assert r.status_code == 401


def test_worker_token_is_required(monkeypatch):
    monkeypatch.setenv("WORKSPACE_ID", "ws-test")
    monkeypatch.delenv("WORKER_TOKEN", raising=False)
    from worker.config import ConfigError
    with pytest.raises(ConfigError, match="WORKER_TOKEN"):
        create_app()


def test_worker_token_is_redacted():
    from worker.config import load_config, redact
    cfg = load_config({"WORKSPACE_ID": "w", "WORKER_TOKEN": "tok-abcdefgh-1234"})
    assert redact("x tok-abcdefgh-1234 y", cfg.secrets) == "x *** y"
