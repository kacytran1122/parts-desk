"""Breaks an inspection into tasks and decides which one comes next, and why.

There is no language model here: the same evidence always gives the same plan. It is made anew after every step, so it
changes with what was found and with what went wrong. The last task is always an inspector's decision.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from itertools import takewhile
from typing import NamedTuple

from partsdesk.agents.finding import Subject
from partsdesk.agents.judge import Judgement
from partsdesk.domain import Capture, CaptureKind, CaptureStatus, Stage

MAX_PHOTOS = 3  # of the same thing; after that, one more is not likely to help
STUCK = 2  # photos in a row that could not be used
YOU = "You"


class Status(StrEnum):
    DONE = "done"
    NEXT = "next"
    OPEN = "open"


@dataclass(frozen=True)
class Task:
    name: str
    title: str
    reason: str
    who: str
    status: Status = Status.OPEN
    photo: CaptureKind | None = None  # what the camera has to show for this task
    advice: str | None = None  # how to take a better photo, once several of them have failed


@dataclass(frozen=True)
class Plan:
    goal: str
    tasks: tuple[Task, ...]

    @property
    def next(self) -> Task | None:
        return next((task for task in self.tasks if task.status is Status.NEXT), None)

    @property
    def advice(self) -> str | None:
        return self.next.advice if self.next else None


@dataclass(frozen=True)
class Tries:
    """How the photos of one thing went so far."""

    readings: int = 0  # photos that could be read
    failures: int = 0  # photos in a row that led to nothing

    @property
    def are_enough(self) -> bool:
        return max(self.readings, self.failures) >= MAX_PHOTOS


def count_tries(photos: Sequence[Capture], unreadable: int = 0) -> Tries:
    """The photos of one thing, the oldest first, and how many more could not even be recorded."""
    since_confirmed = takewhile(lambda photo: photo.status is not CaptureStatus.CONFIRMED, reversed(photos))
    failures = sum(photo.status in {CaptureStatus.REJECTED, CaptureStatus.UNUSABLE} for photo in since_confirmed)
    return Tries(sum(photo.status is not CaptureStatus.UNUSABLE for photo in photos), failures + unreadable)


@dataclass(frozen=True)
class Situation:
    """All that the planner knows: the confirmed photos, what the judge made of them, and how the last photos went."""

    stage: Stage
    tag: Capture | None = None
    certificate: Capture | None = None
    part: Capture | None = None
    judgement: Judgement | None = None
    tries: Mapping[CaptureKind, Tries] = field(default_factory=dict)
    is_in_notice: bool = False
    reads_part_photos: bool = True

    def tried(self, kind: CaptureKind) -> Tries:
        return self.tries.get(kind, Tries())


class _Photo(NamedTuple):
    waits_in: Stage
    check: str
    title: str
    who: str
    advice: str


_PHOTOS = {
    CaptureKind.TAG: _Photo(Stage.CONFIRMING_TAG, "Check the tag reading", "Photograph the part tag", "QR reader",
                            "Lay the tag flat in even light, and fill the frame with it."),
    CaptureKind.CERTIFICATE: _Photo(
        Stage.CONFIRMING_CERTIFICATE, "Check the certificate reading", "Photograph the release certificate",
        "Text reader", "Show all four corner squares, without a shadow or glare."),
    CaptureKind.PART: _Photo(
        Stage.CONFIRMING_PART, "Check the part photo", "Photograph the part with its tag", "Part detector",
        "Lay the tag flat beside the part, and show all of both."),
}


def _photograph(now: Situation, kind: CaptureKind, confirmed: Capture | None, reason: str) -> Task:
    photo = _PHOTOS[kind]
    if now.stage is photo.waits_in:
        return Task(kind, photo.check, "Nothing counts before you have confirmed it.", YOU)
    if confirmed:
        return Task(kind, photo.title, "Confirmed by the inspector.", photo.who, Status.DONE)
    return Task(kind, photo.title, reason, photo.who, photo=kind)


def _another_part_photo_may_help(now: Situation) -> bool:
    return now.reads_part_photos and not now.tried(CaptureKind.PART).are_enough


def _starts_with_the_part(now: Situation) -> bool:
    if now.part:
        return now.tag is None or now.part.captured_at <= now.tag.captured_at
    if now.tag or now.stage is Stage.CONFIRMING_TAG:
        return False
    return now.stage is Stage.CONFIRMING_PART or _another_part_photo_may_help(now)


def _part_or_tag(now: Situation) -> tuple[Task, ...]:
    """The object comes first, and the tag beside it saves a photo. Where that does not work, the tag is enough."""
    tag = _photograph(now, CaptureKind.TAG, now.tag, "Its code says which part this is.")
    if not _starts_with_the_part(now):
        return (tag,)
    part = _photograph(now, CaptureKind.PART, now.part, "One photo shows the part and the numbers on its tag.")
    has_both = now.part is None or (now.tag is not None and now.tag.is_same_photo(now.part))
    return (part,) if has_both else (part, tag)


def _compare(now: Situation) -> Task:
    status = Status.DONE if now.judgement else Status.OPEN
    return Task("compare", "Compare the papers", "Three checks and the judge look for what does not fit.",
                "Checks and judge", status)


def _doubt(now: Situation) -> str | None:
    """What a better photo of the certificate could settle."""
    readable = {Subject.PART_NUMBER, Subject.SERIAL_NUMBER, Subject.ISSUER_FOOTER, Subject.UNCLEAR_DESCRIPTION}
    return next((point.statement for point in now.judgement.open_questions if point.subject in readable), None)


def _certificate_again(now: Situation) -> Task | None:
    doubt, waits = _doubt(now), now.stage is Stage.CONFIRMING_CERTIFICATE
    if not doubt or waits or now.tried(CaptureKind.CERTIFICATE).are_enough:
        return None
    return Task("certificate_again", "Photograph the certificate again", doubt, "Text reader",
                photo=CaptureKind.CERTIFICATE)


def _why_the_part(now: Situation) -> str:
    if now.judgement.disagreements:
        return "The papers do not fit, so look at the part itself."
    if now.is_in_notice:
        return "The FAA notice names this part number, so look at the part itself."
    return "Nobody has looked at the part itself yet."


def _part(now: Situation) -> Task | None:
    waits = now.stage is Stage.CONFIRMING_PART
    if _starts_with_the_part(now) or not (waits or now.part or _another_part_photo_may_help(now)):
        return None
    return _photograph(now, CaptureKind.PART, now.part, _why_the_part(now))


def _part_again(now: Situation) -> Task | None:
    """Only a photo with the part's own tag shows which part it is."""
    if now.part is None or now.stage is Stage.CONFIRMING_PART or not _another_part_photo_may_help(now):
        return None
    points = (*now.judgement.disagreements, *now.judgement.open_questions)
    reason = next((point.statement for point in points if point.subject in {Subject.PART_TAG, Subject.UNREAD_CODES}),
                  None)
    if _has_another_tag(now):
        reason = "The tag beside the part has other numbers. Make sure that it is this part's own tag."
    if reason is None:
        return None
    return Task("part_again", "Photograph the part again", reason, "Part detector", photo=CaptureKind.PART)


