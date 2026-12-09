from types import SimpleNamespace

import pytest
from app.config import Settings, load_settings
from app.sandbox import LABEL, cleanup_all, start_sandbox, stop_sandbox
from tests.fakes import FakeDocker


def ws(id="ws-aaaaaaaa", port=8101):
    return SimpleNamespace(id=id, preview_port=port, network_name=f"cap-{id}", worker_token="tok-" + id)


def settings(**creds):
    return Settings(credentials=creds)


async def test_start_sandbox_fixed_parameters_and_env(monkeypatch):
    monkeypatch.setenv("SOME_OTHER_SECRET", "leak-me")
    docker = FakeDocker()
    cfg = load_settings({"AWS_REGION": "eu-west-1", "AWS_ACCESS_KEY_ID": "AKIAEXAMPLE",
                         "AWS_SECRET_ACCESS_KEY": "", "SOME_OTHER_SECRET": "leak-me",
                         "SANDBOX_IMAGE": "img:1"})
    cid = await start_sandbox(ws(), cfg, docker)
    c = docker.containers_by_name["sandbox-8101"]
    assert cid == c.id
    kw = c.kwargs
    assert kw["image"] == "img:1"
    assert kw["cap_drop"] == ["ALL"]
    assert kw["security_opt"] == ["no-new-privileges:true"]
    assert kw["mem_limit"] == "2g" and kw["memswap_limit"] == "2g"
    assert kw["nano_cpus"] == 2_000_000_000 and kw["pids_limit"] == 512
    assert kw["privileged"] is False
    assert "volumes" not in kw and "ports" not in kw and "restart_policy" not in kw
    assert kw["network"] == "cap-ws-aaaaaaaa"
    assert kw["labels"][LABEL] == "true"
    assert kw["labels"]["com.coding-agent-playground.workspace-id"] == "ws-aaaaaaaa"
    env = kw["environment"]
    assert env["WORKSPACE_ID"] == "ws-aaaaaaaa"
    assert env["PREVIEW_PUBLIC_PORT"] == "8101"
    assert env["PREVIEW_ALLOWED_HOSTS"] == "localhost"
    assert env["WORKER_TOKEN"] == "tok-ws-aaaaaaaa"
    assert env["AWS_REGION"] == "eu-west-1" and env["AWS_ACCESS_KEY_ID"] == "AKIAEXAMPLE"
    assert "AWS_SECRET_ACCESS_KEY" not in env  # empty values are not passed
    assert "SOME_OTHER_SECRET" not in env
    net = docker.networks_by_name["cap-ws-aaaaaaaa"]
    assert {"playground-backend", "preview-gateway", "sandbox-8101"} <= net.members


@pytest.mark.parametrize("op", ["run", "connect"])
async def test_start_failure_rolls_back(op):
    docker = FakeDocker(fail_on=op)
    with pytest.raises(Exception, match="boom"):
        await start_sandbox(ws(), settings(), docker)
    assert docker.containers_by_name == {} and docker.networks_by_name == {}


async def test_stop_sandbox_only_touches_its_workspace():
    docker = FakeDocker()
    a, b = ws("ws-aaaaaaaa", 8101), ws("ws-bbbbbbbb", 8102)
    await start_sandbox(a, settings(), docker)
    await start_sandbox(b, settings(), docker)
    await stop_sandbox(a, settings(), docker)
    assert list(docker.containers_by_name) == ["sandbox-8102"]
    assert list(docker.networks_by_name) == ["cap-ws-bbbbbbbb"]
    assert "playground-backend" in docker.networks_by_name["cap-ws-bbbbbbbb"].members
    await stop_sandbox(a, settings(), docker)  # idempotent: everything is already gone


async def test_stop_error_continues_and_propagates():
    docker = FakeDocker()
    await start_sandbox(ws(), settings(), docker)
    docker.fail_on = "remove"
    with pytest.raises(RuntimeError, match="boom: remove"):
        await stop_sandbox(ws(), settings(), docker)
    assert docker.networks_by_name  # network removal failed only because the container remains
    docker.fail_on = None
    await stop_sandbox(ws(), settings(), docker)
    assert not docker.containers_by_name and not docker.networks_by_name


async def test_cleanup_all_only_removes_labelled():
    docker = FakeDocker()
    await start_sandbox(ws(), settings(), docker)
    docker.networks.create("other-net", labels={})
    await cleanup_all(docker, settings())
    assert docker.containers_by_name == {}
    assert list(docker.networks_by_name) == ["other-net"]


def test_settings_errors():
    with pytest.raises(Exception, match=r"SANDBOX_BACKEND=swarm is not implemented yet \(see the swarm spec\)"):
        load_settings({"SANDBOX_BACKEND": "swarm"})
    with pytest.raises(Exception, match="SANDBOX_BACKEND must be"):
        load_settings({"SANDBOX_BACKEND": "k8s"})
    assert load_settings({}).sandbox_backend == "container"


async def test_ingress_ip_skips_managed_networks():
    from types import SimpleNamespace as NS

    from app.serve import ingress_ip

    nets = {"cap-ws-x": {"Labels": {LABEL: "true"}}, "proj_default": {"Labels": {}}}
    docker = NS(
        containers=NS(get=lambda name: NS(attrs={"NetworkSettings": {"Networks": {
            "cap-ws-x": {"IPAddress": "172.30.0.2"}, "proj_default": {"IPAddress": "172.20.0.5"}}}})),
        networks=NS(get=lambda name: NS(attrs=nets[name])))
    assert ingress_ip(docker, Settings()) == "172.20.0.5"
