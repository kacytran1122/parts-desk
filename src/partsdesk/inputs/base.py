"""What the inspection API expects from a live input. The core never names a provider."""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from typing import Protocol

from fastapi import APIRouter

from partsdesk.domain import CaptureKind


class LiveInput(Protocol):
    """An optional live channel, such as a guided call.

    The three hooks run after an inspector action has been committed. They can prompt the
    caller, but they cannot change the inspection.
    """

    @property
    def routers(self) -> tuple[APIRouter, ...]: ...

    @property
    def errors(self) -> Mapping[type[Exception], int]: ...

    def running(self) -> AbstractAsyncContextManager[None]: ...

    def tag_confirmed(self, inspection_id: str) -> None: ...

    def retake_requested(self, inspection_id: str, kind: CaptureKind) -> None: ...

    def inspection_closed(self, inspection_id: str) -> None: ...
