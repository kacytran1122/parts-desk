"""The public demo: reads a visitor's photo, answers and forgets it. PARTS_DESK_PUBLIC_DEMO=1 starts it.

Nobody signs in, so anybody may send anything. The pages keep the inspection in the visitor's own browser. Only the
photo being read comes here, and nothing is written to a disk or a database.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Literal
from weakref import WeakValueDictionary

from fastapi import FastAPI, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from partsdesk.agents.examiner import Examination, Examiner, PartPhotosUnavailable
from partsdesk.agents.finding import AgentFinding
from partsdesk.api.base import add_pages, configuration, new_app
from partsdesk.api.deps import ANALYSIS_LIMIT, SlidingWindow, client_key
from partsdesk.domain import CaptureKind, Visibility
from partsdesk.geometry.base import PhotoFacts
from partsdesk.inputs.training import read_training_photo
from partsdesk.vision.certificate import CertificateReading, read_certificate
from partsdesk.vision.images import MAX_BYTES, CaptureError, as_jpeg
from partsdesk.vision.part_photo import PartReading
from partsdesk.vision.qr import TagReading, read_tag

UPLOAD_SECONDS = 120.0
PLACES = 12  # photos that are arriving, waiting or being read
PLACES_PER_VISITOR = 6  # half of them, so that one address cannot keep everybody else out
VISITOR_LIMIT = 30  # photos a minute; a whole class may share one address
IPV6_NETWORK = len("2001:0db8:0001:0002")  # the half that is the same for all addresses of one connection
LEFT = "The visitor has left."  # so nobody reads this answer

STATUS = {Visibility.PRESENT: "present", Visibility.MISSING: "missing", Visibility.UNRESOLVED: "unresolved",
          Visibility.RETAKE: "retake"}


def _address(text: str) -> IPv4Address | IPv6Address | None:
    try:
        address = ip_address(text.strip())
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def visitor_key(request: Request) -> str:
    """The visitor's own address. On Azure every request arrives from a server in between.

    That server adds the address it saw at the end of a list. The visitor may have written anything before it, and
    without a server in between the whole list.
    """
    peer = client_key(request)
    sender, added = _address(peer), _address(",".join(request.headers.getlist("x-forwarded-for")).split(",")[-1])
    seen = sender if added is None or (sender is not None and sender.is_global) else added
    return peer if seen is None else seen.exploded[:IPV6_NETWORK]  # an IPv4 address is shorter, so all of it counts


class WaitingRoom:
    """Photos are read one after the other, because there is memory for one. Visitors take turns."""

    def __init__(self) -> None:
        self._taken: Counter[str] = Counter()
        self._turn = asyncio.Semaphore(ANALYSIS_LIMIT)
        self._own_turns: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    @contextmanager
    def place(self, visitor: str) -> Iterator[None]:
        if self._taken.total() >= PLACES or self._taken[visitor] >= PLACES_PER_VISITOR:
            raise HTTPException(503, "The demo is busy. Wait a few seconds, then try again.", {"Retry-After": "10"})
        self._taken[visitor] += 1
        try:
            yield
        finally:
            self._taken -= Counter([visitor])  # this also forgets a visitor without photos

    @asynccontextmanager
    async def turn(self, visitor: str) -> AsyncIterator[None]:
        """Photos of the same visitor wait for each other first, so somebody else's never waits for all of them."""
        async with self._own_turns.setdefault(visitor, asyncio.Lock()), self._turn:
            yield


async def receive_photo(request: Request) -> bytes:
    """Counts what really arrives, and does not wait forever for the rest."""
    photo = bytearray()
    try:
        async with asyncio.timeout(UPLOAD_SECONDS):
            async for piece in request.stream():
                photo += piece
                if len(photo) > MAX_BYTES:
                    raise HTTPException(413, "Use a photo under 12 MB.")
    except TimeoutError as error:
        raise HTTPException(408, "The photo took too long to arrive. Try again.") from error
    except ClientDisconnect as error:
        raise HTTPException(400, LEFT) from error
    return bytes(photo)


def _tag(reading: TagReading) -> dict:
    return {"part": reading.part, "serial": reading.serial}


def _certificate(reading: CertificateReading) -> dict:
    return {"part": reading.part, "serial": reading.serial, "description": reading.description,
            "status": STATUS[reading.visibility], "reason": reading.reason,
            "observations": [{"text": text, "confidence": confidence} for text, confidence in reading.footer_lines],
            "footer": base64.b64encode(reading.crop_png).decode() if reading.crop_png else None}


def _finding(item: AgentFinding) -> dict:
    picture = as_jpeg(item.crop.png) if item.crop else None
    return {"agent": item.agent, "subject": item.subject, "claim": item.claim, "value": item.value,
            "confidence": item.confidence, "source": item.source, "text": item.text,
            "crop": base64.b64encode(picture).decode() if picture else None,
            "crop_sha256": hashlib.sha256(picture).hexdigest() if picture else None}


def _part(seen: Examination) -> dict:
    return {"part": seen.identifiers.part, "serial": seen.identifiers.serial, "reason": seen.reason,
            "findings": [_finding(item) for item in seen.findings]}


def create_demo(tag_reader: Callable[[bytes], TagReading] = read_tag,
                certificate_reader: Callable[[bytes], CertificateReading] = read_certificate,
                part_reader: Callable[[bytes, PhotoFacts], PartReading] | None = None,
                qr_width_mm: float | None = None) -> FastAPI:
    app = new_app({CaptureError: 422, PartPhotosUnavailable: 503})
    room, visitors = WaitingRoom(), SlidingWindow(VISITOR_LIMIT)
    examiner, training = Examiner(tag_reader, certificate_reader, part_reader), read_training_photo("part.jpg")
    add_pages(app, "public")

    def read_part(photo: bytes) -> dict:
        """The training photo comes back from the browser like every other. Only its own camera and code are known."""
        facts = training.facts if photo == training.data else PhotoFacts(qr_width_mm=qr_width_mm)
        return _part(examiner.examine(CaptureKind.PART, photo, facts))

    readers = {"tag": lambda photo: _tag(tag_reader(photo)), "part": read_part,
               "certificate": lambda photo: _certificate(certificate_reader(photo))}

    def read(kind: str, photo: bytes) -> dict:
        """The names in the answer are those that frontend/src/backends/cases.ts expects."""
        return {**readers[kind](photo), "digest": hashlib.sha256(photo).hexdigest()}

    @app.get("/api/config")
    async def config() -> dict:
        return configuration(examiner.can_examine(CaptureKind.PART))

    @app.post("/api/analyze/{kind}")
    async def analyze(kind: Literal["part", "tag", "certificate"], request: Request) -> dict:
        visitor = visitor_key(request)
        if visitors.exceeded(visitor):
            raise HTTPException(429, "Those were many photos in a minute. Wait a moment, then try again.")
        with room.place(visitor):
            visitors.record(visitor)
            photo = await receive_photo(request)
            async with room.turn(visitor):
                if await request.is_disconnected():
                    raise HTTPException(400, LEFT)
                return await run_in_threadpool(read, kind, photo)

    return app
