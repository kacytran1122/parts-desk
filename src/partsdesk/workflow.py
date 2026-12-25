"""Deterministic inspection state machine."""
from __future__ import annotations

from collections.abc import Collection
from enum import StrEnum

from partsdesk.domain import CaptureKind, Stage


class Command(StrEnum):
    CAPTURE = "capture"
    CONFIRM = "confirm"
    RETAKE = "retake"
    CLOSE = "close"


class WorkflowError(Exception):
    """A command that is not allowed in the inspection's current stage."""


_TAG, _CERT, _PART = CaptureKind.TAG, CaptureKind.CERTIFICATE, CaptureKind.PART

WAITS_IN = {_TAG: Stage.CONFIRMING_TAG, _CERT: Stage.CONFIRMING_CERTIFICATE, _PART: Stage.CONFIRMING_PART}
# Which photos each stage takes. The first one shows the part with its tag beside it, or the tag alone.
TAKES: dict[Stage, tuple[CaptureKind, ...]] = {
    Stage.AWAITING_TAG: (_PART, _TAG),
    Stage.CONFIRMING_TAG: (_TAG,),
    Stage.AWAITING_CERTIFICATE: (_CERT,),
    Stage.CONFIRMING_CERTIFICATE: (_CERT,),
    Stage.REVIEW_READY: (_CERT, _PART),
    Stage.CONFIRMING_PART: (_PART,),
    Stage.CLOSED: (),
}

_GUIDANCE = {
    Stage.AWAITING_TAG: "Photograph the part with its tag first.",
    Stage.CONFIRMING_TAG: "Confirm or retake the tag reading.",
    Stage.AWAITING_CERTIFICATE: "Capture the certificate photo.",
    Stage.CONFIRMING_CERTIFICATE: "Confirm or retake the certificate reading.",
    Stage.REVIEW_READY: "Review the findings or submit a replacement certificate.",
    Stage.CONFIRMING_PART: "Confirm or retake the part photo.",
    Stage.CLOSED: "This inspection is closed. Start a new one.",
}


def can_capture(stage: Stage, kind: CaptureKind) -> bool:
    return kind in TAKES[stage]


def _missing_paper(confirmed: Collection[CaptureKind]) -> Stage:
    if _TAG not in confirmed:
        return Stage.AWAITING_TAG
    return Stage.REVIEW_READY if _CERT in confirmed else Stage.AWAITING_CERTIFICATE


def next_stage(stage: Stage, command: Command, kind: CaptureKind | None = None,
               confirmed: Collection[CaptureKind] = ()) -> Stage:
    """`confirmed` says what is confirmed once the command has run. A photo of the part can confirm its tag too."""
    if command is Command.CLOSE and stage is not Stage.CLOSED:
        return Stage.CLOSED
    if command is Command.CAPTURE and kind and can_capture(stage, kind):
        return WAITS_IN[kind]
    if command in (Command.CONFIRM, Command.RETAKE) and kind and stage is WAITS_IN[kind]:
        return _missing_paper(confirmed)
    raise WorkflowError(_GUIDANCE[stage])