def _look_back(now: Situation) -> Task | None:
    if Subject.SEEN_BEFORE not in {point.subject for point in now.judgement.open_questions}:
        return None
    return Task("look_back", "Look at the earlier inspection", "The same part and serial number was here before.", YOU)


def _differ(left: Capture, right: Capture) -> bool:
    pairs = ((left.effective.part, right.effective.part), (left.effective.serial, right.effective.serial))
    return any(one and other and one != other for one, other in pairs)


def _has_another_tag(now: Situation) -> bool:
    return now.part is not None and not now.tag.is_same_photo(now.part) and _differ(now.tag, now.part)


def _issuer(now: Situation) -> Task | None:
    if Subject.ISSUER_FOOTER in {point.subject for point in now.judgement.disagreements}:
        reason = "A section of the certificate is missing. The request to the issuer is ready to copy."
    elif _differ(now.tag, now.certificate):
        reason = "The two papers give different numbers. Only the issuer can say which part it released."
    elif Subject.DESCRIPTION in {point.subject for point in now.judgement.open_questions}:
        reason = "Block 7 does not read as the FAA notice says. Only the issuer can say whether the form is its own."
    elif _has_another_tag(now) and not _another_part_photo_may_help(now):
        reason = ("The tag beside the part gives other numbers than the papers. Only the issuer can say which part it "
                  "released.")
    elif _doubt(now) and now.tried(CaptureKind.CERTIFICATE).are_enough:
        reason = "Several photos did not settle what the certificate says."
    else:
        return None
    return Task("issuer", "Keep the part apart and ask the issuer", reason, YOU)


def _decide(now: Situation) -> Task:
    if now.stage is Stage.CLOSED:
        return Task("decide", "Decide", "The inspector closed this inspection.", "An inspector", Status.DONE)
    return Task("decide", "Decide", "No agent can approve a part, and a certificate alone does not permit anybody to "
                "install it.", "An inspector")


def _goal(tag: Capture | None) -> str:
    # The patterns for both numbers allow only letters, digits and dashes, so they are safe to repeat.
    which = f"part {tag.effective.part}, serial {tag.effective.serial}," if tag else "a part"
    return f"Find out whether {which} and its certificate belong together."


def _after_failures(now: Situation, task: Task) -> Task:
    """After several photos that could not be used, the usual words would not help any more."""
    failures = now.tried(task.photo).failures if task.photo else 0
    if failures < STUCK:
        return task
    advice = _PHOTOS[task.photo].advice
    return replace(task, reason=f"{failures} photos in a row could not be used. {advice}", advice=advice)


def make_plan(now: Situation) -> Plan:
    """What waits for the inspector comes next. Otherwise what another photo can settle, then what only a person can."""
    papers = (*_part_or_tag(now),
              _photograph(now, CaptureKind.CERTIFICATE, now.certificate,
                          "Its numbers and its footer have to fit the tag and the issuer's template."),
              _compare(now))
    steps = (_certificate_again, _part, _part_again, _issuer, _look_back) if now.judgement else ()
    tasks = (*papers, *(task for task in (step(now) for step in steps) if task), _decide(now))
    waiting = next((kind for kind, photo in _PHOTOS.items() if photo.waits_in is now.stage), None)
    first = next((task for task in tasks if task.status is Status.OPEN and waiting in (None, task.name)), None)
    if now.stage is Stage.CLOSED or first is None:
        return Plan(_goal(now.tag), tasks)
    begun = replace(_after_failures(now, first), status=Status.NEXT)
    return Plan(_goal(now.tag), tuple(begun if task is first else task for task in tasks))
