import re

import pytest
from app.workspaces import (
    DestroyError,
    InvalidTransition,
    LimitReached,
    Workspace,
    can_transition,
)
from tests.fakes import FakeWorker


async def make(env, n=1):
    out = []
    for _ in range(n):
        ws = await env.manager.create("demo-user", "task-tracker")
        env.transport.add(f"sandbox-{ws.preview_port}", FakeWorker(ws.worker_token))
        out.append(ws)
    for ws in out:
        await ws.provision_task
    return out


async def test_create_starts_in_creating_with_id_format(env):
    ws = await env.manager.create("demo-user", "task-tracker")
    assert ws.status == "CREATING"
    assert re.fullmatch(r"ws-[0-9a-f]{8}", ws.id)
    await ws.provision_task
    assert ws.status == "STARTING" and ws.container_id


async def test_limit_of_five(env):
    await make(env, 5)
    with pytest.raises(LimitReached, match=r"Maximum number of workspaces reached \(5\)"):
        await env.manager.create("demo-user", "task-tracker")


async def test_ports_are_assigned_lowest_free_and_reused(env):
    a, b, c = await make(env, 3)
    assert [a.preview_port, b.preview_port, c.preview_port] == [8101, 8102, 8103]
    await env.manager.destroy(b)
    (d,) = await make(env)
    assert d.preview_port == 8102


async def test_port_not_released_on_failed(env):
    env.docker.fail_on = "run"
    ws = await env.manager.create("u", "task-tracker")
    await ws.provision_task
    assert ws.status == "FAILED" and ws.error == "Failed to start sandbox"  # no Docker detail
    env.docker.fail_on = None
    other = await env.manager.create("u", "task-tracker")
    assert other.preview_port == 8102


async def test_destroy_failure_leaves_failed_and_can_be_retried(env):
    (ws,) = await make(env)
    env.docker.fail_on = "remove"
    with pytest.raises(DestroyError):
        await env.manager.destroy(ws)
    assert ws.status == "FAILED" and ws.error == "Failed to remove sandbox resources"
    assert env.manager.get(ws.id) is ws
    env.docker.fail_on = None
    await env.manager.destroy(ws)
    assert ws.status == "STOPPED" and env.manager.get(ws.id) is None
    assert not env.docker.containers_by_name and not env.docker.networks_by_name


@pytest.mark.parametrize("old,new,ok", [
    ("CREATING", "STARTING", True), ("CREATING", "READY", False),
    ("STOPPED", "READY", False), ("FAILED", "READY", False), ("FAILED", "STOPPED", True),
    ("READY", "RUNNING", True), ("RUNNING", "WAITING_FOR_USER", True),
    ("WAITING_FOR_USER", "RUNNING", True), ("READY", "STARTING", False),
])
def test_transitions(old, new, ok):
    assert can_transition(old, new) is ok
    ws = Workspace(id="ws-00000000", user_id="u", project_id="p", preview_port=8101,
                   worker_token="t", status=old)
    if ok:
        ws.transition(new)
        assert ws.status == new
    else:
        with pytest.raises(InvalidTransition):
            ws.transition(new)
