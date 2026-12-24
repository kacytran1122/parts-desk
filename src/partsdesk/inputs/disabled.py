"""The default live input: no calls, no provider code, and a clear answer on the live routes."""
from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from types import MappingProxyType

from fastapi import APIRouter, Depends, HTTPException

from partsdesk.api.auth import require_operator
from partsdesk.api.deps import limit_webhook
from partsdesk.domain import CaptureKind

UNAVAILABLE = "Live calls are off on this instance. Use the training fixtures or uploads."
OPERATOR_ROUTES = (("POST", "expect-photo"), ("POST", "facetime"), ("POST", "facetime/end"),
                   ("POST", "capture-tag"), ("GET", "preview"))
WEBHOOK_PATH = "/api/chert/messages"


async def _unavailable() -> None:
    raise HTTPException(503, UNAVAILABLE)


def _router() -> APIRouter:
    router = APIRouter()
    for method, name in OPERATOR_ROUTES:
        router.add_api_route(f"/api/inspections/{{inspection_id}}/{name}", _unavailable, methods=[method],
                             dependencies=[Depends(require_operator)])
    router.add_api_route(WEBHOOK_PATH, _unavailable, methods=["POST"], dependencies=[Depends(limit_webhook)])
    return router


class NoLiveInput:
    def __init__(self) -> None:
        self.routers: tuple[APIRouter, ...] = (_router(),)
        self.errors: Mapping[type[Exception], int] = MappingProxyType({})

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        yield

    def tag_confirmed(self, inspection_id: str) -> None:
        """No caller to prompt."""

    def retake_requested(self, inspection_id: str, kind: CaptureKind) -> None:
        """No caller to prompt."""

    def inspection_closed(self, inspection_id: str) -> None:
        """No call to end."""
