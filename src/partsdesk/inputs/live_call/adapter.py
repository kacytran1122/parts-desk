"""Connects Chert FaceTime and iMessage to the worksheet through the LiveInput interface."""
from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from types import MappingProxyType

import httpx
from fastapi import APIRouter
from starlette.datastructures import State

from partsdesk.domain import CaptureKind
from partsdesk.inputs.live_call import routes_chert, routes_live
from partsdesk.inputs.live_call.chert.client import ChertError
from partsdesk.inputs.live_call.live.frames import FrameStore
from partsdesk.inputs.live_call.live.manager import CallBusy, LiveCalls
from partsdesk.inputs.live_call.speech.prompts import CERTIFICATE_REQUEST, CERTIFICATE_RETAKE, FRAMING_CUE

HTTP_TIMEOUT_SECONDS = 12.0


class LiveCallInput:
    def __init__(self, state: State, transport: httpx.AsyncBaseTransport | None,
                 calls: LiveCalls | None = None) -> None:
        self.routers: tuple[APIRouter, ...] = (routes_live.router, routes_chert.router)
        self.errors: Mapping[type[Exception], int] = MappingProxyType({CallBusy: 409, ChertError: 502})
        self._state, self._transport = state, transport
        self._calls = calls or LiveCalls()
        state.calls, state.frames = self._calls, FrameStore()

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS, transport=self._transport) as http:
            self._state.http = http
            try:
                yield
            finally:
                await self._calls.shutdown()

    def tag_confirmed(self, inspection_id: str) -> None:
        self._calls.say(inspection_id, CERTIFICATE_REQUEST)

    def retake_requested(self, inspection_id: str, kind: CaptureKind) -> None:
        self._calls.clear_prompts(inspection_id)
        self._calls.say(inspection_id, FRAMING_CUE if kind is CaptureKind.TAG else CERTIFICATE_RETAKE)

    def inspection_closed(self, inspection_id: str) -> None:
        self._calls.clear_prompts(inspection_id)
        self._calls.request_end(inspection_id)
