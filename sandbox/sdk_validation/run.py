"""Terminal validation of the Claude Agent SDK mechanisms the PoC depends on.

Scenarios: multiturn, grilling, cancel-running, cancel-question, timeout.
Provider comes from the environment (Bedrock variables or ANTHROPIC_API_KEY).
This is a validation script, not a library: spec 03 reimplements what it needs.
"""

import argparse
import asyncio
import itertools
import tempfile
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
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
    ToolUseBlock,
)

SCENARIOS = ["multiturn", "grilling", "cancel-running", "cancel-question", "timeout"]
TOOLS = ["Read", "Glob", "Grep", "AskUserQuestion"]
READ_ONLY_TOOLS = {"Read", "Glob", "Grep"}
OTHER_PREFIX = "other:"

# question_id -> Future resolved with {question text: answer}
pending: dict[str, asyncio.Future] = {}
_ids = itertools.count(1)
# Pluggable source of answers (terminal by default; scenarios replace it).
AnswerSource = Callable[[list[dict[str, Any]]], Awaitable[dict[str, str | list[str]]]]
workdir: Path = Path(".")


def build_options(cwd: Path, can_use_tool=None, max_turns: int = 12) -> ClaudeAgentOptions:
    """All SDK configuration in one place."""
    return ClaudeAgentOptions(
        # `tools` restricts which tools exist; `allowed_tools` would only auto-approve.
        tools=list(TOOLS),
        allowed_tools=[],  # empty: nothing is pre-approved, so can_use_tool decides
        disallowed_tools=["Bash", "Write", "Edit", "WebFetch", "WebSearch"],
        permission_mode="default",
        can_use_tool=can_use_tool,
        cwd=cwd,
        max_turns=max_turns,
        setting_sources=[],  # no user/project/local settings, hooks or skills
        mcp_servers={},
        strict_mcp_config=True,  # ignore user/project/plugin/claude.ai MCP servers
        plugins=[],
    )


def normalize_answer(question: dict[str, Any], raw: str) -> str | list[str]:
    """Turn raw terminal input into a valid answer or raise ValueError."""
    raw = raw.strip()
    labels = [o["label"] for o in question["options"]]
    if raw.lower().startswith(OTHER_PREFIX):
        text = raw[len(OTHER_PREFIX):].strip()
        if not text:
            raise ValueError("empty free text")
        return text
    chosen = []
    for part in (p.strip() for p in raw.split(",") if p.strip()):
        if part.isdigit() and 1 <= int(part) <= len(labels):
            part = labels[int(part) - 1]
        if part not in labels:
            raise ValueError(f"unknown option: {part!r}")
        if part not in chosen:
            chosen.append(part)
    if not chosen:
        raise ValueError("no option chosen")
    if question.get("multiSelect"):
        return chosen
    if len(chosen) > 1:
        raise ValueError("single-select question accepts one option")
    return chosen[0]


def resolve_pending(question_id: str, answers: dict[str, Any]) -> bool:
    """Deliver answers once; later answers for the same id are rejected."""
    fut = pending.get(question_id)
    if fut is None or fut.done():
        return False
    fut.set_result(answers)
    return True


def cancel_pending() -> None:
    for fut in pending.values():
        fut.cancel()
    pending.clear()


async def terminal_answers(questions: list[dict[str, Any]]) -> dict[str, str | list[str]]:
    answers: dict[str, str | list[str]] = {}
    for q in questions:
        print(f"\n[{q.get('header', '')}] {q['question']}"
              f"  ({'multi' if q.get('multiSelect') else 'single'} select)")
        for i, o in enumerate(q["options"], 1):
            print(f"  {i}. {o['label']} - {o.get('description', '')}")
        while True:
            raw = await asyncio.to_thread(
                input, f"answer (number/label{', comma-separated' if q.get('multiSelect') else ''}, "
                       f"or '{OTHER_PREFIX} text'): ")
            try:
                answers[q["question"]] = normalize_answer(q, raw)
                break
            except ValueError as e:
                print(f"invalid answer, try again: {e}")
    return answers


answer_source: AnswerSource = terminal_answers


async def can_use_tool(tool_name: str, input_data: dict[str, Any],
                       context: ToolPermissionContext):
    if tool_name == "AskUserQuestion":
        question_id = f"q{next(_ids)}"
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        pending[question_id] = fut
        questions = input_data.get("questions", [])
        print(f"\n[can_use_tool] AskUserQuestion {question_id} tool_use_id={context.tool_use_id}")

        async def collect() -> None:
            resolve_pending(question_id, await answer_source(questions))

        task = asyncio.create_task(collect())
        try:
            answers = await fut
        except asyncio.CancelledError:
            return PermissionResultDeny(message="question cancelled", interrupt=True)
        finally:
            task.cancel()
            pending.pop(question_id, None)
        return PermissionResultAllow(
            updated_input={"questions": questions, "answers": answers})
    if tool_name in READ_ONLY_TOOLS:
        target = input_data.get("file_path") or input_data.get("path")
        if target and not (workdir / target).resolve().is_relative_to(workdir.resolve()):
            print(f"[can_use_tool] DENY {tool_name} {target}")
            return PermissionResultDeny(message="path outside working directory")
        print(f"[can_use_tool] allow {tool_name}")
        return PermissionResultAllow()
    print(f"[can_use_tool] DENY {tool_name}")
    return PermissionResultDeny(message=f"{tool_name} is not allowed in this test")


