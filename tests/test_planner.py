"""The planner decides what comes next. It plans anew after every step, and the last task is always a person's."""
from __future__ import annotations

from dataclasses import replace
from itertools import product

import pytest
from evidence import INSTRUCTION, PART, SERIAL, certificate, part_photo, tag, tag_in

from partsdesk.agents.judge import judge
from partsdesk.agents.planner import MAX_PHOTOS, STUCK, Plan, Situation, Status, Tries, count_tries, make_plan
from partsdesk.domain import (Capture, CaptureKind, CaptureStatus, Earlier, Identifiers, ReviewStatus, Stage,
                              Visibility)
from partsdesk.rules import GE_FOOTER_RULE

BEFORE = (Earlier("a1", 1.0, ReviewStatus.CHECKS_RECORDED),)
TAG_PHOTO, PAPER, PART_PHOTO = CaptureKind.TAG, CaptureKind.CERTIFICATE, CaptureKind.PART
ONCE, ENOUGH, IN_VAIN = Tries(readings=1), Tries(readings=MAX_PHOTOS), Tries(readings=1, failures=MAX_PHOTOS)


def plan(paper: Capture | None = None, part: Capture | None = None, stage: Stage = Stage.REVIEW_READY,
         earlier: tuple[Earlier, ...] = (), **facts) -> Plan:
    """The plan once both papers are confirmed."""
    paper = paper or certificate()
    return make_plan(Situation(stage, tag(), paper, part, judge(tag(), paper, GE_FOOTER_RULE, part, earlier), **facts))


def names(found: Plan, status: Status) -> list[str]:
    return [task.name for task in found.tasks if task.status is status]


@pytest.mark.parametrize("facts,name", [
    ({}, "part"), ({"reads_part_photos": False}, "tag"), ({"tries": {PART_PHOTO: IN_VAIN}}, "tag"),
], ids=["usually", "a server without the part model", "after many photos of the part"])
def test_the_plan_starts_with_the_object_or_else_with_its_tag(facts: dict, name: str) -> None:
    first = make_plan(Situation(Stage.AWAITING_TAG, **facts))
    assert first.next.name == name
    assert names(first, Status.OPEN) == ["certificate", "compare", "decide"]


@pytest.mark.parametrize("stage,photos,name", [
    (Stage.CONFIRMING_PART, {}, "part"), (Stage.AWAITING_TAG, {"part": part_photo(tags=())}, "tag"),
    (Stage.CONFIRMING_TAG, {}, "tag"), (Stage.AWAITING_CERTIFICATE, {"tag": tag()}, "certificate"),
    (Stage.CONFIRMING_CERTIFICATE, {"tag": tag()}, "certificate"),
])
def test_one_photo_follows_the_other(stage: Stage, photos: dict, name: str) -> None:
    assert make_plan(Situation(stage, **photos)).next.name == name


def test_a_tag_that_was_read_beside_the_part_needs_no_photo_and_no_step_of_its_own() -> None:
    photo, paper = part_photo(), certificate()
    begun = make_plan(Situation(Stage.AWAITING_CERTIFICATE, tag_in(photo), part=photo))
    assert [task.name for task in begun.tasks] == ["part", "certificate", "compare", "decide"]
    assert (names(begun, Status.DONE), begun.next.name) == (["part"], "certificate")
    judged = judge(tag_in(photo), paper, GE_FOOTER_RULE, photo)
    assert make_plan(Situation(Stage.REVIEW_READY, tag_in(photo), paper, photo, judged)).next.name == "decide"


def test_a_tag_that_was_photographed_after_the_part_stays_in_its_place() -> None:
    photo, close_up = part_photo(tags=()), replace(tag(), captured_at=4.0)
    for paper, judged in ((None, None), (certificate(), judge(close_up, certificate(), GE_FOOTER_RULE, photo))):
        found = make_plan(Situation(Stage.AWAITING_CERTIFICATE, close_up, paper, photo, judged))
        assert [task.name for task in found.tasks][:3] == ["part", "tag", "certificate"]


def test_a_number_that_the_inspector_corrected_on_the_tag_asks_for_no_other_photo_of_the_part() -> None:
    photo, paper = part_photo(), certificate(serial="00428")
    corrected = tag_in(photo, serial="00428")
    judged = judge(corrected, paper, GE_FOOTER_RULE, photo)
    for tries in ({PART_PHOTO: ONCE}, {PART_PHOTO: ENOUGH}):
        found = make_plan(Situation(Stage.REVIEW_READY, corrected, paper, photo, judged, tries))
        assert found.next.name == "decide"


