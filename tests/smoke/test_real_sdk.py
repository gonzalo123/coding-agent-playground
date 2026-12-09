"""Opt-in smoke test with the REAL Claude SDK. It costs tokens and runs once.

Run against the normal stack (`docker compose up --build -d` with real credentials):
    cd tests && RUN_REAL_SDK_TESTS=1 uv run pytest -m smoke_real_sdk -v -s
"""

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request

import pytest

pytestmark = pytest.mark.smoke_real_sdk

API = os.environ.get("PLAYGROUND_API", "http://127.0.0.1:8000/api")
TIMEOUT = float(os.environ.get("SMOKE_TIMEOUT_SECONDS", "900"))
PROMPT = ("Add a priority field to tasks. Before implementing anything, use AskUserQuestion to ask me "
          "exactly one question about the number of priority levels, with two or three options. "
          "Then implement it with a test and run the tests.")


def _has_credentials():
    if os.environ.get("ANTHROPIC_API_KEY"):
        return True
    return os.environ.get("CLAUDE_CODE_USE_BEDROCK") == "1" and bool(
        os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get("AWS_SECRET_ACCESS_KEY"))


@pytest.fixture(autouse=True)
def require_opt_in():
    if os.environ.get("RUN_REAL_SDK_TESTS") != "1":
        pytest.skip("RUN_REAL_SDK_TESTS!=1: the smoke test with the real SDK is opt-in (it costs tokens)")
    if not _has_credentials():
        pytest.skip("no provider credentials in the environment (ANTHROPIC_API_KEY, or "
                    "CLAUDE_CODE_USE_BEDROCK=1 with AWS credentials)")


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            text = r.read().decode()
            return r.status, json.loads(text) if text else None
    except urllib.error.HTTPError as e:
        return e.code, None


def wait_ready(workspace_id):
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        status = call("GET", f"/workspaces/{workspace_id}")[1]["status"]
        assert status != "FAILED"
        if status == "READY":
            return
        time.sleep(2)
    raise AssertionError("workspace did not reach READY")


def stream_until_completed(workspace_id):
    """Read the SSE stream, answer the first question with its first option; return all events."""
    events, deadline = [], time.monotonic() + TIMEOUT
    with urllib.request.urlopen(f"{API}/workspaces/{workspace_id}/events", timeout=60) as r:
        for raw in r:
            line = raw.decode().rstrip("\n")
            if not line.startswith("data: "):
                if time.monotonic() > deadline:
                    break
                continue
            event = json.loads(line[6:])
            events.append(event)
            if event["type"] == "question_required":
                p = event["payload"]
                first = p["questions"][0]["options"][0]["label"]
                answers = [{"selected": [first] if i == 0 else [q["options"][0]["label"]]}
                           for i, q in enumerate(p["questions"])]
                status, _ = call("POST", f"/workspaces/{workspace_id}/questions/{p['question_id']}/answer",
                                 {"answers": answers})
                assert status == 200
            if event["type"] in ("agent_completed", "agent_error", "workspace_failed"):
                return events
            if time.monotonic() > deadline:
                break
    raise AssertionError(f"no agent_completed within {TIMEOUT}s; got {[e['type'] for e in events]}")


def test_real_sdk_grilling_and_tests():
    print(f"\nWARNING: this test calls the real model and costs tokens (timeout {TIMEOUT:.0f}s).")
    status, workspace = call("POST", "/workspaces")
    assert status == 202
    workspace_id, port = workspace["id"], workspace["preview_port"]
    try:
        wait_ready(workspace_id)
        assert call("POST", f"/workspaces/{workspace_id}/prompt", {"prompt": PROMPT})[0] == 202
        events = stream_until_completed(workspace_id)
        types = [e["type"] for e in events]
        print("event types:", types)

        assert types.count("agent_started") == 1
        run_ids = {e["run_id"] for e in events
                   if e["type"] in ("agent_started", "question_required", "question_answered", "agent_completed")}
        assert len(run_ids) == 1 and None not in run_ids
        assert "agent_completed" in types
        answered = next(e for e in events if e["type"] == "question_answered")
        assert answered["payload"]["status"] == "answered"
        assert types.index("question_required") < types.index("question_answered") < types.index("agent_completed")

        diff = call("GET", f"/workspaces/{workspace_id}/diff")[1]
        assert diff["files"], "the diff is empty"

        container = f"sandbox-{port}"
        workspace_yaml = subprocess.run(["docker", "exec", container, "cat", "/workspace/app/.workspace.yaml"],
                                        capture_output=True, text=True, check=True).stdout
        tests_section = workspace_yaml.split("\ntests:\n", 1)[1]
        commands = re.findall(r"^  (\w+): (.+)$", tests_section, re.MULTILINE)
        assert commands, "no tests in .workspace.yaml"
        for name, command in commands:
            result = subprocess.run(["docker", "exec", "-w", "/workspace/app", container, "sh", "-c", command],
                                    capture_output=True, text=True, check=False)
            print(f"tests.{name}: exit {result.returncode}")
            assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    finally:
        call("DELETE", f"/workspaces/{workspace_id}")
