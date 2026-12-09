"""Container tests. Run with RUN_DOCKER_TESTS=1 uv run pytest -m docker (needs a Docker daemon).

If your network intercepts TLS, set SANDBOX_EXTRA_CA=/path/to/ca.pem so the image build can
reach the package registries (passed as a build secret, never stored in the image).
"""

import json
import os
import subprocess
import time
import urllib.request
import uuid
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(os.environ.get("RUN_DOCKER_TESTS") != "1", reason="RUN_DOCKER_TESTS!=1"),
]

REPO = Path(__file__).parents[3]
IMAGE = "sandbox:dev"
LIMITS = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges",
          "--memory", "2g", "--cpus", "2", "--pids-limit", "512"]


def docker(*args, check=True):
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check)


def get(url):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer test-token"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.read().decode()


def host_port(name, container_port):
    out = docker("port", name, f"{container_port}/tcp").stdout.splitlines()[0]
    return out.rsplit(":", 1)[1]


class Container:
    def __init__(self):
        self.name = f"sbx-test-{uuid.uuid4().hex[:8]}"
        docker("run", "-d", "--name", self.name, *LIMITS, "-e", "WORKSPACE_ID=ws-test", "-e", "WORKER_TOKEN=test-token",
               "-p", "127.0.0.1::9000", "-p", "127.0.0.1::5173", IMAGE)
        self.api = f"http://127.0.0.1:{host_port(self.name, 9000)}"
        self.preview = f"http://127.0.0.1:{host_port(self.name, 5173)}"

    def wait_ready(self, timeout=180):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                state = json.loads(get(f"{self.api}/state")[1])
                if state["state"] == "READY":
                    return state
                assert state["state"] != "FAILED", docker("logs", self.name).stdout
            except OSError:
                pass
            time.sleep(1)
        raise AssertionError("not READY: " + docker("logs", self.name, check=False).stdout)

    def remove(self):
        docker("rm", "-f", self.name, check=False)


@pytest.fixture(scope="module", autouse=True)
def image():
    cmd = ["docker", "build", "-f", "sandbox/Dockerfile", "-t", IMAGE]
    if ca := os.environ.get("SANDBOX_EXTRA_CA"):
        cmd += ["--secret", f"id=extra_ca,src={ca}"]
    subprocess.run([*cmd, "."], cwd=REPO, check=True, capture_output=True)


@pytest.fixture
def containers():
    made = []

    def make():
        made.append(Container())
        return made[-1]

    yield make
    for c in made:
        c.remove()


def test_container_ready_preview_diff_and_clean_stop(containers):
    c = containers()
    state = c.wait_ready()
    assert state["preview_ready"] and state["base_commit"]
    assert get(f"{c.preview}/")[0] == 200
    assert json.loads(get(f"{c.api}/diff")[1])["files"] == []
    assert int(docker("exec", c.name, "id", "-u").stdout) != 0
    started = time.monotonic()
    docker("stop", c.name)
    assert time.monotonic() - started < 9  # did not wait for the SIGKILL
    info = docker("inspect", "-f", "{{.State.Running}} {{.State.ExitCode}}", c.name).stdout.split()
    assert info[0] == "false" and int(info[1]) in (0, 143)


def test_workspaces_do_not_share_files(containers):
    a, b = containers(), containers()
    a.wait_ready()
    b.wait_ready()
    docker("exec", a.name, "sh", "-c", "echo hi > /workspace/app/only_in_a.txt")
    assert [f["path"] for f in json.loads(get(f"{a.api}/diff")[1])["files"]] == ["only_in_a.txt"]
    assert json.loads(get(f"{b.api}/diff")[1])["files"] == []
