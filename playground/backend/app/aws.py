"""Resolves AWS_PROFILE to temporary credentials in the backend (the sandbox never sees the profile)."""

import asyncio
import logging

import botocore.session

log = logging.getLogger(__name__)

# `credential_process` / SSO helpers can hang; the workspace fails instead of waiting forever.
RESOLVE_TIMEOUT_SECONDS = 30.0


class AwsProfileError(Exception):
    """Generic on purpose: no credentials or paths in the message."""


def _resolve(profile: str) -> dict[str, str]:
    session = botocore.session.Session(profile=profile)
    credentials = session.get_credentials()
    if credentials is None:
        raise AwsProfileError("AWS profile did not resolve to credentials")
    frozen = credentials.get_frozen_credentials()
    if not frozen.access_key or not frozen.secret_key:
        raise AwsProfileError("AWS profile resolved to empty credentials")
    env = {"AWS_ACCESS_KEY_ID": frozen.access_key, "AWS_SECRET_ACCESS_KEY": frozen.secret_key}
    if frozen.token:
        env["AWS_SESSION_TOKEN"] = frozen.token
    if region := session.get_config_variable("region"):
        env["AWS_REGION"] = region
    return env


async def resolve_profile(profile: str) -> dict[str, str]:
    """Sandbox variables for `profile`. botocore is synchronous, so it runs in a thread.

    On timeout the thread cannot be cancelled and finishes in the background; its result is discarded.
    """
    try:
        return await asyncio.wait_for(asyncio.to_thread(_resolve, profile), RESOLVE_TIMEOUT_SECONDS)
    except AwsProfileError:
        raise
    except TimeoutError:
        log.error("AWS profile resolution timed out after %ss", RESOLVE_TIMEOUT_SECONDS)
        raise AwsProfileError("AWS profile resolution timed out") from None
    except Exception as e:  # noqa: BLE001 - any botocore failure is reported generically
        # Only the exception type: botocore messages can contain paths or fragments of secrets.
        log.error("AWS profile did not resolve: %s", type(e).__name__)
        raise AwsProfileError("AWS profile did not resolve to credentials") from None
