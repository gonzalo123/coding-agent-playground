"""Session fixture: the full stack (real images, scripted agent) plus per-test guards."""

import os
import socket

import pytest
from helpers import (
    API,
    PORTS,
    REPO,
    UI,
    api,
    compose,
    http,
    managed_resources,
    run,
    wait_for,
)


def _busy_ports():
    busy = []
    for port in PORTS:
        with socket.socket() as s:
            s.settimeout(1)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                busy.append(port)
    return busy


@pytest.fixture(scope="session")
def stack():
    if busy := _busy_ports():
        pytest.exit(f"Ports already in use: {busy}. Stop the other service (set FRONTEND_PORT to move "
                    f"the UI) before running the e2e tests.", returncode=2)
    env_file = REPO / ".env"
    created_env = not env_file.exists()
    if created_env:
        env_file.write_text((REPO / ".env.example").read_text())
    ca = os.environ.get("SANDBOX_EXTRA_CA")  # networks that intercept TLS: build secret, as in the READMEs
    secret = ["--secret", f"id=extra_ca,src={ca}"] if ca else []
    try:
        run("docker", "build", *secret, "-f", "sandbox/Dockerfile", "-t", "cap-sandbox-base:e2e", ".")
        if ca:  # the cached layers are reused by `compose up --build`
            run("docker", "build", *secret, "-t", "cap-e2e-playground-frontend", "playground/frontend")
        compose("up", "--build", "-d")
        wait_for(lambda: http("GET", f"{API}/health")[0] == 200, 90, "backend health")
        wait_for(lambda: http("GET", UI)[0] == 200, 90, "frontend")
        yield
    finally:
        compose("down", "-v", "--remove-orphans", check=False)
        leftovers = managed_resources()
        if created_env:
            env_file.unlink(missing_ok=True)
    assert not any(leftovers.values()), f"orphaned resources after down: {leftovers}"


@pytest.fixture(autouse=True)
def clean_workspaces(stack):
    yield
    for ws in api("GET", "/workspaces")[1]:
        api("DELETE", f"/workspaces/{ws['id']}")
    wait_for(lambda: not api("GET", "/workspaces")[1], 60, "workspaces destroyed")


@pytest.fixture(autouse=True)
def console_errors(page):
    """Fail the test on console errors (CSP violations included) or uncaught page errors."""
    errors = []
    page.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    yield errors
    assert not errors, errors


@pytest.fixture
def ui(page):
    page.goto(UI)
    return page


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {**browser_context_args, "viewport": {"width": 1440, "height": 900}}

