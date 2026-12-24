"""Reports what the certificate says in blocks 7, 8 and 10, each read from its own printed position."""
from __future__ import annotations

from partsdesk.agents.finding import Agent, AgentFinding, EvidenceCrop, Subject
from partsdesk.vision.certificate import BlockReading, CertificateReading
from partsdesk.vision.ocr import READER


def _finding(subject: Subject, block: BlockReading, claim: str, unread: str) -> AgentFinding:
    return AgentFinding(Agent.PAPER, subject, unread if block.text is None else claim, READER, block.text,
                        block.confidence, EvidenceCrop.of(block.crop_png))


def report(reading: CertificateReading) -> tuple[AgentFinding, ...]:
    """Three findings, or none when the page could not be straightened."""
    if reading.blocks is None:
        return ()
    description, part, serial = reading.blocks
    return (
        _finding(Subject.DESCRIPTION, description, "Block 7 of the certificate gives a description.",
                 "Block 7 of the certificate (description) could not be read."),
        # The patterns for blocks 8 and 10 allow only letters and digits, so these two values are safe to repeat.
        _finding(Subject.PART_NUMBER, part, f"Block 8 of the certificate reads part number {part.text}.",
                 "Block 8 of the certificate (part number) could not be read."),
        _finding(Subject.SERIAL_NUMBER, serial, f"Block 10 of the certificate reads serial number {serial.text}.",
                 "Block 10 of the certificate (serial number) could not be read."),
    )
