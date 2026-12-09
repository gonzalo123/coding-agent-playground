"""AWS_PROFILE support with real Docker. Run with RUN_DOCKER_TESTS=1 uv run pytest -m docker.

A fake profile in a temporary directory is mounted (read-only) into the backend only; no call to
Bedrock is made. The root `.env` is neither read nor written: `--env-file` plus an override of the backend `env_file`.
Set SANDBOX_EXTRA_CA as in test_compose_stack.py on networks that intercept TLS.
"""

import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest

pytestmark = [
    pytest.mark.docker,
    pytest.mark.skipif(os.environ.get("RUN_DOCKER_TESTS") != "1", reason="RUN_DOCKER_TESTS!=1"),
]

REPO = Path(__file__).parents[4]
API = "http://127.0.0.1:8000/api"
KEY, SECRET, TOKEN = "AKIAFAKEPROFILE0001", "fake-secret-key-for-the-profile-test", "fake-session-token-0123456789"


def run(*args, env=None, check=True):
    return subprocess.run(args, cwd=REPO, capture_output=True, text=True, check=check, env=env)


def get(path):
    with urllib.request.urlopen(API + path, timeout=15) as r:
        return r.status, json.loads(r.read().decode())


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


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("aws")
    aws = tmp / "aws"
    aws.mkdir()
    (aws / "config").write_text("[profile fake]\nregion = eu-west-3\n")
    (aws / "credentials").write_text(
        f"[fake]\naws_access_key_id = {KEY}\naws_secret_access_key = {SECRET}\naws_session_token = {TOKEN}\n")
    (tmp / "backend.env").write_text("CLAUDE_CODE_USE_BEDROCK=1\nAWS_PROFILE=fake\n")
    (tmp / "override.yaml").write_text(
        f"services:\n  playground-backend:\n    env_file: !override\n      - {tmp / 'backend.env'}\n")
    env = {**os.environ, "AWS_CONFIG_DIR": str(aws), "AWS_PROFILE": "fake"}
    # --env-file: compose does not even read the root `.env`. compose.aws.yaml opts into the mount.
    compose = ("docker", "compose", "--env-file", str(tmp / "backend.env"), "-f", "compose.yaml",
               "-f", "compose.aws.yaml", "-f", str(tmp / "override.yaml"))
    ca = os.environ.get("SANDBOX_EXTRA_CA")
    if ca:
        run("docker", "build", "--secret", f"id=extra_ca,src={ca}", "-f", "sandbox/Dockerfile",
            "-t", "coding-agent-playground-sandbox:dev", ".")
    try:
        run(*compose, "up", "--build", "-d", "playground-backend", "playground-frontend", "preview-edge", env=env)
        wait_for(lambda: get("/health")[0] == 200, 60, "backend health")
        yield aws
    finally:
        run(*compose, "down", "-v", "--remove-orphans", env=env, check=False)


def test_sandbox_gets_resolved_keys_and_no_profile(stack):
    aws_dir = stack
    req = urllib.request.Request(API + "/workspaces", method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        assert r.status == 202
        ws = json.loads(r.read().decode())

    def ready():
        status = get(f"/workspaces/{ws['id']}")[1]["status"]
        assert status != "FAILED"
        return status == "READY"

    wait_for(ready, 240, "workspace READY")
    box = f"sandbox-{ws['preview_port']}"
    env = dict(line.split("=", 1) for line in run("docker", "exec", box, "env").stdout.splitlines() if "=" in line)
    assert (env["AWS_ACCESS_KEY_ID"], env["AWS_SECRET_ACCESS_KEY"], env["AWS_SESSION_TOKEN"]) == (KEY, SECRET, TOKEN)
    assert env["AWS_REGION"] == "eu-west-3"
    assert "AWS_PROFILE" not in env and "AWS_CONFIG_FILE" not in env
    assert run("docker", "exec", box, "sh", "-c", "ls -d ~/.aws /root/.aws /home/*/.aws", check=False).returncode != 0
    # Only the backend mounts the profile (destination /root/.aws or the host source), read-only.
    for name in ("playground-frontend", "preview-gateway", "preview-edge", box):
        mounts = run("docker", "inspect", name, "--format",
                     "{{range .Mounts}}{{.Source}}>{{.Destination}} {{end}}").stdout.split()
        assert all(m.split(">")[1] != "/root/.aws" and m.split(">")[0] != str(aws_dir) for m in mounts), (name, mounts)
    mode = run("docker", "inspect", "playground-backend", "--format",
               "{{range .Mounts}}{{if eq .Destination \"/root/.aws\"}}{{.RW}}{{end}}{{end}}").stdout.strip()
    assert mode == "false"
    # The backend does not log the credentials.
    logs = run("docker", "logs", "playground-backend").stdout + run("docker", "logs", "playground-backend").stderr
    assert SECRET not in logs and TOKEN not in logs


def test_base_compose_does_not_mount_aws_and_override_mounts_only_backend(tmp_path):
    (tmp_path / "e").write_text("")
    env = {**os.environ, "AWS_CONFIG_DIR": "/some/aws"}

    def mounts(*files):
        args = [a for f in files for a in ("-f", f)]
        out = run("docker", "compose", "--env-file", str(tmp_path / "e"), *args, "config", "--format", "json",
                  env=env).stdout
        return {n: [v["target"] for v in s.get("volumes", [])] for n, s in json.loads(out)["services"].items()}

    assert not any("/root/.aws" in v for v in mounts("compose.yaml").values())
    with_aws = mounts("compose.yaml", "compose.aws.yaml")
    assert [n for n, v in with_aws.items() if "/root/.aws" in v] == ["playground-backend"]
