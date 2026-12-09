"""Scripted stand-in for ClaudeSDKClient, selected by substrings of the prompt.

It exercises the same worker paths as the real SDK: it emits SDK messages, calls the
`can_use_tool` callback with the real AskUserQuestion input format (sandbox/sdk_validation/FINDINGS.md)
and returns control when `interrupt()` is called.
"""

import asyncio
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    PermissionResultAllow,
    ResultMessage,
    TextBlock,
    ToolPermissionContext,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

TITLE = "Task Tracker"
APP_FILE = "frontend/src/App.tsx"

PRIORITY_QUESTIONS = {"questions": [
    {"question": "How many priority levels?", "header": "Levels", "multiSelect": False,
     "options": [{"label": "Three levels", "description": "High, medium, low"},
                 {"label": "Two levels", "description": "High, low"}]},
    {"question": "How should priority be shown?", "header": "Display", "multiSelect": True,
     "options": [{"label": "List", "description": "Sorted list"},
                 {"label": "Badge", "description": "Small badge"},
                 {"label": "Color", "description": "Row colour"}]},
]}

WAIT_QUESTIONS = {"questions": [
    {"question": "Anything else?", "header": "Extra", "multiSelect": False,
     "options": [{"label": "Yes", "description": "y"}, {"label": "No", "description": "n"}]},
]}


def _result(is_error=False):
    return ResultMessage(subtype="error_during_execution" if is_error else "success",
                         duration_ms=5, duration_api_ms=4, is_error=is_error, num_turns=1,
                         session_id="e2e")


def _text(message):
    return AssistantMessage(content=[TextBlock(message)], model="e2e-fake")


def _tool(tool_id, name, tool_input, output):
    yield AssistantMessage(content=[ToolUseBlock(tool_id, name, tool_input)], model="e2e-fake")
    yield UserMessage(content=[ToolResultBlock(tool_id, output, False)])


class FakeAgentClient:
    def __init__(self, options):
        self.options = options
        self.prompts: list[str] = []
        self.interrupted = asyncio.Event()

    async def connect(self):
        pass

    async def disconnect(self):
        pass

    async def query(self, prompt):
        self.prompts.append(prompt)
        self.interrupted.clear()

    async def interrupt(self):
        self.interrupted.set()

    def _replace_title(self, new_title: str) -> str:
        path = Path(self.options.cwd) / APP_FILE
        source = path.read_text()
        if source.count(TITLE) != 1:
            raise RuntimeError(f"expected exactly one {TITLE!r} in {APP_FILE}, found {source.count(TITLE)}")
        path.write_text(source.replace(TITLE, new_title))
        return source

    async def _ask(self, tool_use_id: str, questions: dict):
        return await self.options.can_use_tool(
            "AskUserQuestion", questions, ToolPermissionContext(tool_use_id=tool_use_id))

    async def receive_response(self):
        prompt = self.prompts[-1]
        if "My Task Manager" in prompt:
            for message in _tool("r1", "Read", {"file_path": APP_FILE}, "(file contents)"):
                yield message
            self._replace_title("My Task Manager")
            for message in _tool("e1", "Edit", {"file_path": APP_FILE}, "File edited"):
                yield message
            yield _text("Done: the title is now My Task Manager.")
            yield _result()
        elif "priority" in prompt:
            yield _text("Before implementing, I have two questions.")
            result = await self._ask("q1", PRIORITY_QUESTIONS)
            if not isinstance(result, PermissionResultAllow):
                await self.interrupted.wait()
                yield _result(is_error=True)
                return
            level = result.updated_input["answers"]["How many priority levels?"]
            self._replace_title(f"{TITLE} (priority: {level})")
            for message in _tool("e1", "Edit", {"file_path": APP_FILE}, "File edited"):
                yield message
            yield _text(f"Done: implemented {level}.")
            yield _result()
        elif "wait" in prompt:
            yield _text("I need an answer first.")
            result = await self._ask("q1", WAIT_QUESTIONS)
            if isinstance(result, PermissionResultAllow):
                yield _text("Thanks.")
                yield _result()
            else:
                await self.interrupted.wait()
                yield _result(is_error=True)
        elif "slow" in prompt:
            n = 0
            while not self.interrupted.is_set():
                n += 1
                yield _text(f"working {n}")
                try:
                    await asyncio.wait_for(self.interrupted.wait(), 1)
                except TimeoutError:
                    pass
            yield _result(is_error=True)
        elif "remember" in prompt:
            earlier = self.prompts[:-1]
            yield _text("\n".join(f"{i}. {p}" for i, p in enumerate(earlier, 1)) or "No earlier prompts.")
            yield _result()
        else:
            yield _text("Test agent: no script for this prompt.")
            yield _result()
