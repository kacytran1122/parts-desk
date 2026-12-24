"""Choose the live input from settings. This is the only module that knows the provider package."""
from __future__ import annotations

import httpx
from starlette.datastructures import State

from partsdesk.config import Settings
from partsdesk.inputs.base import LiveInput
from partsdesk.inputs.disabled import NoLiveInput


def live_input(settings: Settings, state: State, transport: httpx.AsyncBaseTransport | None) -> LiveInput:
    if not settings.live:
        return NoLiveInput()
    from partsdesk.inputs.live_call.adapter import LiveCallInput  # loaded only when the flag is on

    return LiveCallInput(state, transport)
