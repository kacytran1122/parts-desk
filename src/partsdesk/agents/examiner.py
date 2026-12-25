"""Hands each photo to the agents that can read it. Nothing here is confirmed yet."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from partsdesk.agents import issuer_agent, paper_agent, part_agent, provenance
from partsdesk.agents.finding import AgentFinding
from partsdesk.domain import CaptureKind, Identifiers, Visibility
from partsdesk.geometry.base import PhotoFacts
from partsdesk.vision.certificate import CertificateReading
from partsdesk.vision.part_photo import PartReading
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


class PartPhotosUnavailable(Exception):
    """This server runs without the part model; the message is safe to show the operator."""


class Examiner:
    def __init__(self, tag_reader: Callable[[bytes], TagReading],
                 certificate_reader: Callable[[bytes], CertificateReading],
                 part_reader: Callable[[bytes, PhotoFacts], PartReading] | None = None) -> None:
        self._read_tag, self._read_certificate, self._read_part = tag_reader, certificate_reader, part_reader

    def can_examine(self, kind: CaptureKind) -> bool:
        return kind is not CaptureKind.PART or self._read_part is not None

    def examine(self, kind: CaptureKind, photo: bytes, facts: PhotoFacts = PhotoFacts()) -> Examination:
        if kind is CaptureKind.PART:
            return self._part(photo, facts)
        return {CaptureKind.TAG: self._tag, CaptureKind.CERTIFICATE: self._certificate}[kind](photo)

    def _tag(self, photo: bytes) -> Examination:
        tag = self._read_tag(photo)
        return Examination(Identifiers(tag.part, tag.serial), "Training QR decoded.")

    def _certificate(self, photo: bytes) -> Examination:
        reading = self._read_certificate(photo)
        return Examination(Identifiers(reading.part, reading.serial, reading.description), reading.reason,
                           reading.visibility, reading.observations, reading.crop_png,
                           (*paper_agent.report(reading), *paper_agent.check_again(reading),
                            *issuer_agent.report(reading)))

    def _part(self, photo: bytes, facts: PhotoFacts) -> Examination:
        """The identifiers are those of the tag lying beside the part, when there is exactly one."""
        if self._read_part is None:
            raise PartPhotosUnavailable("This server has no part model, so it cannot check part photos.")
        reading = self._read_part(photo, facts)
        findings, tag = part_agent.report(reading), reading.tags[0].tag if len(reading.tags) == 1 else None
        return Examination(Identifiers(tag.part, tag.serial) if tag else Identifiers(None, None), findings[0].claim,
                           crop_png=reading.part.crop_png if reading.part else None,
                           findings=findings + provenance.attribute(photo))
