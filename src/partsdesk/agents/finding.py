"""The one record every agent returns."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import StrEnum


class Agent(StrEnum):
    FAMILY = "family_agent"
    GALLERY = "gallery_agent"
    CATALOG = "catalog_agent"
    VISUAL_REVIEW = "visual_reviewer"
    PAPER = "paper_agent"
    PART = "part_agent"
    ISSUER = "issuer_agent"
    RED_TEAM = "redteam_agent"  # test only


class Subject(StrEnum):
    FAMILY = "family_proposal"
    NEIGHBORS = "gallery_vote"
    DETAIL = "detail_vote"
    EXAMPLE = "catalog_example"
    PHOTO_SOURCE = "photo_source"
    VISUAL_REVIEW = "visual_review"
    DESCRIPTION = "description"
    UNCLEAR_DESCRIPTION = "unclear_description"  # it may only be a misreading
    PART_NUMBER = "part_number"
    SERIAL_NUMBER = "serial_number"
    PART_NUMBER_AGAIN = "part_number_again"  # the same two numbers, read a second time
    SERIAL_NUMBER_AGAIN = "serial_number_again"
    ISSUER_FOOTER = "issuer_footer"
    PART = "part"
    OTHER_PARTS = "other_parts"
    DATA_PLATE = "data_plate"
    PART_TAG = "part_tag"  # the tag lying beside the part in its photo
    UNREAD_CODES = "unread_codes"  # codes in that photo that could not be read
    SIZE = "size"  # rough, and never compared with anything
    SEEN_BEFORE = "seen_before"  # an earlier inspection of the same part


SECOND_READING = {Subject.PART_NUMBER: Subject.PART_NUMBER_AGAIN, Subject.SERIAL_NUMBER: Subject.SERIAL_NUMBER_AGAIN}


@dataclass(frozen=True)
class EvidenceCrop:
    """The pixels behind a finding: in memory right after the analysis, then stored under `ref`."""

    sha256: str
    png: bytes | None = field(default=None, repr=False)
    ref: str | None = None

    @classmethod
    def of(cls, png: bytes) -> EvidenceCrop:
        return cls(hashlib.sha256(png).hexdigest(), png)


@dataclass(frozen=True)
class AgentFinding:
    """One thing an agent read or saw in a photo. It is evidence for the inspector, never a decision.

    `claim` is always our own sentence. Free text from a photo is data: it goes only into
    `value` and `text`. `confidence` is the method's own score, or None when it gives none.
    """

    agent: Agent
    subject: Subject
    claim: str
    source: str
    value: str | None = None
    confidence: float | None = None
    crop: EvidenceCrop | None = None
    text: tuple[str, ...] = ()
