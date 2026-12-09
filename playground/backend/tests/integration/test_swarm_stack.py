"""Stack tests on a real single-node Swarm. Run with RUN_SWARM_TESTS=1 uv run pytest -m docker_swarm.

Skipped unless the local Docker is already an active Swarm manager. Never runs `docker swarm
init` or `docker swarm leave`: only the `cap` stack and its test images are created and removed.
On networks that intercept TLS set SANDBOX_EXTRA_CA=/path/to/ca.pem (used as the `extra_ca`
build secret of the sandbox and frontend images). Tests run in file order.
"""

import json
import os
import re
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest


def _swarm_manager() -> bool:
    try:
        out = subprocess.run(
            ["docker", "info", "--format", "{{.Swarm.LocalNodeState}} {{.Swarm.ControlAvailable}}"],
            capture_output=True, text=True, timeout=20, check=False).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return False
    return out == ["active", "true"]


pytestmark = [
    pytest.mark.docker_swarm,
    pytest.mark.skipif(os.environ.get("RUN_SWARM_TESTS") != "1", reason="RUN_SWARM_TESTS!=1"),
    pytest.mark.skipif(not _swarm_manager(), reason="Docker is not an active Swarm manager"),
]

REPO = Path(__file__).parents[4]
API = "http://127.0.0.1:8000/api"
FRONTEND_PORT = 8090  # 8080 is often taken on developer machines
LABEL = "label=com.coding-agent-playground.managed=true"
IMAGES = {"BACKEND_IMAGE": "cap-test-backend:swarm", "FRONTEND_IMAGE": "cap-test-frontend:swarm"}
SANDBOX_IMAGE = "coding-agent-playground-sandbox:dev"


def run(*args, check=True, env=None):
    return subprocess.run(args, cwd=REPO, capture_output=True, text=True, check=check, env=env)


