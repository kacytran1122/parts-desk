import pytest

from partsdesk.domain import CaptureKind, Stage
from partsdesk.workflow import Command, WorkflowError, can_capture, next_stage

TAG, CERT, PART = CaptureKind.TAG, CaptureKind.CERTIFICATE, CaptureKind.PART


@pytest.mark.parametrize("first,shown", [(PART, {PART, TAG}), (TAG, {TAG})])
def test_the_part_with_its_tag_or_the_tag_alone_leads_to_the_certificate_and_the_review(first, shown) -> None:
    stage = Stage.AWAITING_TAG
    for command, kind, confirmed in [(Command.CAPTURE, first, ()), (Command.CONFIRM, first, shown),
                                     (Command.CAPTURE, CERT, shown), (Command.CONFIRM, CERT, {*shown, CERT})]:
        stage = next_stage(stage, command, kind, confirmed)
    assert stage is Stage.REVIEW_READY


def test_a_part_photo_without_a_readable_tag_leaves_the_tag_to_be_photographed() -> None:
    assert next_stage(Stage.CONFIRMING_PART, Command.CONFIRM, PART, {PART}) is Stage.AWAITING_TAG
    assert next_stage(Stage.CONFIRMING_PART, Command.RETAKE, PART) is Stage.AWAITING_TAG


def test_retake_returns_to_the_matching_awaiting_stage() -> None:
    assert next_stage(Stage.CONFIRMING_TAG, Command.RETAKE, TAG) is Stage.AWAITING_TAG
    assert next_stage(Stage.CONFIRMING_CERTIFICATE, Command.RETAKE, CERT, {TAG}) is Stage.AWAITING_CERTIFICATE


def test_a_rejected_replacement_leaves_the_confirmed_certificate_in_place() -> None:
    assert next_stage(Stage.CONFIRMING_CERTIFICATE, Command.RETAKE, CERT, {TAG, CERT}) is Stage.REVIEW_READY


def test_new_capture_replaces_pending_candidate_without_advancing() -> None:
    assert next_stage(Stage.CONFIRMING_TAG, Command.CAPTURE, TAG) is Stage.CONFIRMING_TAG


def test_reviewed_inspection_accepts_a_replacement_certificate() -> None:
    assert next_stage(Stage.REVIEW_READY, Command.CAPTURE, CERT) is Stage.CONFIRMING_CERTIFICATE


@pytest.mark.parametrize("stage,command,kind", [
    (Stage.AWAITING_TAG, Command.CAPTURE, CERT),
    (Stage.AWAITING_TAG, Command.CONFIRM, TAG),
    (Stage.AWAITING_CERTIFICATE, Command.CAPTURE, TAG),
    (Stage.REVIEW_READY, Command.CONFIRM, CERT),
    (Stage.CONFIRMING_PART, Command.CONFIRM, TAG),
    (Stage.CLOSED, Command.CAPTURE, TAG),
])
def test_out_of_order_commands_are_rejected(stage: Stage, command: Command, kind: CaptureKind) -> None:
    with pytest.raises(WorkflowError):
        next_stage(stage, command, kind)


def test_close_is_allowed_once_from_any_open_stage() -> None:
    assert next_stage(Stage.CONFIRMING_TAG, Command.CLOSE) is Stage.CLOSED
    with pytest.raises(WorkflowError):
        next_stage(Stage.CLOSED, Command.CLOSE)


def test_can_capture_reflects_the_transition_table() -> None:
    assert can_capture(Stage.AWAITING_TAG, TAG)
    assert not can_capture(Stage.AWAITING_TAG, CERT)
    assert can_capture(Stage.REVIEW_READY, CERT)
    assert not can_capture(Stage.CLOSED, CERT)


def test_the_part_can_also_be_photographed_after_both_papers() -> None:
    assert next_stage(Stage.REVIEW_READY, Command.CAPTURE, PART, {TAG, CERT}) is Stage.CONFIRMING_PART
    assert next_stage(Stage.CONFIRMING_PART, Command.CAPTURE, PART, {TAG, CERT}) is Stage.CONFIRMING_PART
    for answer, confirmed in ((Command.CONFIRM, {TAG, CERT, PART}), (Command.RETAKE, {TAG, CERT})):
        assert next_stage(Stage.CONFIRMING_PART, answer, PART, confirmed) is Stage.REVIEW_READY


def test_a_part_photo_comes_first_or_after_both_papers() -> None:
    assert {stage for stage in Stage if can_capture(stage, PART)} == {
        Stage.AWAITING_TAG, Stage.REVIEW_READY, Stage.CONFIRMING_PART}


def test_a_waiting_part_photo_is_settled_before_a_new_certificate() -> None:
    with pytest.raises(WorkflowError, match="part photo"):
        next_stage(Stage.CONFIRMING_PART, Command.CAPTURE, CERT)
