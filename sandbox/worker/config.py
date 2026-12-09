"""Environment configuration, read once by load_config()."""

import os
from dataclasses import dataclass
from pathlib import Path

# Provider credentials passed by the manager; redacted from events and logs.
CREDENTIAL_VARS = (
    "CLAUDE_CODE_USE_BEDROCK",
    "AWS_REGION",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_API_KEY",
    "WORKER_TOKEN",
)


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    workspace_id: str
    worker_port: int
    app_dir: Path
    base_commit_file: Path
    agent_max_turns: int
    run_timeout_seconds: float
    question_timeout_seconds: float
    event_buffer_size: int
    services_start_timeout_seconds: float
    preview_allowed_hosts: str
    preview_public_port: str
    secrets: tuple[str, ...]
    worker_token: str = ""


def load_config(env: dict[str, str] | None = None) -> Config:
    env = dict(os.environ) if env is None else env
    workspace_id = env.get("WORKSPACE_ID", "")
    if not workspace_id:
        raise ConfigError("WORKSPACE_ID is required")

    def num(name: str, default: float, kind=float):
        try:
            return kind(env.get(name, default))
        except ValueError as e:
            raise ConfigError(f"{name} must be a number") from e

    return Config(
        workspace_id=workspace_id,
        worker_port=num("WORKER_PORT", 9000, int),
        app_dir=Path(env.get("APP_DIR", "/workspace/app")),
        base_commit_file=Path(env.get("BASE_COMMIT_FILE", "/workspace/.base_commit")),
        agent_max_turns=num("AGENT_MAX_TURNS", 40, int),
        run_timeout_seconds=num("RUN_TIMEOUT_SECONDS", 900),
        question_timeout_seconds=num("QUESTION_TIMEOUT_SECONDS", 600),
        event_buffer_size=num("EVENT_BUFFER_SIZE", 2000, int),
        services_start_timeout_seconds=num("SERVICES_START_TIMEOUT_SECONDS", 120),
        preview_allowed_hosts=env.get("PREVIEW_ALLOWED_HOSTS", ""),
        preview_public_port=env.get("PREVIEW_PUBLIC_PORT", ""),
        secrets=tuple(v for k in CREDENTIAL_VARS if len(v := env.get(k, "")) >= 8),
        worker_token=env.get("WORKER_TOKEN", ""),
    )


def redact(text: str, secrets: tuple[str, ...]) -> str:
    for s in secrets:
        text = text.replace(s, "***")
    return text
