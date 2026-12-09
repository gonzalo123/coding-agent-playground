import asyncio
import os
import socket

import pytest
from worker.services import ServiceManager, ServiceSpec


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


async def test_start_logs_and_env(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-should-not-leak-1234")
    mgr = ServiceManager(tmp_path, {"PREVIEW_PUBLIC_PORT": "8101"}, secrets=("tok-secret-9999",))
    spec = ServiceSpec(".", "env; echo tok-secret-9999; sleep 30", 8000)
    await mgr.start("backend", spec)
    for _ in range(50):
        if any("PREVIEW_PUBLIC_PORT" in line for line in mgr.logs("backend")):
            break
        await asyncio.sleep(0.1)
    text = "\n".join(mgr.logs("backend"))
    assert "PREVIEW_PUBLIC_PORT=8101" in text
    assert "ANTHROPIC_API_KEY" not in text and "tok-secret-9999" not in text and "***" in text
    await mgr.stop_all()


async def test_stop_kills_grandchild(tmp_path):
    mgr = ServiceManager(tmp_path, grace_seconds=1)
    pidfile = tmp_path / "pid"
    await mgr.start("backend", ServiceSpec(".", f"sleep 300 & echo $! > {pidfile}; wait", 8000))
    for _ in range(50):
        if pidfile.exists() and pidfile.read_text().strip():
            break
        await asyncio.sleep(0.1)
    child = int(pidfile.read_text())
    assert alive(child)
    await mgr.stop_all()
    for _ in range(20):
        if not alive(child):
            break
        await asyncio.sleep(0.1)
    assert not alive(child)


async def test_wait_healthy_and_failure(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    mgr = ServiceManager(tmp_path)
    await mgr.start("backend", ServiceSpec(".", f"python3 -m http.server {port} --bind 127.0.0.1", port))
    await mgr.wait_healthy([f"http://127.0.0.1:{port}/"], 20)
    await mgr.stop_all()
    with pytest.raises(RuntimeError):
        await ServiceManager(tmp_path).wait_healthy([f"http://127.0.0.1:{port}/"], 1)


async def test_setup_failure(tmp_path):
    mgr = ServiceManager(tmp_path)
    await mgr.run_setup(["true"])
    with pytest.raises(RuntimeError):
        await mgr.run_setup(["echo boom; exit 3"])


async def test_log_tail(tmp_path):
    mgr = ServiceManager(tmp_path)
    await mgr.start("frontend", ServiceSpec(".", "seq 1 5", 5173))
    await mgr._procs["frontend"].wait()
    await asyncio.gather(*mgr._readers)
    assert mgr.logs("frontend", 2) == ["4", "5"]
    await mgr.stop_all()
