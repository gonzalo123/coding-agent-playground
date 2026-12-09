import asyncio

import pytest
from sdk_validation import run

SINGLE = {"question": "Colour?", "options": [{"label": "red"}, {"label": "green"}],
          "multiSelect": False}
MULTI = {**SINGLE, "multiSelect": True}


def test_build_options_is_restricted(tmp_path):
    o = run.build_options(tmp_path)
    assert o.permission_mode != "bypassPermissions"
    assert o.max_turns
    assert o.tools == ["Read", "Glob", "Grep", "AskUserQuestion"]
    assert o.allowed_tools == []
    assert o.setting_sources == [] and o.strict_mcp_config


def test_valid_option_by_label_and_number():
    assert run.normalize_answer(SINGLE, "red") == "red"
    assert run.normalize_answer(SINGLE, "2") == "green"


def test_unknown_option_rejected():
    with pytest.raises(ValueError):
        run.normalize_answer(SINGLE, "purple")


def test_single_select_rejects_two():
    with pytest.raises(ValueError):
        run.normalize_answer(SINGLE, "red,green")


def test_multi_select_accepts_several():
    assert run.normalize_answer(MULTI, "red, 2") == ["red", "green"]


def test_free_text():
    assert run.normalize_answer(SINGLE, "other: teal") == "teal"


def test_future_resolves_once():
    async def body():
        run.pending.clear()
        run.pending["q"] = asyncio.get_running_loop().create_future()
        assert run.resolve_pending("q", {"a": "red"})
        assert not run.resolve_pending("q", {"a": "green"})
        assert run.pending["q"].result() == {"a": "red"}
        run.pending.clear()

    asyncio.run(body())


def test_cancel_pending_clears():
    async def body():
        run.pending.clear()
        fut = asyncio.get_running_loop().create_future()
        run.pending["q"] = fut
        run.cancel_pending()
        assert fut.cancelled() and run.pending == {}

    asyncio.run(body())