@pytest.mark.parametrize("found", [
    make_plan(Situation(Stage.CONFIRMING_TAG)), make_plan(Situation(Stage.CONFIRMING_CERTIFICATE, tag())),
    make_plan(Situation(Stage.CONFIRMING_PART)), make_plan(Situation(Stage.CONFIRMING_PART, reads_part_photos=False)),
    plan(stage=Stage.CONFIRMING_CERTIFICATE), plan(stage=Stage.CONFIRMING_PART),
    plan(certificate(serial=None), stage=Stage.CONFIRMING_PART),
    plan(certificate(serial="00428"), part_photo(tags=()), stage=Stage.CONFIRMING_PART),
    plan(stage=Stage.CONFIRMING_PART, reads_part_photos=False),
    plan(stage=Stage.CONFIRMING_PART, tries={PART_PHOTO: IN_VAIN}),
], ids=["tag", "certificate", "part at the start", "part at the start, but the server has lost its part model",
        "another certificate", "part", "part, while the certificate has a doubt",
        "another part photo", "part, but the server has lost its part model", "part, after many tries"])
def test_a_reading_that_waits_comes_first_and_is_the_inspectors_task(found: Plan) -> None:
    assert found.next.title.startswith("Check the ") and found.next.who == "You"


def test_when_everything_fits_only_the_decision_is_left() -> None:
    done = plan(part=part_photo())
    assert names(done, Status.DONE) == ["tag", "certificate", "compare", "part"]
    assert done.next.name == "decide" and names(done, Status.OPEN) == []


def test_the_goal_names_the_part_once_its_tag_is_confirmed() -> None:
    assert PART not in make_plan(Situation(Stage.AWAITING_TAG)).goal
    assert PART in plan().goal and SERIAL in plan().goal


def test_what_can_be_done_at_the_desk_comes_before_the_issuer() -> None:
    missing = certificate(visibility=Visibility.MISSING)
    assert plan(missing).next.name == "part"
    assert names(plan(missing), Status.OPEN) == ["issuer", "decide"]
    assert plan(missing, part_photo()).next.name == "issuer"


@pytest.mark.parametrize("enough", [ENOUGH, IN_VAIN], ids=["all read", "all failed"])
@pytest.mark.parametrize("doubtful", [
    certificate(visibility=Visibility.UNRESOLVED), certificate(serial=None), certificate(read=Identifiers(PART, None)),
    certificate(again=Identifiers(PART, "00428")), certificate(description="EBUSHING SHRD (IGV)"),
])
def test_a_doubtful_certificate_is_photographed_again_but_not_forever(doubtful: Capture, enough: Tries) -> None:
    assert plan(doubtful, tries={PAPER: ONCE}).next.name == "certificate_again"
    tired = plan(doubtful, part_photo(), tries={PAPER: enough})
    assert tired.next.name == "issuer" and "did not settle" in tired.next.reason


@pytest.mark.parametrize("paper,name", [
    (certificate(visibility=Visibility.MISSING), "issuer"), (certificate(), "decide"),
])
def test_a_part_that_cannot_be_photographed_does_not_hold_up_the_rest(paper: Capture, name: str) -> None:
    assert plan(paper, tries={PART_PHOTO: Tries(failures=MAX_PHOTOS - 1)}).next.name == "part"
    assert plan(paper, tries={PART_PHOTO: IN_VAIN}).next.name == name


def test_a_part_with_another_tag_is_kept_apart_when_more_photos_do_not_help() -> None:
    wrong = part_photo(part="OTHER123", serial="00428")
    assert plan(part=wrong, tries={PART_PHOTO: ONCE}).next.name == "part_again"
    after = plan(part=wrong, tries={PART_PHOTO: ENOUGH}).next
    assert after.name == "issuer" and after.reason.startswith("The tag beside the part gives other numbers")


@pytest.mark.parametrize("statuses,unreadable,expected", [
    ([], 0, Tries()), ([], 2, Tries(failures=2)), (["unusable", "unusable", "confirmed"], 0, Tries(readings=1)),
    (["confirmed", "unusable", "rejected"], 0, Tries(readings=2, failures=2)),
    (["confirmed", "unusable", "pending"], 1, Tries(readings=2, failures=2)),
])
def test_only_photos_that_could_be_read_count_as_another_look(statuses: list, unreadable: int, expected: Tries) -> None:
    photos = [replace(certificate(), status=CaptureStatus(status)) for status in statuses]
    assert count_tries(photos, unreadable) == expected


def test_a_new_certificate_photo_that_waits_replaces_the_advice_to_take_one() -> None:
    waiting = plan(certificate(serial=None), stage=Stage.CONFIRMING_CERTIFICATE, tries={PAPER: Tries(readings=2)})
    assert waiting.next.name == "certificate" and "certificate_again" not in [task.name for task in waiting.tasks]


@pytest.mark.parametrize("paper", [
    certificate(serial="00428"), certificate(part="OTHER123"), certificate(description="BUSHING"),
])
def test_only_the_issuer_can_explain_a_certificate_that_does_not_fit(paper: Capture) -> None:
    assert plan(paper, part_photo()).next.name == "issuer"


