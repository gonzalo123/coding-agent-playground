"""Worker launcher for the e2e image: the real worker app with the scripted agent."""

from fake_agent.agent import FakeAgentClient
from worker.main import create_app as create_worker_app


def create_app():
    return create_worker_app(client_factory=FakeAgentClient)
