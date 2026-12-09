"""Fake SDK client for tests only. Behaviour is selected by a keyword in the prompt."""

import asyncio

from claude_agent_sdk import (
    AssistantMessage,
    PermissionResultAllow,
    ResultMessage,
    TextBlock,
    ThinkingBlock,
    ToolPermissionContext,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

QUESTIONS = {"questions": [
    {"question": "Colour?", "header": "Colour", "multiSelect": False,
     "options": [{"label": "Red", "description": "r"}, {"label": "Blue", "description": "b"}]},
    {"question": "Files?", "header": "Files", "multiSelect": True,
     "options": [{"label": "a", "description": ""}, {"label": "b", "description": ""}]},
]}


def result(subtype="success", is_error=False, turns=1):
    return ResultMessage(subtype=subtype, duration_ms=5, duration_api_ms=4, is_error=is_error,
                         num_turns=turns, session_id="s")


def text(msg):
    return AssistantMessage(content=[TextBlock(msg)], model="fake")


class FakeClient:
    def __init__(self, options):
        self.options = options
        self.prompts: list[str] = []
        self.interrupted = asyncio.Event()
        self.connected = self.closed = False
        self.ask_result = None

    async def connect(self):
        self.connected = True

    async def disconnect(self):
        self.closed = True

    async def query(self, prompt):
        self.prompts.append(prompt)
        self.interrupted.clear()

    async def interrupt(self):
        self.interrupted.set()

    async def receive_response(self):
        prompt = self.prompts[-1]
        if "boom" in prompt:
            raise RuntimeError("sdk exploded")
        if "tools" in prompt:
            yield AssistantMessage(content=[
                ThinkingBlock("secret reasoning", "sig"), TextBlock("key is sk-live-secret-12345"),
                ToolUseBlock("t1", "Bash", {"command": "x" * 900})], model="fake")
            yield UserMessage(content=[ToolResultBlock("t1", "y" * 3000, False)])
            yield result()
        elif "turns" in prompt:
            yield text("working")
            yield result("error_max_turns", True, 40)
        elif "slow" in prompt:
            yield text("working")
            await self.interrupted.wait()
            yield result("error_during_execution", True)
        elif "ask" in prompt:
            yield text("let me ask")
            self.ask_result = await self.options.can_use_tool(
                "AskUserQuestion", QUESTIONS, ToolPermissionContext(tool_use_id="q1"))
            if isinstance(self.ask_result, PermissionResultAllow):
                yield text(f"answers: {self.ask_result.updated_input['answers']}")
                yield result()
            else:
                await self.interrupted.wait() if self.ask_result.interrupt else None
                yield result("error_during_execution", True)
        else:
            yield text("hello from fake")
            yield result()