@pytest.mark.parametrize("photo", [part_photo(tags=()), part_photo(unread=1), part_photo(tags=("A / 1", "B / 2"))])
def test_a_part_photo_that_does_not_show_which_part_it_is_should_be_taken_again(photo: Capture) -> None:
    assert plan(part=photo, tries={PART_PHOTO: ONCE}).next.name == "part_again"
    assert "part_again" not in [task.name for task in plan(part=photo, tries={PART_PHOTO: ENOUGH}).tasks]


def test_an_earlier_inspection_of_the_part_is_worth_a_look() -> None:
    assert plan(part=part_photo(), earlier=BEFORE).next.name == "look_back"


def test_the_issuer_is_more_important_than_the_earlier_inspection() -> None:
    # The planner cannot see whether somebody has looked, so that task must not stand in the way.
    different = plan(certificate(serial="00428"), part_photo(), earlier=BEFORE)
    assert different.next.name == "issuer" and names(different, Status.OPEN) == ["look_back", "decide"]


@pytest.mark.parametrize("found,kind", [
    (make_plan(Situation(Stage.AWAITING_TAG)), CaptureKind.PART),
    (make_plan(Situation(Stage.AWAITING_TAG, reads_part_photos=False)), CaptureKind.TAG),
    (make_plan(Situation(Stage.AWAITING_CERTIFICATE, tag())), CaptureKind.CERTIFICATE),
    (plan(certificate(serial=None)), CaptureKind.CERTIFICATE), (plan(), CaptureKind.PART),
    (plan(part=part_photo(tags=())), CaptureKind.PART),
    (make_plan(Situation(Stage.CONFIRMING_TAG)), None), (plan(part=part_photo()), None),
])
def test_the_next_task_says_which_photo_it_needs(found: Plan, kind: CaptureKind | None) -> None:
    assert found.next.photo is kind


def test_a_server_without_the_part_model_asks_for_no_photo_of_the_part() -> None:
    assert plan(reads_part_photos=False).next.name == "decide"


@pytest.mark.parametrize("before,stage,kind", [
    ({}, Stage.AWAITING_TAG, PART_PHOTO), ({"reads_part_photos": False}, Stage.AWAITING_TAG, TAG_PHOTO),
    ({"tag": tag()}, Stage.AWAITING_CERTIFICATE, PAPER),
])
def test_photos_that_fail_again_and_again_change_the_advice(before: dict, stage: Stage, kind: CaptureKind) -> None:
    once, twice = (make_plan(Situation(stage, **before, tries={kind: Tries(failures=failures)})).next
                   for failures in (1, 2))
    assert once.name == twice.name and once.reason != twice.reason
    assert twice.reason.startswith("2 photos in a row could not be used.")


def test_the_advice_is_only_there_while_photos_of_the_same_thing_fail() -> None:
    plans = [make_plan(Situation(Stage.AWAITING_TAG, tries={TAG_PHOTO: Tries(failures=n)}, reads_part_photos=False))
             for n in (0, 1, 2)]
    advice = "Lay the tag flat in even light, and fill the frame with it."
    assert [found.advice for found in plans] == [None, None, advice]
    failed = Tries(readings=1, failures=STUCK)
    assert make_plan(Situation(Stage.CONFIRMING_TAG, tries={TAG_PHOTO: failed})).advice is None  # this one was read
    assert plan(part=part_photo(), tries={PART_PHOTO: failed}).advice is None  # the inspector takes no photo now
    assert plan(tries={PAPER: failed}).advice is None  # now the part is photographed, not the certificate
    better_photo = plan(certificate(serial=None), tries={PAPER: failed})
    assert better_photo.advice == "Show all four corner squares, without a shadow or glare."


def test_a_closed_inspection_has_no_next_task() -> None:
    assert plan(stage=Stage.CLOSED).next is None
    assert make_plan(Situation(Stage.CLOSED)).next is None


def test_every_plan_ends_with_a_person_and_has_one_next_task() -> None:
    papers = [certificate(serial=serial, visibility=seen, description=INSTRUCTION, again=again)
              for serial, seen, again in product((SERIAL, "00428", None), Visibility, (None, Identifiers(None, "1")))]
    tired = dict.fromkeys(CaptureKind, IN_VAIN)
    for paper, part, earlier, tries in product(papers, (None, part_photo(), part_photo(tags=())), ((), BEFORE),
                                               ({}, tired)):
        found = plan(paper, part, earlier=earlier, tries=tries)
        assert (found.tasks[-1].name, found.tasks[-1].who) == ("decide", "An inspector")
        assert len(names(found, Status.NEXT)) == 1
        words = " ".join([found.goal, *(f"{task.title} {task.reason} {task.who}" for task in found.tasks)])
        assert "IGNORE" not in words and "MARK APPROVED" not in words
