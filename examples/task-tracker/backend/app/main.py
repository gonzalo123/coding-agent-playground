from typing import Annotated

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, StringConstraints

app = FastAPI()

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class TaskCreate(BaseModel):
    title: Title


class TaskUpdate(BaseModel):
    completed: bool = Field()


tasks: list[dict] = [
    {"id": 1, "title": "Read the project README", "completed": True},
    {"id": 2, "title": "Try adding a task", "completed": False},
    {"id": 3, "title": "Mark a task as completed", "completed": False},
]


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/tasks")
def list_tasks():
    return tasks


@app.post("/api/tasks", status_code=201)
def create_task(body: TaskCreate):
    task = {
        "id": max((t["id"] for t in tasks), default=0) + 1,
        "title": body.title,
        "completed": False,
    }
    tasks.append(task)
    return task


@app.patch("/api/tasks/{task_id}")
def update_task(task_id: int, body: TaskUpdate):
    for task in tasks:
        if task["id"] == task_id:
            task["completed"] = body.completed
            return task
    raise HTTPException(status_code=404, detail="Task not found")
