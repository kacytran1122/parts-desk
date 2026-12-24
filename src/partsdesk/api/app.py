"""App construction: settings check, service wiring, error mapping, security headers, static UI.

Run with: uv run uvicorn --factory partsdesk.api.app:create_app --host 127.0.0.1 --port 8000
Use a single worker; rate limits and any live call are held in process memory.
"""
from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from partsdesk.api import routes_inspections
from partsdesk.api.auth import require_operator
from partsdesk.api.deps import FAILED_LOGIN_LIMIT, WEBHOOK_LIMIT, WRITE_LIMIT, SlidingWindow
from partsdesk.config import Settings
from partsdesk.inputs.registry import live_input
from partsdesk.inputs.upload import CameraPoseError, UploadTooLarge
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import (CorrectionError, InspectionService, NotFound, StaleCapture, SupersededRequest,
                               WorkflowError)
from partsdesk.storage.evidence import EvidenceStore
from partsdesk.vision.images import CaptureError

STATIC = Path(__file__).resolve().parents[1] / "static"
log = logging.getLogger("partsdesk")

SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' blob:; style-src 'self'; script-src 'self'; "
                                "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
                                "form-action 'self'"),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}

ERRORS: dict[type[Exception], int] = {
    NotFound: 404, WorkflowError: 409, StaleCapture: 409, SupersededRequest: 409,
    CaptureError: 422, CorrectionError: 422, CameraPoseError: 422, UploadTooLarge: 413,
}
NO_STORE = {"Cache-Control": "no-store"}


def _install_error_handlers(app: FastAPI, errors: Mapping[type[Exception], int]) -> None:
    for error_type, status in errors.items():
        async def handler(request: Request, error: Exception, status: int = status) -> JSONResponse:
            log.info("%s %s -> %s (%s)", request.method, request.url.path, status, type(error).__name__)
            return JSONResponse({"detail": str(error) or "Request failed."}, status_code=status, headers=NO_STORE)

        app.add_exception_handler(error_type, handler)

    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Internal error. The inspection record is unchanged."}, status_code=500,
                            headers={**SECURITY_HEADERS, **NO_STORE})

    app.add_exception_handler(Exception, unexpected)


def create_app(settings: Settings | None = None, *,
               http_transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    settings = settings or Settings.from_env(os.environ)
    problems = settings.problems()
    if problems:
        raise RuntimeError("Parts Desk configuration: " + " ".join(problems))

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with app.state.live_input.running():
            yield

    app = FastAPI(title="Parts Desk", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.service = InspectionService(settings.db_path, EvidenceStore(settings.evidence_dir), GE_FOOTER_RULE)
    app.state.write_limiter = SlidingWindow(WRITE_LIMIT)
    app.state.webhook_limiter = SlidingWindow(WEBHOOK_LIMIT)
    app.state.failed_logins = SlidingWindow(FAILED_LOGIN_LIMIT)
    live = live_input(settings, app.state, http_transport)
    app.state.live_input = live

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # noqa: ANN001, ANN202 - Starlette signature
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    _install_error_handlers(app, {**ERRORS, **live.errors})
    for router in (routes_inspections.router, *live.routers):
        app.include_router(router)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/healthz", include_in_schema=False)
    async def health() -> dict[str, str]:
        # Liveness only. Credential readiness stays behind operator authentication.
        return {"status": "ok"}

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/api/config", dependencies=[Depends(require_operator)])
    async def config() -> dict:
        return {"mode": "live" if settings.live else "drill", "facetime_ready": settings.facetime_ready,
                "messaging_ready": settings.messaging_ready}

    return app
