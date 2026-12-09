"""Scenario B: AskUserQuestion form, same run continues after the answer."""

import re

import pytest
from helpers import (
    PROMPT_B,
    answer_priority_form,
    api,
    badge,
    completed_notices,
    open_tab,
    preview,
    read_events,
    send_prompt,
    ui_create_workspace,
)
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_scenario_b_grilling_form(ui):
    workspace_id = ui_create_workspace(ui)
    send_prompt(ui, PROMPT_B)
    expect(badge(ui)).to_have_text("WAITING_FOR_USER", timeout=60_000)
    answer_priority_form(ui)
    expect(completed_notices(ui)).to_have_count(1, timeout=60_000)
    expect(badge(ui)).to_have_text("READY", timeout=30_000)

    events = read_events(workspace_id, lambda ev: any(e["type"] == "agent_completed" for e in ev))
    types = [e["type"] for e in events]
    assert types.count("agent_started") == 1
    run_ids = {e["run_id"] for e in events if e["type"] in
               ("agent_started", "question_required", "question_answered", "agent_completed")}
    assert len(run_ids) == 1 and None not in run_ids
    answered = next(e for e in events if e["type"] == "question_answered")
    assert answered["payload"]["status"] == "answered"
    assert types.index("question_required") < types.index("question_answered") < types.index("agent_completed")

    expect(preview(ui).get_by_role("heading", name=re.compile(r"Task Tracker \(priority: Three levels\)"))
           ).to_be_visible(timeout=60_000)
    open_tab(ui, "Git Diff")
    expect(ui.get_by_role("listitem").filter(has_text="frontend/src/App.tsx")).to_have_text(
        re.compile(r"modified"))
    assert [f["path"] for f in api("GET", f"/workspaces/{workspace_id}/diff")[1]["files"]] == [
        "frontend/src/App.tsx"]
