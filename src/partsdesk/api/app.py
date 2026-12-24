"""App construction: settings check, service wiring, error mapping, security headers, static UI.

Run with: uv run uvicorn --factory partsdesk.api.app:create_app --host 127.0.0.1 --port 8000
Use a single worker; rate limits are held in process memory.
"""
from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from partsdesk.api import routes_inspections
from partsdesk.api.auth import require_operator
from partsdesk.api.deps import ANALYSIS_LIMIT, FAILED_LOGIN_LIMIT, WRITE_LIMIT, SlidingWindow
from partsdesk.api.gate import RequestGate
from partsdesk.config import Settings
from partsdesk.geometry.factory import size_estimator
from partsdesk.inputs.upload import CameraPoseError, UploadTooLarge
from partsdesk.rules import GE_FOOTER_RULE
from partsdesk.service import (CorrectionError, InspectionService, NotFound, PartPhotosUnavailable, StaleCapture,
                               WorkflowError)
from partsdesk.storage.database import StorageUnavailable
from partsdesk.storage.factory import Storage, open_storage
from partsdesk.vision.detector import PartDetector
from partsdesk.vision.images import CaptureError
from partsdesk.vision.part_photo import PartPhotoReader

STATIC = Path(__file__).resolve().parents[1] / "static"
log = logging.getLogger("partsdesk")

SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' blob:; style-src 'self'; script-src 'self'; "
                                "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
                                "form-action 'self'"),
    "Strict-Transport-Security": "max-age=31536000",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}

ERRORS: dict[type[Exception], int] = {
    NotFound: 404, WorkflowError: 409, StaleCapture: 409,
    CaptureError: 422, CorrectionError: 422, CameraPoseError: 422, UploadTooLarge: 413,
    PartPhotosUnavailable: 503, StorageUnavailable: 503,
}
NO_STORE = {"Cache-Control": "no-store"}


def _install_error_handlers(app: FastAPI) -> None:
    for error_type, status in ERRORS.items():
        async def handler(request: Request, error: Exception, status: int = status) -> JSONResponse:
            log.info("%s %s -> %s (%s)", request.method, request.url.path, status, type(error).__name__)
            return JSONResponse({"detail": str(error) or "Request failed."}, status_code=status, headers=NO_STORE)

        app.add_exception_handler(error_type, handler)

    async def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        """Names our own fields. FastAPI's answer would also repeat what was sent."""
        fields = sorted({name for item in error.errors() if item["type"] != "extra_forbidden"
                         for name in item["loc"][1:2] if isinstance(name, str)})
        detail = f"That request was not accepted.{f' Check: {", ".join(fields)}.' if fields else ''}"
        return JSONResponse({"detail": detail}, status_code=422, headers=NO_STORE)

    app.add_exception_handler(RequestValidationError, invalid)

    async def unexpected(request: Request, error: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Internal error. The inspection record is unchanged."}, status_code=500,
                            headers={**SECURITY_HEADERS, **NO_STORE})

    app.add_exception_handler(Exception, unexpected)


def _service(settings: Settings, storage: Storage) -> InspectionService:
    reader = (PartPhotoReader(PartDetector.load(settings.part_model), size_estimator(settings))
              if settings.part_model else None)
    return InspectionService(*storage, GE_FOOTER_RULE, part_reader=reader)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env(os.environ)
    problems = settings.problems()
    if problems:
        raise RuntimeError("Parts Desk configuration: " + " ".join(problems))

    storage = open_storage(settings)
    app = FastAPI(title="Parts Desk", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings, app.state.storage = settings, storage
    app.state.service = _service(settings, storage)
    app.state.write_limiter = SlidingWindow(WRITE_LIMIT)
    app.state.failed_logins = SlidingWindow(FAILED_LOGIN_LIMIT)
    app.state.analysis_slots = asyncio.Semaphore(ANALYSIS_LIMIT)
    app.add_middleware(RequestGate)  # added first, so the security headers below also cover its refusals

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # noqa: ANN001, ANN202 - Starlette signature
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        # A page and its script belong together, so a browser asks for both whether they are still current.
        response.headers.setdefault("Cache-Control", "no-store" if request.url.path.startswith("/api/") else "no-cache")
        return response

    _install_error_handlers(app)
    app.include_router(routes_inspections.router)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/healthz", include_in_schema=False)
    async def health() -> dict[str, str]:
        # Liveness only. Credential readiness stays behind operator authentication.
        return {"status": "ok"}

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/desk", include_in_schema=False)
    async def desk() -> FileResponse:
        return FileResponse(STATIC / "desk.html")

    @app.get("/api/config", dependencies=[Depends(require_operator)])
    async def config() -> dict:
        return {"mode": "drill", **({"part_photos": True} if app.state.service.reads_part_photos else {})}

    return app
