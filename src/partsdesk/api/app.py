"""The full app: settings check, storage, inspections behind a sign-in, and its pages.

Run with: uv run uvicorn --factory partsdesk.api.app:create_app --host 127.0.0.1 --port 8000
Use a single worker; rate limits are held in process memory.
"""
from __future__ import annotations

import asyncio
import os

from fastapi import Depends, FastAPI
from starlette.middleware import Middleware

from partsdesk.api import routes_inspections
from partsdesk.api.auth import require_operator
from partsdesk.api.base import add_pages, new_app
from partsdesk.api.demo import create_demo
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

ERRORS: dict[type[Exception], int] = {
    NotFound: 404, WorkflowError: 409, StaleCapture: 409,
    CaptureError: 422, CorrectionError: 422, CameraPoseError: 422, UploadTooLarge: 413,
    PartPhotosUnavailable: 503, StorageUnavailable: 503,
}


def _service(settings: Settings, storage: Storage) -> InspectionService:
    reader = (PartPhotoReader(PartDetector.load(settings.part_model), size_estimator(settings))
              if settings.part_model else None)
    return InspectionService(*storage, GE_FOOTER_RULE, part_reader=reader)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env(os.environ)
    problems = settings.problems()
    if problems:
        raise RuntimeError("Parts Desk configuration: " + " ".join(problems))
    if settings.public_demo:
        return create_demo()

    storage = open_storage(settings)
    app = new_app(ERRORS, Middleware(RequestGate))
    app.state.settings, app.state.storage = settings, storage
    app.state.service = _service(settings, storage)
    app.state.write_limiter = SlidingWindow(WRITE_LIMIT)
    app.state.failed_logins = SlidingWindow(FAILED_LOGIN_LIMIT)
    app.state.analysis_slots = asyncio.Semaphore(ANALYSIS_LIMIT)
    app.include_router(routes_inspections.router)
    add_pages(app, "app")

    @app.get("/api/config", dependencies=[Depends(require_operator)])
    async def config() -> dict:
        return {"mode": "drill", **({"part_photos": True} if app.state.service.reads_part_photos else {})}

    return app
