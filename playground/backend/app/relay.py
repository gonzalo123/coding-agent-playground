"""HTTP and SSE proxy towards the worker of a sandbox."""

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime

import httpx
from fastapi import HTTPException, Response

from app.sandbox import worker_url
from app.workspaces import Workspace

log = logging.getLogger(__name__)
UNAVAILABLE = "Sandbox worker unavailable"


def _headers(ws: Workspace) -> dict[str, str]:
    return {"Authorization": f"Bearer {ws.worker_token}"}


def valid_question_id(question_id: str) -> bool:
    try:
        uuid.UUID(question_id)
    except ValueError:
        return False
    return True


async def forward(http: httpx.AsyncClient, ws: Workspace, method: str, path: str, *,
                  body: bytes | None = None, params: dict | None = None,
                  timeout: float = 10) -> Response:
    """Send the request to the worker and return its status and body unchanged."""
    headers = _headers(ws)
    if body is not None:
        headers["Content-Type"] = "application/json"
    try:
        r = await http.request(method, f"{worker_url(ws.preview_port)}{path}", content=body,
                               params=params, headers=headers, timeout=timeout)
    except httpx.HTTPError as e:
        log.warning("worker of %s unavailable: %s", ws.id, e)
        raise HTTPException(502, UNAVAILABLE) from e
    ws.touch()
    return Response(r.content, status_code=r.status_code,
                    media_type=r.headers.get("content-type", "application/json"))


def _envelope(ws: Workspace, type: str, payload: dict, event_id: int | None) -> str:
    return json.dumps({"id": event_id, "type": type, "workspace_id": ws.id, "run_id": None,
                       "timestamp": datetime.now(UTC).isoformat(), "payload": payload})


async def stream_events(http: httpx.AsyncClient, ws: Workspace, is_alive, preview_url: str,
                        last_event_id: str | None, retry_interval: float = 1.0,
                        waiting_interval: float = 15.0) -> AsyncIterator[str]:
    """Relay the worker SSE stream line by line, reconnecting with the last seen id.

    `is_alive()` is False once the workspace is FAILED or gone.
    """
    if last_event_id is None:
        payload = {"preview_url": preview_url, "user_id": ws.user_id, "project_id": ws.project_id}
        yield f"id: 0\nevent: workspace_created\ndata: {_envelope(ws, 'workspace_created', payload, 0)}\n\n"
    last_id = last_event_id
    last_sent = time.monotonic()
    while True:
        if not is_alive():
            message = ws.error or "Workspace failed or was removed"
            yield f"event: workspace_failed\ndata: {_envelope(ws, 'workspace_failed', {'message': message}, None)}\n\n"
            return
        headers = _headers(ws)
        if last_id is not None:
            headers["Last-Event-ID"] = last_id
        try:
            async with http.stream("GET", f"{worker_url(ws.preview_port)}/events", headers=headers,
                                   timeout=httpx.Timeout(10, read=None)) as r:
                if r.status_code == 200:
                    ws.touch()
                    async for line in r.aiter_lines():
                        if line.startswith("id:"):
                            last_id = line[3:].strip()
                        yield line + "\n"
                        last_sent = time.monotonic()
        except httpx.HTTPError:
            pass
        await asyncio.sleep(retry_interval)
        if time.monotonic() - last_sent >= waiting_interval:
            yield ": waiting\n\n"
            last_sent = time.monotonic()
