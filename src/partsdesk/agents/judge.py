"""Compares the confirmed evidence, lists what disagrees or stays open, and sends it to a person.

The judge has one possible decision. It cannot approve or reject anything.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from partsdesk.agents.finding import Subject
from partsdesk.domain import Capture, RuleRevision, Visibility

IDENTIFIERS = ((Subject.PART_NUMBER, "part", "part number"), (Subject.SERIAL_NUMBER, "serial", "serial number"))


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
        found = [_count(len(points), noun) for points, noun in
                 ((self.disagreements, "disagreement"), (self.open_questions, "open question")) if points]
        if not found:
            return "The agents found no disagreement. An inspector still decides."
        return f"The agents found {' and '.join(found)}. An inspector decides."


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _different_papers(tag: Capture, certificate: Capture) -> list[Point]:
    points = []
    for subject, name, words in IDENTIFIERS:
        left, right = getattr(tag.effective, name), getattr(certificate.effective, name)
        if left and right and left != right:
            points.append(Point(subject, f"The part tag and the certificate give different {words}s.",
                                (Side("Part tag", left), Side("Certificate", right))))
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
    return [Point(subject, f"The {words} on the {paper} could not be read.")
            for subject, name, words in IDENTIFIERS if not getattr(capture.effective, name)]


def _footer(certificate: Capture, rule: RuleRevision) -> tuple[list[Point], list[Point]]:
    section = rule.predicates["expected_section"]
    if certificate.visibility is Visibility.MISSING:
        return [Point(Subject.ISSUER_FOOTER, f"The issuer's template has a {section} section. "
                                             "That area of the certificate is empty.")], []
    if certificate.visibility is Visibility.PRESENT:
        return [], []
    return [], [Point(Subject.ISSUER_FOOTER, "The reader could not verify the marks in the certificate's footer.")]


def judge(tag: Capture | None, certificate: Capture | None, rule: RuleRevision) -> Judgement | None:
    """Judge confirmed captures only. There is nothing to compare until both papers are confirmed."""
    if tag is None or certificate is None:
        return None
    missing, unverified = _footer(certificate, rule)
    return Judgement(
        disagreements=(*_different_papers(tag, certificate), *_corrections("part tag", tag),
                       *_corrections("certificate", certificate), *missing),
        open_questions=(*_unread("part tag", tag), *_unread("certificate", certificate), *unverified),
    )
