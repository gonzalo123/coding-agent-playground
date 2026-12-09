import copy

import pytest
from app import main
from fastapi.testclient import TestClient

client = TestClient(main.app)


@pytest.fixture(autouse=True)
def reset_state():
    original = copy.deepcopy(main.tasks)
    yield
    main.tasks[:] = original


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_list_tasks():
    r = client.get("/api/tasks")
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 3
    assert sum(t["completed"] for t in data) == 1


def test_create_task_strips_title():
    r = client.post("/api/tasks", json={"title": "  Buy milk  "})
    assert r.status_code == 201
    assert r.json() == {"id": 4, "title": "Buy milk", "completed": False}
    assert len(client.get("/api/tasks").json()) == 4


@pytest.mark.parametrize("body", [{"title": ""}, {"title": "   "}, {"title": "x" * 201}, {}])
def test_create_task_invalid(body):
    assert client.post("/api/tasks", json=body).status_code == 422


def test_patch_task():
    r = client.patch("/api/tasks/1", json={"completed": True})
    assert r.status_code == 200
    assert r.json()["completed"] is True
    r = client.patch("/api/tasks/1", json={"completed": False})
    assert r.json()["completed"] is False


def test_patch_missing():
    r = client.patch("/api/tasks/999", json={"completed": True})
    assert r.status_code == 404
    assert r.json() == {"detail": "Task not found"}
    assert client.patch("/api/tasks/1", json={}).status_code == 422
