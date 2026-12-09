"""Pydantic models of the public API."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CreateWorkspace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str = Field("demo-user", pattern=r"^[A-Za-z0-9_-]{1,64}$")
    project_id: Literal["task-tracker"] = "task-tracker"


class WorkspaceOut(BaseModel):
    id: str
    user_id: str
    project_id: str
    status: str
    base_commit: str | None
    preview_port: int
    preview_url: str
    created_at: str
    last_activity_at: str
    error: str | None
