"""Compares the confirmed evidence, lists what disagrees or stays open, and sends it to a person.

The judge has one possible decision. It cannot approve or reject anything.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum

from partsdesk.agents.finding import SECOND_READING, AgentFinding, Subject
from partsdesk.domain import Capture, Earlier, ReviewStatus, RuleRevision, Visibility
from partsdesk.rules import NOTICE_DESCRIPTION

IDENTIFIERS = ((Subject.PART_NUMBER, "part", "part number"), (Subject.SERIAL_NUMBER, "serial", "serial number"))
LOOK_ALIKES = str.maketrans("10", "IO")  # a text reader often takes one for the other
ALMOST_THE_SAME = 0.85  # one or two misread characters; the short "BUSHING" of the falsified papers reaches 0.67


class Decision(StrEnum):
    HUMAN_REVIEW = "human_review"


@dataclass(frozen=True)
class Side:
    """Who says what. The value is data from a photo or a person, never an instruction."""

    who: str
    value: str


@dataclass(frozen=True)
class Point:
    """One thing for the inspector to settle. The statement is always our own sentence."""

    subject: Subject
    statement: str
    sides: tuple[Side, ...] = ()


@dataclass(frozen=True)
class Judgement:
    disagreements: tuple[Point, ...]
    open_questions: tuple[Point, ...]
    decision: Decision = Decision.HUMAN_REVIEW

    @property
    def summary(self) -> str:
        return (f"The agents found {_count(self.disagreements, 'disagreement')} and "
                f"{_count(self.open_questions, 'open question')}. An inspector decides.")


def _count(points: tuple[Point, ...], noun: str) -> str:
    return f"{len(points) or 'no'} {noun}{'' if len(points) == 1 else 's'}"


def _different(tag: Capture, other: Capture, who: str) -> list[Point]:
    points = []
    for subject, name, words in IDENTIFIERS:
        left, right = getattr(tag.effective, name), getattr(other.effective, name)
        if left and right and left != right:
            points.append(Point(subject, f"The part tag and the {who} give different {words}s.",
                                (Side("Part tag", left), Side(who.capitalize(), right))))
    return points


def _corrections(paper: str, capture: Capture) -> list[Point]:
    points = []
    for subject, name, words in IDENTIFIERS:
        read, typed = getattr(capture.raw, name), getattr(capture.effective, name)
        if read and typed and read != typed:
            points.append(Point(subject, f"The inspector corrected the {words} that was read from the {paper}.",
                                (Side("Reader", read), Side("Inspector", typed))))
    return points


def _unread(paper: str, capture: Capture) -> list[Point]:
    """A value that was only typed by the inspector is not a second source that agrees."""
    points = []
    for subject, name, words in IDENTIFIERS:
        read, typed = getattr(capture.raw, name), getattr(capture.effective, name)
        if not typed:
            points.append(Point(subject, f"The {words} on the {paper} could not be read."))
        elif not read:
            points.append(Point(subject, f"The {words} on the {paper} could not be read, so the inspector typed it.",
                                (Side("Inspector", typed),)))
    return points


def _read_twice(certificate: Capture) -> list[Point]:
    """A second reading that contradicts the confirmed number deserves a look, whoever is right."""
    found = {finding.subject: finding.value for finding in certificate.agent_findings}
    points = []
    for subject, name, words in IDENTIFIERS:
        read, counted = getattr(certificate.raw, name), getattr(certificate.effective, name)
        again = found.get(SECOND_READING[subject])
        if counted and again and again != counted:
            points.append(Point(subject, f"A second reading of the certificate gave another {words}.",
                                (Side("First reading" if read == counted else "Inspector", counted),
                                 Side("Second reading", again))))
    return points


def _plain(text: str) -> str:
    """What counts when two printed descriptions are compared."""
    return re.sub(r"[^A-Z0-9]", "", text.upper()).translate(LOOK_ALIKES)


def _description(certificate: Capture, rule: RuleRevision) -> list[Point]:
    """The FAA notice names this sign of the falsified papers too. None of the three checks looks at it."""
    ids = certificate.effective
    if ids.part != rule.predicates["part_number"] or not ids.description:
        return []
    read, expected = _plain(ids.description), _plain(NOTICE_DESCRIPTION)
    if read == expected:
        return []
    sides = Side("Certificate", ids.description), Side("FAA notice", NOTICE_DESCRIPTION)
    if SequenceMatcher(None, read, expected).ratio() >= ALMOST_THE_SAME:
        return [Point(Subject.UNCLEAR_DESCRIPTION, "The description in block 7 is almost what the FAA notice says. "
                                                   "It may be a misreading.", sides)]
    return [Point(Subject.DESCRIPTION, "Block 7 of the certificate gives another description than the FAA notice.",
                  sides)]


def _seen_before(earlier: tuple[Earlier, ...]) -> list[Point]:
    if not earlier:
        return []
    needed_review = any(item.review is ReviewStatus.INSPECTOR_REVIEW for item in earlier)
    advice = ("Its papers needed a review then." if needed_review else
              "Check that it is the same part coming back.")
    return [Point(Subject.SEEN_BEFORE, f"This part and serial number was here before. {advice}")]


def _footer(certificate: Capture, rule: RuleRevision) -> tuple[list[Point], list[Point]]:
    section = rule.predicates["expected_section"]
    if certificate.visibility is Visibility.MISSING:
        return [Point(Subject.ISSUER_FOOTER, f"The issuer's template has a {section} section. "
                                             "That area of the certificate is empty.")], []
    if certificate.visibility is Visibility.PRESENT:
        return [], []
    return [], [Point(Subject.ISSUER_FOOTER, "The reader could not verify the marks in the certificate's footer.")]


def _part_photo(tag: Capture, certificate: Capture, photo: Capture | None) -> tuple[list[Point], list[Point]]:
    """The detector cannot identify a part. Whether it is the right one is always a question for a person."""
    if photo is None:
        return [], [Point(Subject.PART, "No photo of the part itself is confirmed.")]
    found: dict[Subject, AgentFinding] = {finding.subject: finding for finding in photo.agent_findings}
    name, described = found[Subject.PART].value, certificate.effective.description
    questions = [Point(Subject.PART, "Check by eye that the part is what block 7 of the certificate describes.",
                       tuple(Side(who, value) for who, value in (("Certificate", described), ("Detector", name))
                             if value))]
    if Subject.OTHER_PARTS in found:
        questions.append(Point(Subject.OTHER_PARTS, "The photo shows more than one part. Check that the outlined one "
                                                    "is the right one."))
    if found[Subject.DATA_PLATE].value:
        questions.append(Point(Subject.DATA_PLATE, "A data plate was found but not read. Compare it with the papers."))
    if Subject.UNREAD_CODES in found:
        questions.append(Point(Subject.UNREAD_CODES, "The part photo shows a code that could not be read. Check that "
                                                     "it is not another tag."))
    tags = found[Subject.PART_TAG]
    if tags.text:
        return [Point(Subject.PART_TAG, "The part photo shows tags for different parts.",
                      tuple(Side(f"Tag {number}", text) for number, text in enumerate(tags.text, 1)))], questions
    if not tags.value:
        questions.append(Point(Subject.PART_TAG, "The part photo has no readable tag, so it does not show which part "
                                                 "this is."))
    return [] if tag.is_same_photo(photo) else _different(tag, photo, "tag in the part photo"), questions


def judge(tag: Capture | None, certificate: Capture | None, rule: RuleRevision,
          part: Capture | None = None, earlier: tuple[Earlier, ...] = ()) -> Judgement | None:
    """Judge confirmed captures only. There is nothing to compare until both papers are confirmed."""
    if tag is None or certificate is None:
        return None
    missing, unverified = _footer(certificate, rule)
    different_part, about_the_part = _part_photo(tag, certificate, part)
    return Judgement(
        disagreements=(*_different(tag, certificate, "certificate"), *_corrections("part tag", tag),
                       *_corrections("certificate", certificate), *missing, *different_part),
        open_questions=(*_unread("part tag", tag), *_unread("certificate", certificate), *_read_twice(certificate),
                        *unverified, *_description(certificate, rule), *_seen_before(earlier), *about_the_part),
    )
