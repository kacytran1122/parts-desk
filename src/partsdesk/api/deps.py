"""Request-scoped access to app singletons, path constraints, and per-client rate limits."""
from __future__ import annotations

import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import HTTPException, Path, Request

from partsdesk.config import Settings
from partsdesk.service import InspectionService

InspectionId = Annotated[str, Path(pattern=r"^[a-f0-9]{12}$")]
CaptureId = Annotated[str, Path(pattern=r"^[a-f0-9]{16}$")]

WINDOW_SECONDS = 60.0
WRITE_LIMIT = 60
FAILED_LOGIN_LIMIT = 10
ANALYSIS_LIMIT = 1  # photos analyzed at once; reading a certificate took 1.3 GB of a 2 GB server's memory


class SlidingWindow:
    """Counts hits per key inside a rolling window."""

    def __init__(self, limit: int, window: float = WINDOW_SECONDS,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._limit, self._window, self._clock = limit, window, clock
        self._hits: dict[str, deque[float]] = {}
        self._swept = clock()

    def _recent(self, key: str) -> deque[float]:
        now, hits = self._clock(), self._hits.get(key, deque())
        while hits and now - hits[0] > self._window:
            hits.popleft()
        if hits:
            self._hits[key] = hits
        else:
            self._hits.pop(key, None)
        return hits

    def _forget_who_left(self) -> None:
        """At most once per window, so it costs little however many there are."""
        now = self._clock()
        if now - self._swept > self._window:
            self._hits = {key: hits for key, hits in self._hits.items() if now - hits[-1] <= self._window}
            self._swept = now

    def exceeded(self, key: str) -> bool:
        return len(self._recent(key)) >= self._limit

    def record(self, key: str) -> None:
        self._forget_who_left()
        self._hits[key] = self._recent(key)
        self._hits[key].append(self._clock())

    def allow(self, key: str) -> bool:
        if self.exceeded(key):
            return False
        self.record(key)
        return True


def client_key(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def get_service(request: Request) -> InspectionService:
    return request.app.state.service


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def limit_writes(request: Request) -> None:
    if not request.app.state.write_limiter.allow(client_key(request)):
        raise HTTPException(429, "Too many requests. Wait a moment and retry.")


async def analysis_slot(request: Request) -> AsyncIterator[None]:
    """Wait for a turn before loading a photo, so a burst of large photos cannot fill the memory."""
    async with request.app.state.analysis_slots:
        yield
