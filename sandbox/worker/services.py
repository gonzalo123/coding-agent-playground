"""Workspace config validation and application service processes."""

import asyncio
import os
import signal
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import yaml

from worker.config import redact

SERVICE_NAMES = ("backend", "frontend")
LOG_LINES = 2000
SERVICE_ENV_KEYS = ("PATH", "HOME", "LANG")


class WorkspaceConfigError(Exception):
    pass


@dataclass(frozen=True)
class ServiceSpec:
    cwd: str
    command: str
    port: int


@dataclass(frozen=True)
class WorkspaceConfig:
    setup: list[str]
    services: dict[str, ServiceSpec]
    preview_port: int
    tests: dict[str, str]


def _check_keys(data, allowed: set[str], where: str, required: set[str] = frozenset()):
    if not isinstance(data, dict):
        raise WorkspaceConfigError(f"{where} must be a mapping")
    unknown = set(data) - allowed
    if unknown:
        raise WorkspaceConfigError(f"unknown key(s) in {where}: {sorted(unknown)}")
    missing = required - set(data)
    if missing:
        raise WorkspaceConfigError(f"missing key(s) in {where}: {sorted(missing)}")


def _str_list(value, where: str) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise WorkspaceConfigError(f"{where} must be a list of non-empty strings")
    return value


def load_workspace_config(path: Path) -> WorkspaceConfig:
    try:
        data = yaml.safe_load(path.read_text())
    except (OSError, yaml.YAMLError) as e:
        raise WorkspaceConfigError(f"cannot read {path}: {e}") from e
    _check_keys(data, {"version", "setup", "services", "preview", "tests"}, ".workspace.yaml",
                {"version", "services", "preview"})
    if data["version"] != 1 or isinstance(data["version"], bool):
        raise WorkspaceConfigError("version must be 1")
    setup = _str_list(data.get("setup", []), "setup")

    _check_keys(data["services"], set(SERVICE_NAMES), "services", set(SERVICE_NAMES))
    services = {}
    for name, svc in data["services"].items():
        _check_keys(svc, {"cwd", "command", "port"}, f"services.{name}", {"cwd", "command", "port"})
        cwd, command, port = svc["cwd"], svc["command"], svc["port"]
        if not isinstance(cwd, str) or not cwd:
            raise WorkspaceConfigError(f"services.{name}.cwd must be a string")
        p = PurePosixPath(cwd)
        if p.is_absolute() or ".." in p.parts:
            raise WorkspaceConfigError(f"services.{name}.cwd must be relative without '..'")
        if not isinstance(command, str) or not command:
            raise WorkspaceConfigError(f"services.{name}.command must be a string")
        if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
            raise WorkspaceConfigError(f"services.{name}.port must be in 1024-65535")
        services[name] = ServiceSpec(cwd, command, port)

    _check_keys(data["preview"], {"port"}, "preview", {"port"})
    preview_port = data["preview"]["port"]
    if preview_port not in {s.port for s in services.values()}:
        raise WorkspaceConfigError("preview.port does not match any service port")

    tests = data.get("tests", {})
    if not isinstance(tests, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in tests.items()):
        raise WorkspaceConfigError("tests must map names to commands")
    return WorkspaceConfig(setup, services, preview_port, tests)


class ServiceManager:
    def __init__(self, app_dir: Path, extra_env: dict[str, str] | None = None,
                 secrets: tuple[str, ...] = (), grace_seconds: float = 5):
        self.app_dir = app_dir
        self.secrets = secrets
        self.grace_seconds = grace_seconds
        # Allowlist, never a copy of the worker environment: no provider credentials.
        self.env = {k: os.environ[k] for k in SERVICE_ENV_KEYS if k in os.environ}
        self.env.update({k: v for k, v in (extra_env or {}).items() if v})
        self._procs: dict[str, asyncio.subprocess.Process] = {}
        self._logs: dict[str, deque[str]] = {n: deque(maxlen=LOG_LINES) for n in SERVICE_NAMES}
        self._readers: list[asyncio.Task] = []

    def logs(self, name: str, tail: int = 200) -> list[str]:
        return list(self._logs[name])[-tail:]

    async def run_setup(self, commands: list[str]) -> None:
        for cmd in commands:
            proc = await asyncio.create_subprocess_shell(
                cmd, cwd=self.app_dir, env=self.env, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, start_new_session=True)
            out, _ = await proc.communicate()
            if proc.returncode != 0:
                tail = redact(out.decode(errors="replace")[-500:], self.secrets)
                raise RuntimeError(f"setup command failed ({proc.returncode}): {cmd}\n{tail}")

    async def start(self, name: str, spec: ServiceSpec) -> None:
        proc = await asyncio.create_subprocess_exec(
            "/bin/sh", "-c", spec.command, cwd=self.app_dir / spec.cwd, env=self.env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            start_new_session=True)
        self._procs[name] = proc
        self._readers.append(asyncio.create_task(self._pump(name, proc)))

    async def _pump(self, name: str, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout is not None
        async for raw in proc.stdout:
            self._logs[name].append(redact(raw.decode(errors="replace").rstrip("\n"), self.secrets))

    def exited(self) -> str | None:
        """Name of a service whose process already exited, if any."""
        return next((n for n, p in self._procs.items() if p.returncode is not None), None)

    async def wait_healthy(self, urls: list[str], timeout: float) -> None:
        deadline = asyncio.get_running_loop().time() + timeout
        for url in urls:
            while not await asyncio.to_thread(_http_ok, url):
                if (dead := self.exited()) is not None:
                    raise RuntimeError(f"service {dead} exited during startup")
                if asyncio.get_running_loop().time() > deadline:
                    raise RuntimeError(f"timeout waiting for {url}")
                await asyncio.sleep(0.5)

    async def stop_all(self) -> None:
        for proc in self._procs.values():
            _signal_group(proc.pid, signal.SIGTERM)
        deadline = asyncio.get_running_loop().time() + self.grace_seconds
        for proc in self._procs.values():
            try:
                await asyncio.wait_for(proc.wait(), max(0, deadline - asyncio.get_running_loop().time()))
            except TimeoutError:
                pass
            # The shell may be gone while a child in the same group survives.
            while _group_alive(proc.pid) and asyncio.get_running_loop().time() < deadline:
                await asyncio.sleep(0.1)
            _signal_group(proc.pid, signal.SIGKILL)
        for proc in self._procs.values():
            await proc.wait()
        for t in self._readers:
            t.cancel()
        self._procs.clear()
        self._readers.clear()


def _http_ok(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=2) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def _signal_group(pgid: int, sig: signal.Signals) -> None:
    try:
        os.killpg(pgid, sig)
    except ProcessLookupError:
        pass


def _group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
