"""Operator authentication for every inspection route.

Without a token, only a direct localhost drill is trusted: the socket peer and the Host
header must both be local and no proxy headers may be present (defeats DNS rebinding and
tunnels). Failed attempts are throttled per client. `gate.py` runs this before reading a body.
"""
from __future__ import annotations

import hmac

from fastapi import HTTPException, Request

from partsdesk.api.deps import client_key
from partsdesk.config import Settings

LOCAL_PEERS = {"127.0.0.1", "::1"}
LOCAL_HOSTNAMES = {"127.0.0.1", "localhost", "::1"}
SIGN_IN = "Enter the inspector access token."
FORWARDING_HEADERS = ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-real-ip")


def _local_drill(request: Request, settings: Settings) -> bool:
    return (not settings.ops_token and request.client is not None
            and request.client.host in LOCAL_PEERS and request.url.hostname in LOCAL_HOSTNAMES
            and not any(name in request.headers for name in FORWARDING_HEADERS))


def authenticate(request: Request) -> str:
    """Name the operator from the headers alone, or refuse. A valid token is never throttled."""
    settings: Settings = request.app.state.settings
    if settings.ops_token:
        supplied = request.headers.get("authorization", "")
        if hmac.compare_digest(supplied.encode(), f"Bearer {settings.ops_token}".encode()):
            return "operator"
    elif _local_drill(request, settings):
        origin = request.headers.get("origin")
        if request.method != "GET" and origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Cross-site requests are not accepted.")
        return "local-operator"
    failures, key = request.app.state.failed_logins, client_key(request)
    if failures.exceeded(key):
        raise HTTPException(429, "Too many failed sign-in attempts. Wait a minute and retry.")
    failures.record(key)
    raise HTTPException(401, SIGN_IN)


def require_operator(request: Request) -> str:
    """The operator that the request gate signed in. Without the gate, nobody is."""
    operator = getattr(request.state, "operator", None)
    if operator is None:
        raise HTTPException(401, SIGN_IN)
    return operator
