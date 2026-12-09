# SDK validation findings

Run date: 2026-12-09. Provider: Bedrock (`CLAUDE_CODE_USE_BEDROCK`, `AWS_PROFILE`, `AWS_REGION` and `ANTHROPIC_*` model variables from the shell; no model id in code). Credentials are not stored in the repo.

## Versions and runtime

- `claude-agent-sdk` 0.2.190 (pinned by root `uv.lock`; `pyproject.toml` leaves it unconstrained). Python 3.13.11. uv 0.9.29.
- Bundled Claude Code CLI: 2.1.337 (`claude_agent_sdk/_bundled/claude`, a native Mach-O arm64 binary in this install). No Node.js is needed for the bundled binary (docs: hosting page; verified here only that the binary ships inside the wheel). Pending to verify: the wheel picked on the Linux image of spec 03 also bundles the binary, and what the docs call "installs that need a separate native install".
- No extra dependencies beyond `claude-agent-sdk` and `pytest` (dev). `uv sync` also pulled the SDK's transitive deps (mcp, starlette, uvicorn, ...).
- Tests use the root `.venv` from `cd sandbox && uv run pytest` (verified).

## Public API as observed

- `can_use_tool(tool_name: str, input_data: dict, context: ToolPermissionContext)` returns `PermissionResultAllow(updated_input=..., updated_permissions=...)` or `PermissionResultDeny(message=..., interrupt=False)`. `context.tool_use_id` is populated.
- `ClaudeSDKClient` is an async context manager with `query()`, `receive_response()`, `interrupt()` (confirmed).
- Real `AskUserQuestion` input (observed):
  `{'questions': [{'question': 'What is your favourite colour?', 'header': 'Colour', 'multiSelect': False, 'options': [{'label': 'Red', 'description': 'The colour red'}, ...]}, {... 'multiSelect': True ...}]}`
- Accepted answer format (observed, Claude used the answers): `PermissionResultAllow(updated_input={"questions": <original questions>, "answers": {<question text>: <label>}})`; multi-select value is a list of labels. Claude continued the same turn and ended with a `ResultMessage` with no extra `query()`.

## Differences from the hypotheses in SPEC "Contexto"

- All hypotheses about signatures and formats held.
- A keep-alive `PreToolUse` hook was NOT needed with `ClaudeSDKClient`: `can_use_tool` worked without any hook (the docs' dummy hook appears in `query()` streaming examples).
- `Read`/`Glob`/`Grep` inside the cwd with `allowed_tools=[]` and `permission_mode="default"` did NOT reach `can_use_tool` (no callback line printed): the CLI auto-approves in-cwd reads. Only `AskUserQuestion` reached the callback in the runs. The path policy in the callback is therefore a second line of defence only.
- The SDK itself cancelled the pending callback after `interrupt()` (see cancellation).
- The control-request timeout in the SDK (60 s default, in `_internal`) applies to requests the SDK sends, not to the callback; no limit was hit up to 300 s.

## Options used (`build_options`)

`tools=["Read","Glob","Grep","AskUserQuestion"]` (restricts which tools exist; `allowed_tools` only auto-approves, so it is `[]`), `disallowed_tools=["Bash","Write","Edit","WebFetch","WebSearch"]`, `permission_mode="default"`, `can_use_tool`, `cwd=<temp dir>`, `max_turns=12`, `setting_sources=[]`, `mcp_servers={}`, `strict_mcp_config=True`, `plugins=[]`, no hooks. Plus an overall `asyncio.timeout` (`--time-limit`, default 900 s).

T4: with `allowed_tools=[]`, `AskUserQuestion` reaches `can_use_tool` (verified). Adding it to `allowed_tools` would skip the callback per the docs; not tested here (pendiente de verificar). `bypassPermissions` is not used.

Not verified: that user-level skills/hooks/MCP are really not loaded (no inspection of the init message was done); the settings above follow the docs.

## Scenario results (provider real, Bedrock, 2026-12-09)

Commands (from `sandbox/`): `uv run python -m sdk_validation.run --scenario <name>` (grilling with answers piped on stdin).

| Scenario | Result |
| --- | --- |
| multiturn | OK. Turn 2 ("which file did you read?") answered `a.txt`. |
| grilling | OK. Two questions in one call (single + multi select), invalid answer `purple` rejected and re-asked, `2` then `1,2` accepted. Turn ended with `ResultMessage` success, no new `query()`. Free text (`other: ...`) implemented but NOT exercised against the provider. A single-question call was not exercised either. |
| cancel-running | OK. `interrupt()` after 3 s: the turn ended at once (`ResultMessage` subtype `error_during_execution`, is_error True), and a following `query()` worked on the same client. |
| cancel-question | OK. `interrupt()` with a pending question: the turn ended by itself, the SDK cancelled the callback's future (`cancelled=True`), `pending` empty, next `query()` worked. The fallback `cancel_pending()` was not needed. |
| timeout | OK for `--delay 30, 60, 120, 300`: turn finished each time with success (36.7 s, 66.4 s, 126.7 s, 306.9 s total). No failure threshold found up to 300 s. Longer waits were not tested. |

## Consequences for spec 03

- Questions can wait at least 5 minutes with the SDK; no adaptation needed up to that bound. Provider-side limits beyond 300 s are unknown.
- On cancel, call `interrupt()`; also cancel/clear own futures defensively.
- Image needs no Node.js if the wheel bundles the CLI (confirm on the Linux base image).
