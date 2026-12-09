import logging
from dataclasses import replace
from types import SimpleNamespace

import pytest
from app import aws
from app.aws import AwsProfileError, resolve_profile
from app.config import load_settings
from tests.fakes import FakeWorker

SECRET = "SECRETKEY-do-not-leak-0123456789"
TOKEN = "SESSIONTOKEN-do-not-leak-0123456789"


class FakeSession:
    profile_missing = False
    frozen = SimpleNamespace(access_key="ASIAFAKEKEY0123456789", secret_key=SECRET, token=TOKEN)

    def __init__(self, profile=None):
        self.profile = profile

    def get_credentials(self):
        if self.profile_missing:
            raise RuntimeError(f"The config profile ({self.profile}) could not be found {SECRET}")
        return SimpleNamespace(get_frozen_credentials=lambda: self.frozen)

    def get_config_variable(self, name):
        return "eu-central-1" if name == "region" else None


@pytest.fixture
def fake_botocore(monkeypatch):
    monkeypatch.setattr(aws.botocore.session, "Session", FakeSession)
    monkeypatch.setattr(FakeSession, "profile_missing", False)


async def provision(env, **settings):
    env.manager.settings = replace(env.settings, **settings)
    ws = await env.manager.create("u", "task-tracker")
    env.transport.add(f"sandbox-{ws.preview_port}", FakeWorker(ws.worker_token))
    await ws.provision_task
    return ws


def sandbox_env(env, ws):
    return env.docker.containers_by_name[f"sandbox-{ws.preview_port}"].kwargs["environment"]


def test_load_settings_keeps_profile_out_of_credentials():
    s = load_settings({"AWS_PROFILE": "sandbox", "AWS_REGION": "eu-west-1"})
    assert s.aws_profile == "sandbox" and "AWS_PROFILE" not in s.credentials


async def test_profile_resolves_to_only_the_sandbox_variables(env, fake_botocore):
    ws = await provision(env, aws_profile="sandbox", credentials={"CLAUDE_CODE_USE_BEDROCK": "1"})
    e = sandbox_env(env, ws)
    assert ws.status == "STARTING"
    assert e["AWS_ACCESS_KEY_ID"] == "ASIAFAKEKEY0123456789"
    assert e["AWS_SECRET_ACCESS_KEY"] == SECRET and e["AWS_SESSION_TOKEN"] == TOKEN
    assert e["AWS_REGION"] == "eu-central-1" and e["CLAUDE_CODE_USE_BEDROCK"] == "1"
    assert not [k for k in e if k.startswith("AWS_") and k not in (
        "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_REGION")]
    assert "sandbox" not in e.values()
    assert not any(k in e for k in ("AWS_PROFILE", "AWS_CONFIG_FILE"))


async def test_explicit_region_wins_over_profile(env, fake_botocore):
    ws = await provision(env, aws_profile="sandbox", credentials={"AWS_REGION": "eu-west-1"})
    assert sandbox_env(env, ws)["AWS_REGION"] == "eu-west-1"


async def test_explicit_keys_win_and_profile_is_not_touched(env, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("profile must not be resolved")

    monkeypatch.setattr(aws.botocore.session, "Session", boom)
    creds = {"AWS_ACCESS_KEY_ID": "AKIAEXPLICIT0123", "AWS_SECRET_ACCESS_KEY": "explicit-secret-01"}
    ws = await provision(env, aws_profile="sandbox", credentials=creds)
    e = sandbox_env(env, ws)
    assert e["AWS_ACCESS_KEY_ID"] == "AKIAEXPLICIT0123" and "AWS_PROFILE" not in e


async def test_unknown_profile_fails_generic_without_secrets(env, fake_botocore, monkeypatch, caplog):
    monkeypatch.setattr(FakeSession, "profile_missing", True)
    caplog.set_level(logging.DEBUG)
    ws = await provision(env, aws_profile="nope")
    assert ws.status == "FAILED" and ws.error == "Failed to resolve AWS credentials"
    assert not env.docker.containers_by_name
    assert ws.id not in ws.error and SECRET not in ws.error and "nope" not in ws.error
    assert SECRET not in caplog.text and "RuntimeError" in caplog.text and "nope" not in caplog.text


async def test_resolved_credentials_are_not_logged(env, fake_botocore, caplog):
    caplog.set_level(logging.DEBUG)
    await provision(env, aws_profile="sandbox")
    assert SECRET not in caplog.text and TOKEN not in caplog.text


async def test_resolve_profile_without_credentials_is_generic(monkeypatch):
    class Empty(FakeSession):
        def get_credentials(self):
            return None

    monkeypatch.setattr(aws.botocore.session, "Session", Empty)
    with pytest.raises(AwsProfileError, match="did not resolve"):
        await resolve_profile("x")


async def test_resolve_runs_off_the_event_loop(monkeypatch):
    import threading

    seen = {}

    class Spy(FakeSession):
        def get_credentials(self):
            seen["thread"] = threading.current_thread()
            return super().get_credentials()

    monkeypatch.setattr(aws.botocore.session, "Session", Spy)
    await resolve_profile("x")
    assert seen["thread"] is not threading.main_thread()


async def test_slow_resolver_times_out_and_workspace_fails(env, fake_botocore, monkeypatch, caplog):
    import time

    class Slow(FakeSession):
        def get_credentials(self):
            time.sleep(0.5)
            return super().get_credentials()

    monkeypatch.setattr(aws.botocore.session, "Session", Slow)
    monkeypatch.setattr(aws, "RESOLVE_TIMEOUT_SECONDS", 0.05)
    caplog.set_level(logging.DEBUG)
    ws = await provision(env, aws_profile="p-xyz")
    assert ws.status == "FAILED" and ws.error == "Failed to resolve AWS credentials"
    assert not env.docker.containers_by_name
    assert SECRET not in caplog.text and "p-xyz" not in caplog.text