def call(method, url, timeout=15):
    req = urllib.request.Request(url, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode()


def api(method, path):
    status, _, body = call(method, API + path)
    return status, json.loads(body) if body else None


def wait_for(cond, timeout, what):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if (value := cond()):
                return value
        except (OSError, AssertionError):
            pass
        time.sleep(1)
    raise AssertionError(f"timeout waiting for {what}")


def wait_ready(workspace_id):
    def check():
        _, ws = api("GET", f"/workspaces/{workspace_id}")
        assert ws["status"] != "FAILED", ws
        return ws["status"] == "READY"
    wait_for(check, 240, f"{workspace_id} READY")


def sandbox_services():
    return run("docker", "service", "ls", "--filter", LABEL, "-q").stdout.split()


def task_container(port):
    return wait_for(lambda: run("docker", "ps", "-q", "--filter", f"name=sandbox-{port}.").stdout.strip(),
                    30, f"task container of sandbox-{port}")


def tcp(container, host, port):
    code = ("import socket,sys\ns=socket.socket();s.settimeout(2)\n"
            f"try: s.connect(({host!r},{port}));print('OPEN')\n"
            "except Exception as e: print(type(e).__name__)")
    return subprocess.run(["docker", "exec", "-i", container, "python3", "-"], input=code,
                          capture_output=True, text=True, check=False).stdout.strip()


@pytest.fixture(scope="module")
def stack():
    ca = os.environ.get("SANDBOX_EXTRA_CA")
    secret = ["--secret", f"id=extra_ca,src={ca}"] if ca else []
    run("docker", "build", *secret, "-f", "sandbox/Dockerfile", "-t", SANDBOX_IMAGE, ".")
    run("docker", "build", "-f", "playground/backend/Dockerfile", "-t", IMAGES["BACKEND_IMAGE"], ".")
    run("docker", "build", *secret, "-t", IMAGES["FRONTEND_IMAGE"], "playground/frontend")
    subnet = run("docker", "network", "inspect", "docker_gwbridge", "--format",
                 "{{(index .IPAM.Config 0).Subnet}}").stdout.strip()
    values = {**IMAGES, "GATEWAY_IMAGE": "nginx:1.28.0-alpine", "SANDBOX_IMAGE": SANDBOX_IMAGE,
              "PREVIEW_PUBLIC_HOST": "localhost", "FRONTEND_PORT": str(FRONTEND_PORT),
              "PLAYGROUND_ORIGIN": f"http://localhost:{FRONTEND_PORT}", "GWBRIDGE_SUBNET": subnet}
    env = {**os.environ, **values}  # no credentials: the real environment is not copied to a file
    try:
        run("docker", "stack", "deploy", "-c", "stack.yml", "cap", env=env)
        wait_for(lambda: call("GET", f"{API}/health")[0] == 200, 120, "backend health")
        yield
    finally:
        run("docker", "stack", "rm", "cap", check=False)
        for service in sandbox_services():
            run("docker", "service", "rm", service, check=False)
        wait_for(lambda: not run("docker", "network", "ls", "--filter", "name=cap-", "-q").stdout.strip(),
                 90, "cap-* networks removed")
        run("docker", "rmi", *IMAGES.values(), check=False)


@pytest.fixture(scope="module")
def workspaces(stack):
    created = []
    for _ in range(2):
        status, ws = api("POST", "/workspaces")
        assert status == 202 and ws["status"] == "CREATING"
        created.append(ws)
    for ws in created:
        wait_ready(ws["id"])
    return created


def test_stack_is_up(stack):
    def converged():
        out = run("docker", "stack", "services", "cap", "--format", "{{.Name}} {{.Replicas}}").stdout
        return sorted(out.splitlines()) == ["cap_playground-backend 1/1", "cap_playground-frontend 1/1",
                                            "cap_preview-gateway 1/1"]
    wait_for(converged, 180, "stack replicas 1/1")
    assert call("GET", f"{API}/health")[2] == '{"status":"ok"}'
    assert call("GET", f"http://127.0.0.1:{FRONTEND_PORT}/api/health")[2] == '{"status":"ok"}'


def test_sandbox_service_and_controls(workspaces):
    assert sorted(run("docker", "service", "ls", "--filter", LABEL, "--format", "{{.Name}}").stdout.split()) \
        == ["sandbox-8101", "sandbox-8102"]
    out = run("docker", "inspect", task_container(8101), "--format",
              "Memory={{.HostConfig.Memory}} Nano={{.HostConfig.NanoCpus}} Pids={{.HostConfig.PidsLimit}} "
              "CapDrop={{.HostConfig.CapDrop}} SecOpt={{.HostConfig.SecurityOpt}} User={{.Config.User}} "
              "Mounts={{.Mounts}}").stdout
    assert "Memory=2147483648" in out and "Nano=2000000000" in out and "Pids=512" in out
    assert "CapDrop=[ALL]" in out and "no-new-privileges=true" in out
    assert "User=sandbox" in out and "Mounts=[]" in out
    published = run("docker", "service", "inspect", "sandbox-8101", "--format",
                    "{{json .Endpoint.Spec.Ports}}").stdout.strip()
    assert published in ("null", "[]", "")


def test_preview_csp_and_websocket(workspaces):
    status, headers, body = call("GET", "http://127.0.0.1:8101/")
    assert status == 200 and "<html" in body.lower()
    assert headers["Content-Security-Policy"] == f"frame-ancestors http://localhost:{FRONTEND_PORT}"
    token = re.search(r'const wsToken = "([^"]+)"', call("GET", "http://127.0.0.1:8101/@vite/client")[2])[1]
    request = (f"GET /?token={token} HTTP/1.1\r\nHost: localhost:8101\r\nUpgrade: websocket\r\n"
               "Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
               "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: vite-hmr\r\n"
               "Origin: http://localhost:8101\r\n\r\n")
    with socket.create_connection(("127.0.0.1", 8101), timeout=10) as s:
        s.sendall(request.encode())
        assert s.recv(200).split(b"\r\n")[0].split()[1] == b"101"


def test_diff_is_per_workspace_and_sandboxes_are_isolated(workspaces):
    a, b = workspaces
    c1, c2 = task_container(8101), task_container(8102)
    run("docker", "exec", c1, "touch", "/workspace/app/a.txt")
    assert "a.txt" in json.dumps(api("GET", f"/workspaces/{a['id']}/diff")[1])
    assert "a.txt" not in json.dumps(api("GET", f"/workspaces/{b['id']}/diff")[1])
    # Criterion: sandbox-8102 does not resolve from sandbox 8101, nor is its task IP reachable.
    assert run("docker", "exec", c1, "sh", "-c", "getent hosts sandbox-8102", check=False).stdout.strip() == ""
    ip2 = run("docker", "inspect", c2, "--format",
              "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}").stdout.strip()
    assert tcp(c1, ip2, 9000) != "OPEN" and tcp(c1, ip2, 5173) != "OPEN"
    # Nothing listens on the cap-slot-* addresses of the backend and the gateway.
    for host in ("playground-backend", "preview-gateway"):
        for port in (8000, 8101, 8102):
            assert tcp(c1, host, port) != "OPEN", (host, port)


def test_destroy_one_keeps_the_other_and_reuses_the_port(workspaces):
    a, b = workspaces
    assert api("DELETE", f"/workspaces/{a['id']}")[0] == 204
    wait_for(lambda: sandbox_services() and len(sandbox_services()) == 1, 30, "one sandbox service left")
    assert api("GET", f"/workspaces/{b['id']}")[1]["status"] == "READY"
    status, ws = api("POST", "/workspaces")
    assert status == 202 and ws["preview_port"] == 8101
    wait_ready(ws["id"])


def test_backend_restart_removes_orphans_and_destroy_removes_all(workspaces):
    assert len(sandbox_services()) == 2
    run("docker", "service", "update", "--force", "cap_playground-backend")
    assert wait_for(lambda: api("GET", "/workspaces")[1] == [] or None, 120, "workspaces reset") is not None
    assert sandbox_services() == []
    ws = api("POST", "/workspaces")[1]
    wait_ready(ws["id"])
    assert api("DELETE", f"/workspaces/{ws['id']}")[0] == 204
    wait_for(lambda: sandbox_services() == [], 30, "no labelled services")
