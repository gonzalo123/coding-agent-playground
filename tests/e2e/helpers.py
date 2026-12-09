"""Helpers shared by the e2e tests: Docker, HTTP API, SSE reading (stdlib) and UI actions (Playwright)."""

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, expect

REPO = Path(__file__).parents[2]
FRONTEND_PORT = int(os.environ.get("FRONTEND_PORT", "8080"))
UI = f"http://localhost:{FRONTEND_PORT}"
API = "http://127.0.0.1:8000/api"
LABEL = "label=com.coding-agent-playground.managed=true"
PROJECT = "cap-e2e"
COMPOSE_FILES = ["-f", "compose.yaml", "-f", "tests/e2e/compose.e2e.yaml"]
ENV_FILE = "tests/e2e/.env.e2e"
PORTS = [8000, FRONTEND_PORT, *range(8101, 8106)]


def run(*args, check=True, env=None):
    return subprocess.run(args, cwd=REPO, capture_output=True, text=True, check=check, env=env)


def compose_env():
    return {**os.environ, "FRONTEND_PORT": str(FRONTEND_PORT), "PLAYGROUND_ORIGIN": UI, "AWS_PROFILE": ""}


def compose(*args, check=True):
    return run("docker", "compose", "-p", PROJECT, *COMPOSE_FILES, "--env-file", ENV_FILE, *args,
               check=check, env=compose_env())


def http(method, url, body=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def api(method, path, body=None):
    status, text = http(method, API + path, body)
    return status, (json.loads(text) if text else None)


def wait_for(cond, timeout, what, interval=1.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if value := cond():
                return value
        except OSError:
            pass
        time.sleep(interval)
    raise AssertionError(f"timeout waiting for {what}")


def wait_ready(workspace_id, timeout=300):
    def check():
        _, ws = api("GET", f"/workspaces/{workspace_id}")
        assert ws["status"] != "FAILED", ws
        return ws["status"] == "READY"
    wait_for(check, timeout, f"{workspace_id} READY")


def read_events(workspace_id, until, timeout=60):
    """Read the SSE stream from the start until `until(events)` is true; returns the events."""
    events = []
    deadline = time.monotonic() + timeout
    with urllib.request.urlopen(f"{API}/workspaces/{workspace_id}/events", timeout=30) as r:
        for raw in r:
            line = raw.decode().rstrip("\n")
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
                if until(events):
                    return events
            if time.monotonic() > deadline:
                break
    raise AssertionError(f"timeout reading events; got {[e['type'] for e in events]}")


def managed_resources():
    """Containers, networks and Swarm services carrying the managed label."""
    out = {
        "containers": run("docker", "ps", "-a", "--filter", LABEL, "-q").stdout.split(),
        "networks": run("docker", "network", "ls", "--filter", LABEL, "-q").stdout.split(),
    }
    services = run("docker", "service", "ls", "--filter", LABEL, "-q", check=False)
    out["services"] = services.stdout.split() if services.returncode == 0 else []
    return out


# --- UI helpers (Playwright, selectors by role and accessible name) -------------------------

PREVIEW_IFRAME = "iframe[title='Application preview']"
IFRAME_SANDBOX = "allow-scripts allow-same-origin allow-forms allow-popups"
PROMPT_A = ("Change the application title to My Task Manager and give completed tasks a green "
            "background. Run the relevant checks.")
PROMPT_B = ("Add a priority system to the task tracker. Before implementing anything, use "
            "AskUserQuestion to interview me about the requirements.")


def badge(page: Page):
    return page.locator("header > span")


def workspace_button(page: Page):
    return page.locator("header").get_by_role("button", name=re.compile(r"No workspace|task-tracker"))


def ui_create_workspace(page: Page):
    """Create a workspace from the header menu and wait until it is READY; returns its id."""
    workspace_button(page).click()
    page.get_by_role("menuitem", name="New workspace").click()
    expect(badge(page)).to_have_text("READY", timeout=300_000)
    return api("GET", "/workspaces")[1][-1]["id"]


def preview(page: Page):
    return page.frame_locator(PREVIEW_IFRAME)


def send_prompt(page: Page, text: str):
    page.get_by_placeholder("Send a message…").fill(text)
    page.get_by_role("button", name="Send").click()


def completed_notices(page: Page):
    return page.get_by_text(re.compile(r"^Completed in "))


def open_tab(page: Page, name: str):
    page.get_by_role("button", name=name, exact=True).click()


def answer_priority_form(page: Page):
    """Answer both questions of the scripted `priority` form and press Continue."""
    continue_button = page.get_by_role("button", name="Continue")
    expect(page.get_by_text("How many priority levels?")).to_be_visible(timeout=60_000)
    expect(page.get_by_text("How should priority be shown?")).to_be_visible()
    expect(continue_button).to_be_disabled()
    page.get_by_label("Three levels").check()
    expect(continue_button).to_be_disabled()  # the second question is still unanswered
    page.get_by_label("List").check()
    page.get_by_label("Badge").check()
    expect(continue_button).to_be_enabled()
    continue_button.click()


def wait_hmr_connected(page: Page, timeout=30):
    """Vite only pushes updates to connected clients: wait for its HMR socket before the agent edits."""
    wait_for(lambda: any("[vite] connected" in m.text for m in page.console_messages()), timeout,
             "Vite HMR connection")
