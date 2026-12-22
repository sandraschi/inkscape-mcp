"""Recent requests this backend actually received (GET /api/v1/request-log).

The installer smoke test (scripts/cua-smoke.py) compares ``count`` before and after it
clicks through the desktop app, to prove that the pages' fetches reach this backend.
``count`` is the running total, so two reads can be compared after the ring buffer wraps.
Same pattern as blender-mcp and browser-mcp.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any

from starlette.types import ASGIApp
from starlette.types import Message
from starlette.types import Receive
from starlette.types import Scope
from starlette.types import Send

LOG_PATH = "/api/v1/request-log"


class RequestLogMiddleware:
    """Pure ASGI (keeps SSE streaming intact): records method, path, origin and status."""

    def __init__(self, app: ASGIApp, log: RequestLog) -> None:
        self.app = app
        self.log = log

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == LOG_PATH:
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        entry: dict[str, Any] = {
            "ts": time.time(),
            "method": scope["method"],
            "path": scope["path"],
            "origin": headers.get(b"origin", b"").decode("latin-1"),
            "status": -1,
        }

        async def _send(message: Message) -> None:
            if message["type"] == "http.response.start":
                entry["status"] = message["status"]
            await send(message)

        self.log.add(entry)
        await self.app(scope, receive, _send)


class RequestLog:
    """Total number of requests and the most recent 200."""

    def __init__(self) -> None:
        self.count = 0
        self.entries: deque[dict[str, Any]] = deque(maxlen=200)

    def add(self, entry: dict[str, Any]) -> None:
        self.count += 1
        self.entries.append(entry)

    def snapshot(self) -> dict[str, Any]:
        return {"count": self.count, "requests": list(self.entries)}
