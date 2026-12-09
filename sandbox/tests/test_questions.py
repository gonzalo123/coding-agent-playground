import asyncio

import pytest
from worker import questions as qmod
from worker.questions import (
    InvalidAnswer,
    QuestionCancelled,
    QuestionClosed,
    QuestionRegistry,
    UnknownQuestion,
    normalize_questions,
)

RAW = [
    {"question": "Colour?", "header": "C", "multiSelect": False,
     "options": [{"label": "Red", "description": "r"}, {"label": "Blue"}]},
    {"question": "Files?", "header": "F", "multiSelect": True,
     "options": [{"label": "a"}, {"label": "b"}]},
]
GOOD = [{"selected": ["Red"], "text": None}, {"selected": ["a", "b"], "text": None}]


def make():
    reg = QuestionRegistry()
    return reg, reg.create(normalize_questions(RAW))


def test_normalize():
    qs = normalize_questions(RAW)
    assert qs[0]["options"][1] == {"label": "Blue", "description": ""}


async def test_valid_answer_resolves_future_once():
    reg, item = make()
    task = asyncio.create_task(reg.ask(item, 5))
    await asyncio.sleep(0)
    reg.answer(item.id, GOOD)
    assert await task == {"Colour?": "Red", "Files?": ["a", "b"]}
    with pytest.raises(QuestionClosed):
        reg.answer(item.id, GOOD)


async def test_unknown_id():
    reg, _ = make()
    with pytest.raises(UnknownQuestion):
        reg.answer("nope", GOOD)


@pytest.mark.parametrize("bad", [
    [{"selected": ["Purple"]}, {"selected": ["a"]}],
    [{"selected": ["Red", "Blue"]}, {"selected": ["a"]}],
    [{"selected": ["Red"]}],
    [{"selected": ["Red"]}, {"selected": ["a", "a"]}],
    [{"selected": []}, {"selected": ["a"]}],
    [{"selected": ["Red"], "text": "other"}, {"selected": ["a"]}],
])
async def test_invalid_answers(bad):
    reg, item = make()
    with pytest.raises(InvalidAnswer):
        reg.answer(item.id, bad)
    assert item.status == "pending"


async def test_text_accepted_when_supported(monkeypatch):
    monkeypatch.setattr(qmod, "FREE_TEXT_SUPPORTED", True)
    reg, item = make()
    reg.answer(item.id, [{"selected": [], "text": "green"}, {"selected": ["a"]}])
    assert item.answers["Colour?"] == "green"


async def test_timeout_expires():
    reg, item = make()
    with pytest.raises(TimeoutError):
        await reg.ask(item, 0.1)
    assert item.status == "expired"
    with pytest.raises(QuestionClosed):
        reg.answer(item.id, GOOD)


async def test_cancel_all():
    reg, item = make()
    other = reg.create(normalize_questions(RAW))
    task = asyncio.create_task(reg.ask(item, 5))
    await asyncio.sleep(0)
    assert sorted(reg.cancel_all()) == sorted([item.id, other.id])
    with pytest.raises(QuestionCancelled):
        await task
    assert reg.pending_count == 0
    with pytest.raises(QuestionClosed):
        reg.answer(item.id, GOOD)
