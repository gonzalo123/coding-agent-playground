import asyncio

from tests.test_workspaces import make


async def wait_for(cond, timeout=2.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not cond():
        assert loop.time() < end, "condition not reached"
        await asyncio.sleep(0.01)


async def test_monitor_copies_worker_state_and_base_commit(env):
    (ws,) = await make(env)
    worker = env.transport.workers["sandbox-8101"]
    await wait_for(lambda: ws.status == "READY")
    assert ws.base_commit == "abc123"
    worker.state = "RUNNING"
    await wait_for(lambda: ws.status == "RUNNING")
    worker.state = "WAITING_FOR_USER"
    await wait_for(lambda: ws.status == "WAITING_FOR_USER")
    assert worker.auth_seen and set(worker.auth_seen) == {f"Bearer {ws.worker_token}"}
    await env.manager.destroy(ws)


async def test_worker_failed_state_fails_workspace(env):
    (ws,) = await make(env)
    env.transport.workers["sandbox-8101"].state = "FAILED"
    await wait_for(lambda: ws.status == "FAILED")
    await env.manager.destroy(ws)


async def test_stopped_container_without_response_fails(env):
    ws = await env.manager.create("u", "task-tracker")  # no worker registered: connection refused
    await ws.provision_task
    env.docker.containers_by_name["sandbox-8101"].status = "exited"
    await wait_for(lambda: ws.status == "FAILED")
    assert "not running" in ws.error
    await env.manager.destroy(ws)


async def test_startup_timeout_fails(env):
    ws = await env.manager.create("u", "task-tracker")  # container alive, worker never answers
    await ws.provision_task
    await wait_for(lambda: ws.status == "FAILED")
    assert "did not respond" in ws.error
    await env.manager.destroy(ws)


async def test_failures_with_live_container_after_response_keep_state(env):
    (ws,) = await make(env)
    await wait_for(lambda: ws.status == "READY")
    del env.transport.workers["sandbox-8101"]  # worker stops answering, container still running
    await asyncio.sleep(0.5)  # well beyond 3 polls and the 0.2 s startup timeout
    assert ws.status == "READY"
    await env.manager.destroy(ws)
