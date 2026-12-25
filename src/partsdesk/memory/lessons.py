"""Learns from the inspectors: which characters did they correct after the reader had read them?

A lesson only points at a character. It never changes what was read, and it fades when the reader gets that
character right often enough.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from partsdesk.domain import CaptureKind
from partsdesk.storage import repository as repo
from partsdesk.storage.database import Connection

LOOK_BACK = 200  # confirmed certificates
MIN_SHARE = 0.05  # one mistake in twenty times that the character was read


@dataclass(frozen=True)
class Lesson:
    read: str
    typed: str
    times: int


def learn(readings: Iterable[tuple[str, str]]) -> tuple[Lesson, ...]:
    """Compare what was read with what was confirmed, character by character. The most frequent mistake comes first."""
    pairs = [pair for read, typed in readings if len(read) == len(typed) for pair in zip(read, typed, strict=True)]
    seen = Counter(read for read, _ in pairs)
    mistakes = Counter((read, typed) for read, typed in pairs if read != typed)
    return tuple(Lesson(read, typed, times) for (read, typed), times in mistakes.most_common()
                 if times / seen[read] >= MIN_SHARE)


def lessons(db: Connection) -> tuple[Lesson, ...]:
    """What the last confirmed certificates teach."""
    values = [(getattr(read, name), getattr(typed, name))
              for read, typed in repo.confirmed_readings(db, CaptureKind.CERTIFICATE, LOOK_BACK)
              for name in ("part", "serial")]
    return learn((read, typed) for read, typed in values if read and typed)
