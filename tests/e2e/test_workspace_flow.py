"""Scenarios A and D plus the basic workspace/preview flow."""

import re

import pytest
from helpers import (
    IFRAME_SANDBOX,
    PREVIEW_IFRAME,
    PROMPT_A,
    api,
    completed_notices,
    open_tab,
    preview,
    send_prompt,
    ui_create_workspace,
    wait_hmr_connected,
)
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def run_scenario_a(page):
    """Prompt A; returns after the run completed with the title changed without a full reload."""
    expect(preview(page).get_by_role("heading", name="Task Tracker")).to_be_visible(timeout=60_000)
    wait_hmr_connected(page)
    page.locator(PREVIEW_IFRAME).element_handle().content_frame().evaluate("window.__marker = 1")
    send_prompt(page, PROMPT_A)
    expect(preview(page).get_by_role("heading", name="My Task Manager")).to_be_visible(timeout=60_000)
    expect(completed_notices(page)).to_have_count(1, timeout=60_000)
    assert page.locator(PREVIEW_IFRAME).element_handle().content_frame().evaluate("window.__marker") == 1


def test_load_and_preview(ui):
    expect(ui.get_by_role("heading", name="Coding Agent Playground")).to_be_visible()
    ui_create_workspace(ui)
    expect(preview(ui).get_by_role("heading", name="Task Tracker")).to_be_visible(timeout=60_000)
    expect(ui.locator(PREVIEW_IFRAME)).to_have_attribute("sandbox", IFRAME_SANDBOX)


def test_scenario_a_title_change_with_hmr_and_diff(ui):
    ui_create_workspace(ui)
    run_scenario_a(ui)
    open_tab(ui, "Git Diff")
    row = ui.get_by_role("listitem").filter(has_text="frontend/src/App.tsx")
    expect(row).to_have_text(re.compile(r"frontend/src/App\.tsx\s+modified\s+\+1\s+−1"))


def test_scenario_d_same_session_keeps_context_and_base_commit(ui):
    workspace_id = ui_create_workspace(ui)
    run_scenario_a(ui)
    base_commit = api("GET", f"/workspaces/{workspace_id}")[1]["base_commit"]
    send_prompt(ui, "remember")
    expect(completed_notices(ui)).to_have_count(2, timeout=60_000)
    expect(ui.get_by_text(re.compile(r"^1\. Change the application title to My Task Manager"))).to_be_visible()
    open_tab(ui, "Git Diff")
    expect(ui.get_by_role("listitem").filter(has_text="frontend/src/App.tsx")).to_have_text(
        re.compile(r"modified\s+\+1\s+−1"))
    assert api("GET", f"/workspaces/{workspace_id}")[1]["base_commit"] == base_commit
    assert api("GET", f"/workspaces/{workspace_id}/diff")[1]["base_commit"] == base_commit
