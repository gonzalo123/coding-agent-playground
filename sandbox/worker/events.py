"""Shared bounded event buffer with per-consumer cursors, and SSE formatting."""

import asyncio
import json
from collections import deque
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from worker.config import redact

KEEPALIVE_SECONDS = 15


class EventBuffer:
    def __init__(self, workspace_id: str, size: int = 2000, secrets: tuple[str, ...] = ()):
        self.workspace_id = workspace_id
        self.secrets = secrets
        self._events: deque[dict[str, Any]] = deque(maxlen=size)
        self._last_id = 0
        self._cond = asyncio.Condition()

    async def publish(self, type: str, payload: dict[str, Any] | None = None,
                      run_id: str | None = None) -> dict[str, Any]:
        # Redaction runs on the serialized payload so no field can bypass it.
        clean = json.loads(redact(json.dumps(payload or {}), self.secrets))
        async with self._cond:
            self._last_id += 1
            event = {
                "id": self._last_id,
                "type": type,
                "workspace_id": self.workspace_id,
                "run_id": run_id,
                "timestamp": datetime.now(UTC).isoformat(),
                "payload": clean,
            }
            self._events.append(event)
            self._cond.notify_all()
        return event

    async def stream(self, after_id: int = 0,
                     keepalive: float | None = KEEPALIVE_SECONDS) -> AsyncIterator[dict[str, Any] | None]:
        """Yield events with id > after_id; yield None as a keepalive tick on idle."""
        cursor = after_id
        while True:
            async with self._cond:
                try:
                    await asyncio.wait_for(
                        self._cond.wait_for(lambda c=cursor: self._last_id > c), keepalive)
                except TimeoutError:
                    pending = []
                else:
                    pending = [e for e in self._events if e["id"] > cursor]
            if not pending:
                yield None
                continue
            for event in pending:
                cursor = event["id"]
                yield event


def format_sse(event: dict[str, Any]) -> str:
    return f"id: {event['id']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"
