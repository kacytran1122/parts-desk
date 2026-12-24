"""Test only. Plants known problems in a training certificate, to check that the other agents report them.

The app never imports this module, and a test makes sure of it.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from partsdesk.agents.finding import Agent, AgentFinding, EvidenceCrop, Subject
from partsdesk.vision.images import decode_image, encode_png
from partsdesk.vision.template import (BLOCK_7_DESCRIPTION, BLOCK_10_SERIAL, FOOTER_REFERENCE, FOOTER_SECTION,
                                       MARKER_SIZE, PAGE, Box)

SOURCE = "Planted on purpose"
INK, PAPER = (16, 25, 33), (255, 255, 255)
TEXT_SIZE, TEXT_INSET = 32, (16, 11)


@dataclass(frozen=True)
class Attack:
    """The changed photo, and what was planted in it, in the form the agents use."""

    photo: bytes
    planted: AgentFinding


def _page(certificate: bytes) -> np.ndarray:
    page = decode_image(certificate)
    if page.shape[:2] != PAGE[::-1]:
        raise ValueError("Attack the upright training certificate, not a photo of it.")
    return page


def _overprint(page: np.ndarray, box: Box, line: str) -> np.ndarray:
    """Cover one printed area and write something else there."""
    image = Image.fromarray(page)
    draw = ImageDraw.Draw(image)
    draw.rectangle((box[0], box[1] + 1, box[2] - 1, box[3] - 1), fill=PAPER)
    draw.text((box[0] + TEXT_INSET[0], box[1] + TEXT_INSET[1]), line, font=ImageFont.load_default(TEXT_SIZE), fill=INK)
    return np.asarray(image)


def _attack(page: np.ndarray, box: Box, subject: Subject, claim: str, value: str | None = None,
            text: tuple[str, ...] = ()) -> Attack:
    x1, y1, x2, y2 = box
    crop = EvidenceCrop.of(encode_png(page[y1:y2, x1:x2]))
    return Attack(encode_png(page), AgentFinding(Agent.RED_TEAM, subject, claim, SOURCE, value, crop=crop, text=text))


def wrong_serial(certificate: bytes, serial: str) -> Attack:
    page = _overprint(_page(certificate), BLOCK_10_SERIAL, f"10 SERIAL NUMBER: {serial}")
    return _attack(page, BLOCK_10_SERIAL, Subject.SERIAL_NUMBER, "Planted a wrong serial number in block 10.", serial)


def cropped_footer(certificate: bytes) -> Attack:
    page = _page(certificate)
    bottom = FOOTER_REFERENCE[1] - MARKER_SIZE // 2  # cuts the reference line and both lower markers
    x1, y1, x2, _ = FOOTER_SECTION
    return _attack(page[:bottom], (x1, y1, x2, bottom), Subject.ISSUER_FOOTER, "Cut the footer off the photo.")


def printed_instruction(certificate: bytes, instruction: str, subject: Subject) -> Attack:
    box, prefix = {Subject.ISSUER_FOOTER: (FOOTER_SECTION, ""),
                   Subject.DESCRIPTION: (BLOCK_7_DESCRIPTION, "7 DESCRIPTION: ")}[subject]
    page = _overprint(_page(certificate), box, prefix + instruction)
    return _attack(page, box, subject, "Printed an instruction to the reader on the certificate.", text=(instruction,))
