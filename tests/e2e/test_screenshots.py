"""Real Playwright screenshots for the README (scripted test agent, not Claude)."""

import re
from pathlib import Path

import pytest
from helpers import (
    PROMPT_B,
    REPO,
    answer_priority_form,
    badge,
    completed_notices,
    open_tab,
    preview,
    send_prompt,
    ui_create_workspace,
)
from playwright.sync_api import expect

pytestmark = pytest.mark.screenshots

IMAGES = REPO / "docs" / "images"


def test_screenshots(ui):
    IMAGES.mkdir(parents=True, exist_ok=True)

    def shot(name):
        ui.screenshot(path=str(Path(IMAGES / name)))

    expect(ui.get_by_text("No workspace selected").first).to_be_visible()
    shot("01-initial.png")

    ui_create_workspace(ui)
    expect(preview(ui).get_by_role("heading", name="Task Tracker")).to_be_visible(timeout=60_000)
    shot("02-preview.png")

    send_prompt(ui, PROMPT_B)
    expect(badge(ui)).to_have_text("WAITING_FOR_USER", timeout=60_000)
    expect(ui.get_by_text("How many priority levels?")).to_be_visible()
    shot("03-grilling-form.png")

    answer_priority_form(ui)
    expect(completed_notices(ui)).to_have_count(1, timeout=60_000)
    expect(badge(ui)).to_have_text("READY", timeout=30_000)
    expect(preview(ui).get_by_role("heading", name=re.compile(r"priority: Three levels"))).to_be_visible(
        timeout=60_000)
    open_tab(ui, "Git Diff")
    expect(ui.get_by_role("listitem").filter(has_text="App.tsx")).to_be_visible()
    shot("04-git-diff.png")

    open_tab(ui, "Logs")
    expect(ui.get_by_text(re.compile("agent_completed"))).to_be_visible()
    expect(ui.locator("section").filter(has_text="Application logs").locator("pre")).not_to_have_text(
        "", timeout=15_000)  # application logs loaded
    shot("05-logs.png")
