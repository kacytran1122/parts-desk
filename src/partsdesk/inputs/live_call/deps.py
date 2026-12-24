"""Request-scoped access to the live call and the latest caller frame."""
from __future__ import annotations

from fastapi import Request

from partsdesk.inputs.live_call.live.frames import FrameStore
from partsdesk.inputs.live_call.live.manager import LiveCalls


def get_frames(request: Request) -> FrameStore:
    return request.app.state.frames


def get_calls(request: Request) -> LiveCalls:
    return request.app.state.calls
