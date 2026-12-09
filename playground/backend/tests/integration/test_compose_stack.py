"""Stack tests with real Docker. Run with RUN_DOCKER_TESTS=1 uv run pytest -m docker.

On networks that intercept TLS set SANDBOX_EXTRA_CA=/path/to/ca.pem: the sandbox image is then
built first with that build secret (compose reuses the cached layers).
Tests run in file order; the last ones destroy workspaces.
The user's `.env` is never read or written: compose gets a temporary copy of `.env.example` through
`--env-file` and an override of the backend `env_file`.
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

pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(os.environ.get("RUN_DOCKER_TESTS") != "1", reason="RUN_DOCKER_TESTS!=1"),
]

REPO = Path(__file__).parents[4]
API = "http://127.0.0.1:8000/api"
LABEL = "label=com.coding-agent-playground.managed=true"


COMPOSE = ["docker", "compose"]  # filled in by the `stack` fixture


def run(*args, check=True, env=None):
    return subprocess.run(args, cwd=REPO, capture_output=True, text=True, check=check, env=env)


def compose(*args, check=True):
    return run(*COMPOSE, *args, check=check, env={**os.environ, "AWS_PROFILE": ""})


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
        except OSError:
            pass
        time.sleep(1)
    raise AssertionError(f"timeout waiting for {what}")


def wait_ready(workspace_id):
    def check():
        _, ws = api("GET", f"/workspaces/{workspace_id}")
        assert ws["status"] != "FAILED", ws
        return ws["status"] == "READY"
    wait_for(check, 240, f"{workspace_id} READY")


def ps(kind):
    return run("docker", kind, "ls" if kind == "network" else "ps", *(["-a"] if kind == "container" else []),
               "--filter", LABEL, "-q").stdout.split()


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("compose")
    (tmp / "stack.env").write_text((REPO / ".env.example").read_text())
    (tmp / "override.yaml").write_text(
        f"services:\n  playground-backend:\n    env_file: !override\n      - {tmp / 'stack.env'}\n")
    COMPOSE[:] = ["docker", "compose", "--env-file", str(tmp / "stack.env"),
                  "-f", "compose.yaml", "-f", str(tmp / "override.yaml")]
    ca = os.environ.get("SANDBOX_EXTRA_CA")
    if ca:
        run("docker", "build", "--secret", f"id=extra_ca,src={ca}", "-f", "sandbox/Dockerfile",
            "-t", "coding-agent-playground-sandbox:dev", ".")
    try:
        compose("up", "--build", "-d")
        wait_for(lambda: call("GET", f"{API}/health")[0] == 200, 60, "backend health")
        yield
    finally:
        compose("down", "-v", "--remove-orphans", check=False)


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
    names = compose("ps", "-a", "--format", "{{.Service}} {{.State}} {{.ExitCode}}").stdout
    assert "playground-backend running" in names and "preview-gateway running" in names
    assert "sandbox-image exited 0" in names
    ports = compose("ps", "--format", "{{.Ports}}").stdout
    assert "0.0.0.0" not in ports and "127.0.0.1:8000->8000" in ports


def test_preview_csp_and_websocket(workspaces):
    a = workspaces[0]
    assert a["preview_url"] == "http://localhost:8101"
    status, headers, body = call("GET", "http://127.0.0.1:8101/")
    assert status == 200 and "<html" in body.lower()
    assert headers["Content-Security-Policy"] == "frame-ancestors http://localhost:8080"
    # Vite requires the token embedded in its client for the HMR WebSocket.
    token = re.search(r'const wsToken = "([^"]+)"', call("GET", "http://127.0.0.1:8101/@vite/client")[2])[1]
    request = (f"GET /?token={token} HTTP/1.1\r\nHost: localhost:8101\r\nUpgrade: websocket\r\n"
               "Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
               "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: vite-hmr\r\n"
               "Origin: http://localhost:8101\r\n\r\n")
    with socket.create_connection(("127.0.0.1", 8101), timeout=10) as s:
        s.sendall(request.encode())
        assert s.recv(200).split(b"\r\n")[0].split()[1] == b"101"


def test_diff_is_per_workspace(workspaces):
    a, b = workspaces
    assert b["preview_port"] == 8102
    run("docker", "exec", "sandbox-8101", "touch", "/workspace/app/a.txt")
    _, diff_a = api("GET", f"/workspaces/{a['id']}/diff")
    _, diff_b = api("GET", f"/workspaces/{b['id']}/diff")
    assert [f["path"] for f in diff_a["files"]] == ["a.txt"]
    assert diff_b["files"] == []
    assert call("GET", "http://127.0.0.1:8102/")[0] == 200


PROBE = ("import socket,sys\n"
         "try:\n socket.create_connection((sys.argv[1], int(sys.argv[2])), 3).close(); print('open')\n"
         "except OSError as e:\n print('unreachable')\n")


def reachable(container, host, port):
    """TCP connect from INSIDE `container`."""
    out = run("docker", "exec", container, "python3", "-c", PROBE, host, str(port)).stdout.strip()
    return out == "open"


def ips(container, network_prefix="cap-"):
    fmt = "{{range $n, $c := .NetworkSettings.Networks}}{{$n}}={{$c.IPAddress}} {{end}}"
    pairs = run("docker", "inspect", container, "--format", fmt).stdout.split()
    return [p.split("=")[1] for p in pairs if p.startswith(network_prefix)]


def assert_isolated(src):
    """From INSIDE `src` (workspace A): no backend, no gateway, no workspace B."""
    # The sandbox must not reach the Playground API (docker.sock owner), by name or by any IP.
    backend_ips = ips("playground-backend")
    assert backend_ips, "backend must be attached to the cap-* networks"
    assert not reachable(src, "playground-backend", 8000)
    for ip in backend_ips:
        assert not reachable(src, ip, 8000)
    # ...nor the preview gateway (previews of other workspaces), by name or by any IP.
    gateway_ips = ips("preview-gateway")
    assert gateway_ips
    for port in range(8101, 8106):
        assert not reachable(src, "preview-gateway", port)
        for ip in gateway_ips:
            assert not reachable(src, ip, port)
    # ...nor workspace B directly (worker 9000, Vite 5173), by name or by its IP.
    for host in ["sandbox-8102", *ips("sandbox-8102")]:
        for port in (9000, 5173):
            assert not reachable(src, host, port)


def assert_normal_flow(a, b):
    """The manager still talks to the workers and the published previews are served."""
    assert api("GET", f"/workspaces/{a['id']}/health")[1]["status"] == "ok"
    assert api("GET", f"/workspaces/{a['id']}/diff")[0] == 200
    assert reachable("sandbox-8101", "127.0.0.1", 5173) and reachable("sandbox-8101", "127.0.0.1", 9000)
    assert call("GET", "http://127.0.0.1:8101/")[0] == 200
    assert call("GET", "http://127.0.0.1:8102/")[0] == 200
    assert api("GET", f"/workspaces/{b['id']}/health")[1]["status"] == "ok"


def test_sandbox_cannot_reach_backend_or_other_workspaces(workspaces):
    a, b = workspaces
    assert_isolated("sandbox-8101")
    assert_normal_flow(a, b)


def test_isolation_survives_gateway_restart(workspaces):
    """B1: after a restart the engine may reorder interfaces; nginx must still listen only on ingress."""
    a, b = workspaces
    for command in (("docker", "restart", "preview-gateway"), (*COMPOSE, "restart", "preview-gateway")):
        run(*command)
        wait_for(lambda: call("GET", "http://127.0.0.1:8101/")[0] == 200, 60, "preview 8101 after restart")
        # nginx listens only on one address, inside the fixed ingress subnet, and not on any cap-* IP.
        listen = run("docker", "exec", "preview-gateway", "cat", "/etc/nginx/listen.conf").stdout
        addresses = set(re.findall(r"listen ([\d.]+):\d+;", listen))
        assert len(addresses) == 1
        (address,) = addresses
        assert address.startswith("172.31.77."), listen
        assert address not in ips("preview-gateway")
        assert_isolated("sandbox-8101")
        assert_normal_flow(a, b)


def test_gateway_script_fails_on_wrong_subnet(stack):
    out = run("docker", "exec", "-e", "INGRESS_SUBNET=10.99.99.0/24", "preview-gateway",
              "/docker-entrypoint.d/15-listen-ip.sh", check=False)
    assert out.returncode != 0 and "no address in ingress subnet" in out.stderr


def cap_gateways():
    """Gateway IPs of the cap-* bridge networks (the host side of each, as seen from a sandbox)."""
    fmt = "{{range .IPAM.Config}}{{.Gateway}} {{end}}"
    names = run("docker", "network", "ls", "--filter", LABEL, "--format", "{{.Name}}").stdout.split()
    return [g for n in names for g in run("docker", "network", "inspect", n, "--format", fmt).stdout.split()]


HOST_PORTS = (8000, *range(8101, 8106))
API_PROBE = ("import urllib.request as u\n"
             "r = u.Request('http://host.docker.internal:8000/api/workspaces', headers={'Host': 'localhost'})\n"
             "print(u.urlopen(r, timeout=5).status)\n")


def test_sandbox_cannot_reach_cap_bridge_gateway_ports(workspaces):
    """B2 (verified NOT reachable): the cap-* bridge gateway IP does not expose the host ports."""
    gateways = cap_gateways()
    assert gateways
    for host in gateways:
        for port in HOST_PORTS:
            assert not reachable("sandbox-8101", host, port), f"{host}:{port}"


def test_known_limitation_sandbox_reaches_host_published_ports(workspaces):
    """Limitacion conocida y aceptada del PoC (B2): este test FIJA lo que hoy es alcanzable.

    En Docker Desktop (macOS) un sandbox llega a los puertos publicados en el host via
    host.docker.internal:8000 y :8101-8105, y con un Host forjado (evade TrustedHost)
    GET /api/workspaces devuelve 200 sin autenticacion. Si este test falla porque dejo de ser
    alcanzable, actualizar la documentacion (README del playground, HANDOFF.md y spec 07).
    """
    src = "sandbox-8101"
    results = {f"host.docker.internal:{p}": reachable(src, "host.docker.internal", p) for p in HOST_PORTS}
    assert all(results.values()), results
    api_call = run("docker", "exec", src, "python3", "-c", API_PROBE, check=False)
    assert api_call.returncode == 0 and api_call.stdout.strip() == "200", api_call.stderr[-200:]


def test_sandbox_hardening_and_isolation(workspaces):
    fmt = ("{{.Config.User}}|{{.HostConfig.CapDrop}}|{{.HostConfig.SecurityOpt}}|{{.HostConfig.Memory}}|"
           "{{.HostConfig.NanoCpus}}|{{.HostConfig.PidsLimit}}|{{.HostConfig.Privileged}}|"
           "{{len .Mounts}}|{{len .HostConfig.PortBindings}}")
    out = run("docker", "inspect", "sandbox-8101", "--format", fmt).stdout.strip()
    user, caps, sec, mem, cpus, pids, priv, mounts, bindings = out.split("|")
    assert user not in ("", "root", "0")
    assert caps == "[ALL]" and "no-new-privileges" in sec
    assert (mem, cpus, pids, priv, mounts, bindings) == ("2147483648", "2000000000", "512", "false", "0", "0")
    for name in ("preview-gateway", "sandbox-8101"):
        mounts = run("docker", "inspect", name, "--format", "{{range .Mounts}}{{.Source}} {{end}}").stdout
        assert "docker.sock" not in mounts
    # The worker API needs the shared token: the gateway cannot use it without one.
    unauth = run("docker", "exec", "preview-gateway", "wget", "-qO-", "http://sandbox-8101:9000/state", check=False)
    assert unauth.returncode != 0


def test_destroy_frees_resources_and_port(workspaces):
    a, b = workspaces
    assert call("DELETE", f"{API}/workspaces/{a['id']}")[0] == 204
    names = run("docker", "ps", "-a", "--format", "{{.Names}}").stdout.split()
    assert "sandbox-8101" not in names and "sandbox-8102" in names
    assert len(ps("network")) == 1
    assert api("GET", f"/workspaces/{b['id']}")[1]["status"] == "READY"
    assert call("GET", "http://127.0.0.1:8102/")[0] == 200
    status, c = api("POST", "/workspaces")
    assert status == 202 and c["preview_port"] == 8101


def test_restart_removes_orphans(workspaces):
    assert ps("container")
    compose("restart", "playground-backend")
    wait_for(lambda: call("GET", f"{API}/health")[0] == 200, 60, "backend health")
    assert api("GET", "/workspaces")[1] == []
    assert ps("container") == [] and ps("network") == []
