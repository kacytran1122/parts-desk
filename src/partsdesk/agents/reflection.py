"""Doubts its own reading: says where it may be wrong, before the inspector confirms it."""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from partsdesk.agents.finding import SECOND_READING, Subject
from partsdesk.domain import Capture, CaptureKind, CaptureStatus
from partsdesk.memory.lessons import Lesson

COMPARE = "Compare every character with the paper."
NUMBERS = ((Subject.PART_NUMBER, "part"), (Subject.SERIAL_NUMBER, "serial"))


@dataclass(frozen=True)
class Hint:
    """Where to look closely. It never changes a value."""

    subject: Subject
    text: str


def _second_reading(read: str | None, again: str | None) -> str | None:
    if read == again:
        return None
    if read is None:
        return f"Only a second reading gave a number: {again}. If the paper says the same, type it below."
    if again is None:
        return f"A second reading could not confirm this number. {COMPARE}"
    return f"A second reading gave {again}. {COMPARE}"


def _listed(words: Iterable[str]) -> str:
    *others, last = words
    return f"{', '.join(others)} and {last}" if others else last


def _corrected_before(read: str | None, lessons: tuple[Lesson, ...]) -> str | None:
    """One sentence about every character of this number that the reader has got wrong before."""
    fitting = [lesson for lesson in lessons if lesson.read in (read or "")]
    if not fitting:
        return None
    changes = _listed(f"{lesson.read} to {lesson.typed}" for lesson in fitting)
    characters = _listed(dict.fromkeys(lesson.read for lesson in fitting))
    return f"Inspectors have corrected {changes} before. Look closely at each {characters}."


def reflect(pending: Capture | None, lessons: tuple[Lesson, ...]) -> tuple[Hint, ...]:
    """Hints for a certificate that waits for the inspector. A tag's code is not read letter by letter."""
    if pending is None or pending.kind is not CaptureKind.CERTIFICATE or pending.status is not CaptureStatus.PENDING:
        return ()
    found = {finding.subject: finding.value for finding in pending.agent_findings}
    hints = []
    for subject, name in NUMBERS:
        read, second = getattr(pending.raw, name), SECOND_READING[subject]
        doubt = _second_reading(read, found[second]) if second in found else None
        hints += [Hint(subject, text) for text in (doubt, _corrected_before(read, lessons)) if text]
    return tuple(hints)
