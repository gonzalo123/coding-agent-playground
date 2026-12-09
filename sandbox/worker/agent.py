"""SDK session, permission policy, run lifecycle and message-to-event mapping."""

import asyncio
import contextlib
import json
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    ResultMessage,
    TextBlock,
    ToolPermissionContext,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from worker.config import CREDENTIAL_VARS, Config
from worker.events import EventBuffer
from worker.prompts import SYSTEM_PROMPT
from worker.questions import QuestionCancelled, QuestionRegistry, normalize_questions

TOOLS = ["Read", "Glob", "Grep", "Edit", "Write", "Bash", "AskUserQuestion"]
ALLOWED = {"Read", "Glob", "Grep", "Edit", "Write", "Bash"}
INTERRUPT_GRACE_SECONDS = 10

STARTING, READY, RUNNING, WAITING_FOR_USER, FAILED, STOPPED = (
    "STARTING", "READY", "RUNNING", "WAITING_FOR_USER", "FAILED", "STOPPED")


class NotReady(Exception):
    pass


class NoActiveRun(Exception):
    pass


@dataclass
class WorkerState:
    workspace_id: str
    state: str = STARTING
    run_id: str | None = None
    base_commit: str | None = None
    preview_ready: bool = False


CLI_ENV_KEYS = (
    *CREDENTIAL_VARS,
    "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL", "PATH", "HOME", "LANG",
)


def build_options(cfg: Config, can_use_tool: Callable) -> ClaudeAgentOptions:
    # Explicit minimal env for the CLI. Note: the SDK merges options.env over os.environ
    # (subprocess_cli.py), so this guarantees what the CLI needs but does not remove
    # variables already present in the worker process.
    env = {k: os.environ[k] for k in CLI_ENV_KEYS if k in os.environ}
    return ClaudeAgentOptions(
        env=env,
        tools=list(TOOLS),  # restricts which tools exist; allowed_tools would only auto-approve
        allowed_tools=[],  # nothing pre-approved: can_use_tool decides every call
        permission_mode="default",
        can_use_tool=can_use_tool,
        cwd=cfg.app_dir,
        max_turns=cfg.agent_max_turns,
        setting_sources=[],  # no user/project/local settings, hooks or skills
        mcp_servers={},
        strict_mcp_config=True,
        plugins=[],
        system_prompt={"type": "preset", "preset": "claude_code", "append": SYSTEM_PROMPT},
    )


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit]


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(c.get("text", "") if isinstance(c, dict) else str(c) for c in content)
    return "" if content is None else str(content)


