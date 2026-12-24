"""Checks made on the request headers, before any of the body is read.

FastAPI parses the whole body before it runs a dependency. A check there would let anyone
fill memory or disk with an upload, so this gate signs the operator in first and then caps
how much body may follow.
"""
from __future__ import annotations

import re

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from partsdesk.api.auth import authenticate
from partsdesk.inputs.upload import PHOTO_TOO_LARGE
from partsdesk.vision.images import MAX_BYTES

JSON_LIMIT = 16 * 1024
UPLOAD_LIMIT = MAX_BYTES + 1024 * 1024  # one photo and its form fields
_UPLOAD_PATH = re.compile(r"/api/inspections/[^/]+/uploads/")


def _refuse_declared_length(request: Request, limit: int, detail: str) -> None:
    declared = request.headers.get("content-length", "")
    if declared.isdecimal() and (len(declared) > len(str(limit)) or int(declared) > limit):
        raise HTTPException(413, detail)


def _capped(receive: Receive, limit: int, detail: str) -> Receive:
    """Count the bytes that really arrive, because a chunked body declares no length."""
    seen = 0

    async def counted() -> Message:
        nonlocal seen
        message = await receive()
        seen += len(message.get("body", b""))
        if seen > limit:
            raise HTTPException(413, detail)
        return message

    return counted


class RequestGate:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self._app(scope, receive, send)
            return
        request = Request(scope)
        limit, detail = ((UPLOAD_LIMIT, PHOTO_TOO_LARGE) if _UPLOAD_PATH.match(scope["path"])
                         else (JSON_LIMIT, "That request is too large."))
        try:
            request.state.operator = authenticate(request)
            _refuse_declared_length(request, limit, detail)
        except HTTPException as error:
            refusal = JSONResponse({"detail": error.detail}, status_code=error.status_code)
            await refusal(scope, receive, send)
            return
        await self._app(scope, _capped(receive, limit, detail), send)
