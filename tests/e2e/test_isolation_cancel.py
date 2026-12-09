"""Scenarios E and F, reload, workspace limit and orphan resources."""

import re

import pytest
from helpers import (
    PROMPT_A,
    api,
    badge,
    completed_notices,
    http,
    managed_resources,
    preview,
    read_events,
    send_prompt,
    ui_create_workspace,
    wait_for,
    wait_hmr_connected,
    wait_ready,
    workspace_button,
)
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e

ANSWER = {"answers": [{"selected": ["Yes"]}]}


def test_scenario_e_workspaces_are_isolated(ui):
    ids = []
    for _ in range(2):
        status, ws = api("POST", "/workspaces")
        assert status == 202
        ids.append(ws["id"])
    for workspace_id in ids:
        wait_ready(workspace_id)
    first, second = (api("GET", f"/workspaces/{i}")[1] for i in ids)
    assert first["preview_port"] != second["preview_port"]

    ui.reload()  # the UI selects the first workspace
    expect(ui.locator("header > span")).to_have_text("READY", timeout=60_000)
    wait_hmr_connected(ui)
    send_prompt(ui, PROMPT_A)
    expect(preview(ui).get_by_role("heading", name="My Task Manager")).to_be_visible(timeout=60_000)
    expect(completed_notices(ui)).to_have_count(1, timeout=60_000)

    assert api("GET", f"/workspaces/{first['id']}/diff")[1]["files"] != []
    assert api("GET", f"/workspaces/{second['id']}/diff")[1]["files"] == []
    status, html = http("GET", f"http://127.0.0.1:{second['preview_port']}/")
    assert status == 200 and "Task Tracker" in html

    # A question pending in the first workspace cannot be answered through the second one.
    send_prompt(ui, "wait")
    events = read_events(first["id"], lambda ev: any(e["type"] == "question_required" for e in ev))
    question_id = next(e for e in events if e["type"] == "question_required")["payload"]["question_id"]
    status, _ = http("POST", f"http://127.0.0.1:8000/api/workspaces/{second['id']}/questions/{question_id}/answer",
                     ANSWER)
    assert status == 404
    status, _ = http("POST", f"http://127.0.0.1:8000/api/workspaces/{first['id']}/questions/{question_id}/answer",
                     ANSWER)
    assert status == 200
    expect(completed_notices(ui)).to_have_count(2, timeout=60_000)

    assert api("DELETE", f"/workspaces/{first['id']}")[0] == 204
    assert api("GET", f"/workspaces/{second['id']}")[1]["status"] == "READY"
    assert http("GET", f"http://127.0.0.1:{second['preview_port']}/")[0] == 200


def test_scenario_f_cancel_running_and_pending_question(ui):
    ui_create_workspace(ui)
    textarea = ui.get_by_placeholder("Send a message…")

    send_prompt(ui, "slow run")
    expect(badge(ui)).to_have_text("RUNNING", timeout=30_000)
    ui.get_by_role("button", name="Stop").click()
    expect(badge(ui)).to_have_text("READY", timeout=30_000)
    expect(textarea).to_be_enabled()
    textarea.fill("hello again")
    expect(ui.get_by_role("button", name="Send")).to_be_enabled()
    ui.get_by_role("button", name="Send").click()
    expect(ui.get_by_text("Test agent: no script for this prompt.", exact=True)).to_have_count(1, timeout=30_000)

    send_prompt(ui, "wait for me")
    expect(badge(ui)).to_have_text("WAITING_FOR_USER", timeout=30_000)
    ui.get_by_role("button", name="Stop").click()
    expect(ui.get_by_text("Cancelled", exact=True)).to_be_visible(timeout=30_000)
    expect(badge(ui)).to_have_text("READY", timeout=30_000)
    send_prompt(ui, "hello once more")
    expect(ui.get_by_text("Test agent: no script for this prompt.", exact=True)).to_have_count(2, timeout=30_000)


def test_reload_during_run_restores_workspace_and_chat(ui):
    workspace_id = ui_create_workspace(ui)
    send_prompt(ui, "slow reload")
    expect(ui.get_by_text("working 2", exact=True)).to_be_visible(timeout=30_000)
    ui.reload()
    expect(workspace_button(ui)).to_contain_text(workspace_id)
    expect(ui.get_by_text("working 3", exact=True)).to_be_visible(timeout=30_000)
    expect(ui.get_by_text("slow reload", exact=True)).to_have_count(1)
    texts = ui.get_by_text(re.compile(r"^working \d+$")).all_inner_texts()
    assert len(texts) >= 3 and len(texts) == len(set(texts)), texts
    ui.get_by_role("button", name="Stop").click()
    expect(badge(ui)).to_have_text("READY", timeout=30_000)


def test_workspace_limit(ui, console_errors):
    for _ in range(5):
        assert api("POST", "/workspaces")[0] == 202
    ui.reload()
    workspace_button(ui).click()
    ui.get_by_role("menuitem", name="New workspace").click()
    expect(ui.get_by_role("alert")).to_contain_text("Maximum number of workspaces reached (5)")
    # The browser logs the expected 409 as a console error; nothing else may be there.
    assert len(console_errors) == 1 and "409" in console_errors[0], console_errors
    console_errors.clear()


def test_no_orphans_after_destroying_everything(ui):
    workspace_id = ui_create_workspace(ui)
    assert managed_resources()["containers"]
    assert api("DELETE", f"/workspaces/{workspace_id}")[0] == 204
    wait_for(lambda: not any(managed_resources().values()), 60, "no managed resources")
