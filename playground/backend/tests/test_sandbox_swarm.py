import time

import pytest
from app.config import ConfigError, Settings, load_settings
from app.sandbox import (
    LABEL,
    LABEL_WORKSPACE,
    SWARM_CONTROLS,
    cleanup_all,
    is_sandbox_running,
    start_sandbox,
    stop_sandbox,
)
from app.workspaces import Workspace
from docker.errors import APIError
from tests.fakes import FakeDocker

CREDS = {"AWS_REGION": "eu-west-1", "ANTHROPIC_API_KEY": "k"}


def settings(**kw):
    kw.setdefault("sandbox_backend", "swarm")
    kw.setdefault("sandbox_image", "registry.example.com/sandbox:1")
    kw.setdefault("credentials", CREDS)
    return Settings(**kw)


def ws(port=8101, wid="ws-00000001"):
    return Workspace(id=wid, user_id="u", project_id="p", preview_port=port, worker_token="tok")


async def test_start_creates_one_service_with_fixed_parameters():
    docker = FakeDocker()
    s = settings(sandbox_placement=("node.role==worker", "node.labels.x!=y"),
                 preview_public_host="demo.example.com")
    service_id = await start_sandbox(ws(), s, docker)
    assert list(docker.services_by_name) == ["sandbox-8101"]
    svc = docker.services_by_name["sandbox-8101"]
    assert service_id == svc.id
    assert svc.labels == {LABEL: "true", LABEL_WORKSPACE: "ws-00000001"}
    t = svc.task_template
    spec = t["ContainerSpec"]
    assert spec["Image"] == "registry.example.com/sandbox:1"
    assert t["Networks"] == [{"Target": "cap-slot-8101"}]
    assert t["RestartPolicy"] == {"Condition": "none"}
    assert t["Placement"] == {"Constraints": ["node.role==worker", "node.labels.x!=y"]}
    limits = t["Resources"]["Limits"]
    assert limits["MemoryBytes"] == 2 * 1024**3 and limits["NanoCPUs"] == 2_000_000_000
    assert svc.create_kwargs == {}  # no endpoint_spec, no published ports
    assert "Mounts" not in spec and "Mounts" not in t


async def test_controls_match_swarm_controls_constant():
    docker = FakeDocker()
    await start_sandbox(ws(), settings(), docker)
    t = docker.services_by_name["sandbox-8101"].task_template
    spec = t["ContainerSpec"]
    applied = set()
    if spec.get("CapabilityDrop") == ["ALL"]:
        applied.add("cap_drop")
    if spec.get("Privileges", {}).get("NoNewPrivileges") is True:
        applied.add("no_new_privileges")
    if t["Resources"]["Limits"].get("Pids") == 512:
        applied.add("pids_limit")
    assert applied == set(SWARM_CONTROLS)


async def test_environment_is_an_allowlist():
    docker = FakeDocker()
    await start_sandbox(ws(), settings(preview_public_host="demo.example.com"), docker)
    env = dict(e.split("=", 1) for e in
               docker.services_by_name["sandbox-8101"].task_template["ContainerSpec"]["Env"])
    assert env == {"WORKSPACE_ID": "ws-00000001", "PREVIEW_PUBLIC_PORT": "8101",
                   "PREVIEW_ALLOWED_HOSTS": "demo.example.com", "WORKER_TOKEN": "tok", **CREDS}
    assert "SOME_OTHER_SECRET" not in env


async def test_second_workspace_uses_its_own_service_and_slot():
    docker = FakeDocker()
    await start_sandbox(ws(8101), settings(), docker)
    await start_sandbox(ws(8102, "ws-00000002"), settings(), docker)
    t = docker.services_by_name["sandbox-8102"].task_template
    assert t["Networks"] == [{"Target": "cap-slot-8102"}]


async def test_failed_task_raises_with_error_and_removes_service():
    docker = FakeDocker()
    docker.initial_tasks = [{"State": "failed", "Err": "no suitable node"}]
    with pytest.raises(RuntimeError, match="no suitable node"):
        await start_sandbox(ws(), settings(), docker)
    assert docker.services_by_name == {}


async def test_start_timeout_raises_and_removes_service():
    docker = FakeDocker()
    docker.initial_tasks = [{"State": "pending"}]
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="Sandbox service did not start in time"):
        await start_sandbox(ws(), settings(swarm_start_timeout_seconds=0.2), docker)
    assert time.monotonic() - started < 1
    assert docker.services_by_name == {}


async def test_stop_removes_only_its_service():
    docker = FakeDocker()
    await start_sandbox(ws(8101), settings(), docker)
    await start_sandbox(ws(8102, "ws-00000002"), settings(), docker)
    await stop_sandbox(ws(8101), settings(), docker)
    assert list(docker.services_by_name) == ["sandbox-8102"]


async def test_stop_ignores_missing_service_and_propagates_other_errors():
    docker = FakeDocker()
    await stop_sandbox(ws(), settings(), docker)  # NotFound: fine
    await start_sandbox(ws(), settings(), docker)
    docker.fail_on = "service_remove"
    with pytest.raises(APIError):
        await stop_sandbox(ws(), settings(), docker)


async def test_cleanup_all_removes_only_labelled_services():
    docker = FakeDocker()
    await start_sandbox(ws(8101), settings(), docker)
    await start_sandbox(ws(8102, "ws-00000002"), settings(), docker)
    docker._create_service({}, name="other", labels={})
    await cleanup_all(docker, settings())
    assert list(docker.services_by_name) == ["other"]


async def test_is_sandbox_running():
    docker = FakeDocker()
    assert await is_sandbox_running(ws(), settings(), docker) is False  # no service
    await start_sandbox(ws(), settings(), docker)
    assert await is_sandbox_running(ws(), settings(), docker) is True
    docker.services_by_name["sandbox-8101"].task_states = [{"State": "failed"}, {"State": "shutdown"}]
    assert await is_sandbox_running(ws(), settings(), docker) is False
    docker.services_by_name["sandbox-8101"].task_states = []
    assert await is_sandbox_running(ws(), settings(), docker) is False


def test_settings_swarm():
    s = load_settings({"SANDBOX_BACKEND": "swarm",
                       "SANDBOX_PLACEMENT": "node.role==worker, node.labels.x!=y",
                       "SWARM_START_TIMEOUT_SECONDS": "30"})
    assert s.sandbox_backend == "swarm"
    assert s.sandbox_placement == ("node.role==worker", "node.labels.x!=y")
    assert s.swarm_start_timeout_seconds == 30
    assert load_settings({"SANDBOX_BACKEND": "swarm"}).sandbox_placement == ()
    with pytest.raises(ConfigError, match="SANDBOX_BACKEND must be"):
        load_settings({"SANDBOX_BACKEND": "otro"})
    with pytest.raises(ConfigError, match="needs '=='"):
        load_settings({"SANDBOX_BACKEND": "swarm", "SANDBOX_PLACEMENT": "foo"})
    with pytest.raises(ConfigError, match="SWARM_START_TIMEOUT_SECONDS"):
        load_settings({"SWARM_START_TIMEOUT_SECONDS": "x"})