def show(message: Any) -> ResultMessage | None:
    if isinstance(message, AssistantMessage):
        for block in message.content:
            if isinstance(block, TextBlock):
                print(f"[assistant] {block.text}")
            elif isinstance(block, ToolUseBlock):
                print(f"[tool_use] {block.name} {block.input}")
    elif isinstance(message, ResultMessage):
        print(f"[result] subtype={message.subtype} is_error={message.is_error} "
              f"turns={message.num_turns} text={message.result!r}")
        return message
    return None


async def run_turn(client: ClaudeSDKClient, prompt: str) -> ResultMessage | None:
    print(f"\n>>> {prompt}")
    await client.query(prompt)
    result = None
    async for message in client.receive_response():
        result = show(message) or result
    return result


GRILLING_PROMPT = (
    "Use the AskUserQuestion tool exactly once with two questions: one single-select "
    "(favourite colour: red/green/blue) and one multi-select (which of these files "
    "to read: a.txt, b.txt). Then read the chosen files and tell me what they say.")


async def multiturn(client: ClaudeSDKClient) -> None:
    await run_turn(client, "Read a.txt and tell me what it contains.")
    await run_turn(client, "Which file did you read in the previous turn? Answer with the name only.")


async def grilling(client: ClaudeSDKClient) -> None:
    result = await run_turn(client, GRILLING_PROMPT)
    print(f"turn finished without a new query() for the answer: {result is not None}")


async def drain(client: ClaudeSDKClient, results: list) -> None:
    async for message in client.receive_response():
        results.append(show(message))


async def cancel_running(client: ClaudeSDKClient) -> None:
    await client.query("Read every file here one by one and write a very long summary of each.")
    results: list = []
    task = asyncio.create_task(drain(client, results))
    await asyncio.sleep(3)
    print(f"turn still running after 3s (task done={task.done()})")
    t0 = time.monotonic()
    await client.interrupt()
    await asyncio.wait_for(task, 60)
    print(f"interrupt() ended the turn after {time.monotonic() - t0:.1f}s")
    await run_turn(client, "Reply with the single word: ready")


async def cancel_question(client: ClaudeSDKClient) -> None:
    global answer_source

    async def never(_questions):
        await asyncio.Event().wait()

    answer_source = never
    await client.query(GRILLING_PROMPT)
    results: list = []
    task = asyncio.create_task(drain(client, results))
    while not pending:
        await asyncio.sleep(0.2)
    futures = list(pending.values())
    await client.interrupt()
    try:
        await asyncio.wait_for(asyncio.shield(task), 10)
        print("turn ended after interrupt() alone; callback released by the SDK: "
              f"futures cancelled={[f.cancelled() for f in futures]}")
    except TimeoutError:
        print("turn still open 10s after interrupt(); cancelling pending futures myself")
        cancel_pending()
        await asyncio.wait_for(task, 60)
    print(f"pending empty={not pending} futures cancelled={[f.cancelled() for f in futures]}")
    await run_turn(client, "Reply with the single word: ready")


async def timeout(client: ClaudeSDKClient, delay: float) -> None:
    global answer_source

    async def slow_first_option(questions):
        await asyncio.sleep(delay)
        return {q["question"]: q["options"][0]["label"] for q in questions
                if not q.get("multiSelect")} | {q["question"]: [q["options"][0]["label"]]
                                                 for q in questions if q.get("multiSelect")}

    answer_source = slow_first_option
    t0 = time.monotonic()
    try:
        result = await run_turn(client, GRILLING_PROMPT)
        print(f"delay={delay}s: finished after {time.monotonic() - t0:.1f}s, "
              f"is_error={result.is_error if result else None}")
    except Exception as e:  # noqa: BLE001 - the scenario exists to record any error
        print(f"delay={delay}s: FAILED after {time.monotonic() - t0:.1f}s: {type(e).__name__}: {e}")


async def main(args: argparse.Namespace) -> None:
    global workdir
    with tempfile.TemporaryDirectory(prefix="sdk_validation_") as tmp:
        workdir = Path(tmp)
        (workdir / "a.txt").write_text("Alpha file: the secret word is 'pineapple'.\n")
        (workdir / "b.txt").write_text("Beta file: the secret number is 42.\n")
        options = build_options(workdir, can_use_tool)
        async with ClaudeSDKClient(options=options) as client:
            async with asyncio.timeout(args.time_limit):
                if args.scenario == "timeout":
                    await timeout(client, args.delay)
                else:
                    await {"multiturn": multiturn, "grilling": grilling,
                           "cancel-running": cancel_running,
                           "cancel-question": cancel_question}[args.scenario](client)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scenario", choices=SCENARIOS, required=True)
    p.add_argument("--delay", type=float, default=30,
                   help="timeout scenario: seconds the answer is artificially delayed")
    p.add_argument("--time-limit", type=float, default=900,
                   help="overall wall-clock limit in seconds")
    return p.parse_args(argv)


if __name__ == "__main__":
    asyncio.run(main(parse_args()))
