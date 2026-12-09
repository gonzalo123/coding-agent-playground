"""Environment configuration, read once by load_settings()."""

import os
from dataclasses import dataclass, field

# Must match compose.yaml and playground/gateway/default.conf.template.
PREVIEW_PORTS = (8101, 8102, 8103, 8104, 8105)

# The only manager variables that reach a sandbox (when defined and not empty).
CREDENTIAL_VARS = (
    "CLAUDE_CODE_USE_BEDROCK",
    "AWS_REGION",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_API_KEY",
)


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    sandbox_backend: str = "container"
    sandbox_image: str = "coding-agent-playground-sandbox:dev"
    preview_public_host: str = "localhost"
    playground_origin: str = "http://localhost:8080"  # only used by the gateway
    self_container: str = "playground-backend"
    gateway_container: str = "preview-gateway"
    startup_timeout_seconds: float = 180.0
    allowed_hosts: tuple[str, ...] = ("playground-backend", "localhost", "127.0.0.1")
    credentials: dict[str, str] = field(default_factory=dict, repr=False)


def load_settings(env: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ) if env is None else env
    backend = env.get("SANDBOX_BACKEND") or "container"
    if backend == "swarm":
        raise ConfigError("SANDBOX_BACKEND=swarm is not implemented yet (see the swarm spec)")
    if backend != "container":
        raise ConfigError(f"SANDBOX_BACKEND must be 'container' or 'swarm', got {backend!r}")
    try:
        timeout = float(env.get("STARTUP_TIMEOUT_SECONDS") or 180)
    except ValueError as e:
        raise ConfigError("STARTUP_TIMEOUT_SECONDS must be a number") from e
    defaults = Settings()
    return Settings(
        sandbox_backend=backend,
        sandbox_image=env.get("SANDBOX_IMAGE") or defaults.sandbox_image,
        preview_public_host=env.get("PREVIEW_PUBLIC_HOST") or defaults.preview_public_host,
        playground_origin=env.get("PLAYGROUND_ORIGIN") or defaults.playground_origin,
        self_container=env.get("SELF_CONTAINER") or defaults.self_container,
        gateway_container=env.get("GATEWAY_CONTAINER") or defaults.gateway_container,
        startup_timeout_seconds=timeout,
        allowed_hosts=tuple(h.strip() for h in (env.get("ALLOWED_HOSTS") or "").split(",")
                            if h.strip()) or defaults.allowed_hosts,
        credentials={k: env[k] for k in CREDENTIAL_VARS if env.get(k)},
    )
