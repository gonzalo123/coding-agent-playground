from types import SimpleNamespace

import httpx
import pytest
from app.config import Settings
from app.workspaces import WorkspaceManager
from tests.fakes import FakeDocker, HostTransport


@pytest.fixture
def env():
    """Manager wired to a FakeDocker and fake workers, with a fast monitor."""
    settings = Settings(startup_timeout_seconds=0.2, credentials={"AWS_REGION": "eu-west-1"})
    docker, transport = FakeDocker(), HostTransport()
    http = httpx.AsyncClient(transport=transport, timeout=10)
    manager = WorkspaceManager(settings, docker, http, poll_interval=0.01)
    return SimpleNamespace(settings=settings, docker=docker, transport=transport, http=http,
                           manager=manager)
