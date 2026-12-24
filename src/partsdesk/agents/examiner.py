"""Hands each photo to the agents that can read it. Nothing here is confirmed yet."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from partsdesk.agents import issuer_agent, paper_agent
from partsdesk.agents.finding import AgentFinding
from partsdesk.domain import CaptureKind, Identifiers, Visibility
from partsdesk.vision.certificate import CertificateReading
from partsdesk.vision.qr import TagReading


@dataclass(frozen=True)
class Examination:
    """What one photo shows, before an inspector confirms or rejects it."""

    identifiers: Identifiers
    reason: str
    visibility: Visibility | None = None
    observations: tuple[str, ...] = ()
    crop_png: bytes | None = None
    findings: tuple[AgentFinding, ...] = ()


class Examiner:
    def __init__(self, tag_reader: Callable[[bytes], TagReading],
                 certificate_reader: Callable[[bytes], CertificateReading]) -> None:
        self._read_tag, self._read_certificate = tag_reader, certificate_reader

    def examine(self, kind: CaptureKind, photo: bytes) -> Examination:
        return self._tag(photo) if kind is CaptureKind.TAG else self._certificate(photo)

    def _tag(self, photo: bytes) -> Examination:
        tag = self._read_tag(photo)
        return Examination(Identifiers(tag.part, tag.serial), "Training QR decoded.")

    def _certificate(self, photo: bytes) -> Examination:
        reading = self._read_certificate(photo)
        return Examination(Identifiers(reading.part, reading.serial, reading.description), reading.reason,
                           reading.visibility, reading.observations, reading.crop_png,
                           paper_agent.report(reading) + issuer_agent.report(reading))
