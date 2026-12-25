"""What both servers have in common: the pages, the security headers, the error answers and the health check.

`app.py` builds the full app on it, and `demo.py` the public demo.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.middleware import Middleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from partsdesk.inputs.training import FOLDER as TRAINING_PHOTOS

log = logging.getLogger("partsdesk")

PAGES = Path(__file__).resolve().parents[3] / "frontend/dist"  # React writes them, see frontend/scripts/build.mjs
NOT_BUILT = "The pages are not built yet. Run npm ci --ignore-scripts and npm run build in frontend/, then reload."

SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; img-src 'self' blob:; media-src 'self' blob:; "
                                "style-src 'self'; script-src 'self'; "
                                "connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
                                "form-action 'self'"),
    "Strict-Transport-Security": "max-age=31536000",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=()",  # the worksheet photographs the papers
}
NO_STORE = {"Cache-Control": "no-store"}


class SecurityHeaders:
    """Adds them to every answer. The request passes untouched, so a route can still see that a visitor has left."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(SECURITY_HEADERS)
                # A page and its script belong together, so a browser asks for both whether they are still current.
                headers.setdefault("Cache-Control", "no-store" if scope["path"].startswith("/api/") else "no-cache")
            await send(message)

        await self._app(scope, receive, send_with_headers)


def _install_error_handlers(app: FastAPI, errors: Mapping[type[Exception], int]) -> None:
    for error_type, status in errors.items():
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


def new_app(errors: Mapping[type[Exception], int], *gates: Middleware) -> FastAPI:
    """A server that only knows its health so far. What the gates refuse gets the security headers too."""
    # A redirect to another spelling of an address would repeat the Host header, which anybody can write.
    app = FastAPI(title="Parts Desk", docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False,
                  middleware=[Middleware(SecurityHeaders), *gates])
    _install_error_handlers(app, errors)

    @app.get("/healthz", include_in_schema=False)
    async def health() -> dict[str, str]:
        # Liveness only. Credential readiness stays behind operator authentication.
        return {"status": "ok"}

    return app


def configuration(reads_part_photos: bool) -> dict[str, object]:
    """What the worksheet asks before it opens its camera."""
    return {"mode": "drill", **({"part_photos": True} if reads_part_photos else {})}


def add_pages(app: FastAPI, name: str) -> None:
    """`name` is the folder in frontend/dist: the pages of the app and of the demo reach their cases differently."""
    folder = PAGES / name
    app.mount("/static/fixtures", StaticFiles(directory=TRAINING_PHOTOS), name="training photos")
    app.mount("/static", StaticFiles(directory=folder / "static", check_dir=False), name="static")

    def page(file: str) -> FileResponse:
        if not (folder / file).is_file():
            raise HTTPException(503, NOT_BUILT)
        return FileResponse(folder / file)

    @app.get("/", include_in_schema=False)
    async def landing() -> FileResponse:
        return page("landing.html")

    @app.get("/desk", include_in_schema=False)
    @app.get("/desk/", include_in_schema=False)
    async def desk() -> FileResponse:
        return page("desk.html")