class AgentSession:
    def __init__(self, cfg: Config, state: WorkerState, events: EventBuffer,
                 client_factory: Callable[[ClaudeAgentOptions], Any] | None = None):
        self.cfg = cfg
        self.state = state
        self.events = events
        self.questions = QuestionRegistry()
        self._factory = client_factory or ClaudeSDKClient
        self._client: Any = None
        self._task: asyncio.Task | None = None
        self._watchdog: asyncio.Task | None = None
        self._cancelled = False
        self._timed_out = False

    async def connect(self) -> None:
        self._client = self._factory(build_options(self.cfg, self.can_use_tool))
        await self._client.connect()

    async def close(self) -> None:
        for t in (self._watchdog, self._task):
            if t and not t.done():
                t.cancel()
        self.questions.cancel_all()
        if self._client is not None:
            with contextlib.suppress(Exception):  # shutting down, nothing left to recover
                await self._client.disconnect()

    # -- permission policy -------------------------------------------------

    async def can_use_tool(self, tool_name: str, input_data: dict[str, Any],
                           context: ToolPermissionContext):
        if tool_name == "AskUserQuestion":
            return await self._ask_user(input_data)
        if tool_name in ALLOWED:
            return PermissionResultAllow()
        return PermissionResultDeny(message=f"Tool {tool_name} is not available in this sandbox")

    async def _ask_user(self, input_data: dict[str, Any]):
        questions = normalize_questions(input_data.get("questions", []))
        item = self.questions.create(questions)
        run_id = self.state.run_id
        await self.events.publish(
            "question_required", {"question_id": item.id, "questions": questions}, run_id)
        self.state.state = WAITING_FOR_USER
        try:
            answers = await self.questions.ask(item, self.cfg.question_timeout_seconds)
        except TimeoutError:
            await self.events.publish(
                "question_answered", {"question_id": item.id, "status": "timeout"}, run_id)
            return PermissionResultDeny(message="The user did not answer in time")
        except QuestionCancelled:
            # The cancel flow publishes the "cancelled" event.
            return PermissionResultDeny(message="The question was cancelled", interrupt=True)
        finally:
            if self.questions.pending_count == 0 and self.state.state == WAITING_FOR_USER:
                self.state.state = RUNNING
        await self.events.publish(
            "question_answered", {"question_id": item.id, "status": "answered"}, run_id)
        # Format verified in sandbox/sdk_validation/FINDINGS.md.
        return PermissionResultAllow(
            updated_input={"questions": input_data.get("questions", []), "answers": answers})

    # -- run lifecycle -----------------------------------------------------

    async def start_run(self, prompt: str) -> str:
        if self.state.state != READY:
            raise NotReady(self.state.state)
        run_id = uuid.uuid4().hex
        self.state.state = RUNNING
        self.state.run_id = run_id
        self._cancelled = self._timed_out = False
        await self.events.publish("agent_started", {"prompt": prompt}, run_id)
        self._task = asyncio.create_task(self._run(run_id, prompt))
        self._watchdog = asyncio.create_task(self._watch(self._task))
        return run_id

    async def _run(self, run_id: str, prompt: str) -> None:
        try:
            await self._client.query(prompt)
            async for message in self._client.receive_response():
                await self._handle(message, run_id)
        except asyncio.CancelledError:
            if self.state.state != STOPPED and not self._cancelled:
                await self._fail(run_id, "run task cancelled")
            raise
        except Exception as e:  # noqa: BLE001 - any SDK failure is unrecoverable here
            await self._fail(run_id, f"{type(e).__name__}: {e}")
        else:
            if self._timed_out:
                await self.events.publish(
                    "agent_error", {"reason": "timeout", "message": "Run time limit reached"}, run_id)
                self._finish_run()
        finally:
            if self._watchdog and self._watchdog is not asyncio.current_task():
                self._watchdog.cancel()

    def _finish_run(self) -> None:
        if self.state.state != FAILED:
            self.state.state = READY
            self.state.run_id = None

    async def _fail(self, run_id: str, message: str) -> None:
        self.state.state = FAILED
        await self.events.publish("agent_error", {"reason": "sdk_error", "message": message}, run_id)

    async def _watch(self, task: asyncio.Task) -> None:
        await asyncio.sleep(self.cfg.run_timeout_seconds)
        self._timed_out = True
        await self._cancel_questions()
        await self._client.interrupt()
        await asyncio.sleep(INTERRUPT_GRACE_SECONDS)
        if not task.done():
            task.cancel()

    async def _cancel_questions(self) -> None:
        for question_id in self.questions.cancel_all():
            await self.events.publish(
                "question_answered", {"question_id": question_id, "status": "cancelled"},
                self.state.run_id)

    def request_cancel(self) -> None:
        if self.state.state not in (RUNNING, WAITING_FOR_USER) or self._cancelled:
            raise NoActiveRun()
        self._cancelled = True
        self._cancel_task = asyncio.create_task(self._cancel())

    async def _cancel(self) -> None:
        run_id = self.state.run_id
        task = self._task
        await self._cancel_questions()
        await self._client.interrupt()
        done, _ = await asyncio.wait({task}, timeout=INTERRUPT_GRACE_SECONDS)
        if not done:
            task.cancel()
            await self._fail(run_id, "run did not stop after interrupt")
            return
        if self.state.state == FAILED:
            return
        await self.events.publish("agent_cancelled", {}, run_id)
        self._finish_run()

    # -- SDK message mapping -----------------------------------------------

    async def _handle(self, message: Any, run_id: str) -> None:
        publish = self.events.publish
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    await publish("assistant_text", {"text": block.text}, run_id)
                elif isinstance(block, ToolUseBlock):
                    await publish("tool_started", {
                        "tool_use_id": block.id, "name": block.name,
                        "input": _truncate(json.dumps(block.input), 500)}, run_id)
                # ThinkingBlock and anything else is intentionally not emitted.
        elif isinstance(message, UserMessage) and isinstance(message.content, list):
            for block in message.content:
                if isinstance(block, ToolResultBlock):
                    await publish("tool_completed", {
                        "tool_use_id": block.tool_use_id, "is_error": bool(block.is_error),
                        "output": _truncate(_result_text(block.content), 2000)}, run_id)
        elif isinstance(message, ResultMessage):
            if self._cancelled or self._timed_out:
                return  # reported by the cancel / timeout flow
            if message.subtype == "error_max_turns":
                await publish("agent_error", {
                    "reason": "max_turns", "message": "Turn limit reached"}, run_id)
            else:
                await publish("agent_completed", {
                    "num_turns": message.num_turns, "duration_ms": message.duration_ms,
                    "is_error": message.is_error}, run_id)
            self._finish_run()
