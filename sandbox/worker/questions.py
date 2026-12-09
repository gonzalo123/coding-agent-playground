"""Pending AskUserQuestion registry: one asyncio.Future per question."""

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Any

# FINDINGS.md: free text ("other") was implemented but not exercised against the
# provider, so it is rejected until verified.
FREE_TEXT_SUPPORTED = False


class UnknownQuestion(Exception):
    pass


class QuestionClosed(Exception):
    """Already answered, expired or cancelled."""


class InvalidAnswer(Exception):
    pass


class QuestionCancelled(Exception):
    pass


@dataclass
class Pending:
    id: str
    questions: list[dict[str, Any]]
    future: asyncio.Future
    status: str = "pending"  # pending | answered | expired | cancelled
    answers: dict[str, Any] = field(default_factory=dict)


def normalize_questions(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "question": q.get("question", ""),
            "header": q.get("header", ""),
            "multiSelect": bool(q.get("multiSelect", False)),
            "options": [
                {"label": o.get("label", ""), "description": o.get("description", "")}
                for o in q.get("options", [])
            ],
        }
        for q in raw
    ]


class QuestionRegistry:
    def __init__(self) -> None:
        self._items: dict[str, Pending] = {}

    def create(self, questions: list[dict[str, Any]]) -> Pending:
        item = Pending(uuid.uuid4().hex, questions, asyncio.get_running_loop().create_future())
        self._items[item.id] = item
        return item

    @property
    def pending_count(self) -> int:
        return sum(1 for i in self._items.values() if i.status == "pending")

    async def ask(self, item: Pending, timeout: float) -> dict[str, Any]:
        """Wait for the answer. Raises TimeoutError or QuestionCancelled."""
        try:
            return await asyncio.wait_for(asyncio.shield(item.future), timeout)
        except TimeoutError:
            if item.status == "pending":
                item.status = "expired"
                item.future.cancel()
            raise

    def answer(self, question_id: str, answers: list[dict[str, Any]]) -> None:
        item = self._items.get(question_id)
        if item is None:
            raise UnknownQuestion(question_id)
        if item.status != "pending":
            raise QuestionClosed(f"question is {item.status}")
        result = self._validate(item.questions, answers)
        item.status = "answered"
        item.answers = result
        item.future.set_result(result)

    def cancel_all(self) -> list[str]:
        cancelled = []
        for item in self._items.values():
            if item.status == "pending":
                item.status = "cancelled"
                item.future.set_exception(QuestionCancelled())
                item.future.exception()  # mark retrieved if nobody is awaiting
                cancelled.append(item.id)
        return cancelled

    @staticmethod
    def _validate(questions: list[dict[str, Any]], answers: list[dict[str, Any]]) -> dict[str, Any]:
        if len(answers) != len(questions):
            raise InvalidAnswer("answers must have one item per question")
        result: dict[str, Any] = {}
        for q, a in zip(questions, answers, strict=True):
            selected = a.get("selected") or []
            text = (a.get("text") or "").strip()
            labels = {o["label"] for o in q["options"]}
            if text and not FREE_TEXT_SUPPORTED:
                raise InvalidAnswer("free text is not supported")
            if not selected and not text:
                raise InvalidAnswer("each answer needs a selection or text")
            if len(set(selected)) != len(selected):
                raise InvalidAnswer("repeated options")
            if any(s not in labels for s in selected):
                raise InvalidAnswer("unknown option")
            if not q["multiSelect"] and len(selected) > 1:
                raise InvalidAnswer("only one option allowed")
            # Format observed in FINDINGS.md: {question text: label | [labels]}.
            if text:
                result[q["question"]] = text
            else:
                result[q["question"]] = selected if q["multiSelect"] else selected[0]
        return result
