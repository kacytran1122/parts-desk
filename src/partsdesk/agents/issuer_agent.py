"""Compares the certificate's footer with the issuer's template: is the expected section there?"""
from __future__ import annotations

from partsdesk.agents.finding import Agent, AgentFinding, EvidenceCrop, Subject
from partsdesk.vision.certificate import CertificateReading

SOURCE = "Issuer template"


def report(reading: CertificateReading) -> tuple[AgentFinding, ...]:
    """Always one finding. Words printed in the footer are kept as text and never followed."""
    crop = EvidenceCrop.of(reading.crop_png) if reading.crop_png else None
    return (AgentFinding(Agent.ISSUER, Subject.ISSUER_FOOTER, reading.reason, SOURCE, reading.visibility.value,
                         reading.footer_confidence, crop, reading.observations),)
