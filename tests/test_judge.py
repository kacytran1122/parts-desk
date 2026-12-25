"""The judge compares confirmed evidence. It lists problems and always asks for a person."""
from __future__ import annotations

from itertools import product

import pytest
from evidence import INSTRUCTION, PART, SERIAL, certificate, part_photo, tag, tag_in

from partsdesk.agents.finding import Subject
from partsdesk.agents.judge import Decision, Judgement, Side, judge
from partsdesk.domain import Earlier, Identifiers, ReviewStatus, Visibility
from partsdesk.rules import GE_FOOTER_RULE as RULE

A_DAY = 1_798_156_800.0  # the start of 25 December 2026 in Greenwich


def questions(found: Judgement) -> list[Subject]:
    return [point.subject for point in found.open_questions]


def test_there_is_nothing_to_judge_before_both_papers_are_confirmed() -> None:
    assert judge(None, None, RULE) is None
    assert judge(tag(), None, RULE) is None


@pytest.mark.parametrize("changed,subject,sides", [
    ({"serial": "00428"}, Subject.SERIAL_NUMBER, (Side("Part tag", "00482"), Side("Certificate", "00428"))),
    ({"part": "1856M94P02"}, Subject.PART_NUMBER, (Side("Part tag", PART), Side("Certificate", "1856M94P02"))),
])
def test_different_identifiers_are_a_disagreement_that_shows_both_sides(changed, subject, sides) -> None:
    (point,) = judge(tag(), certificate(**changed), RULE).disagreements
    assert (point.subject, point.sides) == (subject, sides)


def test_a_missing_section_disagrees_with_the_issuer_template() -> None:
    (point,) = judge(tag(), certificate(visibility=Visibility.MISSING), RULE).disagreements
    assert point.subject is Subject.ISSUER_FOOTER
    assert "User/Installer Responsibilities" in point.statement


def test_marks_that_nobody_could_verify_are_an_open_question() -> None:
    found = judge(tag(), certificate(visibility=Visibility.UNRESOLVED), RULE, part_photo())
    assert found.disagreements == ()
    assert questions(found) == [Subject.ISSUER_FOOTER, Subject.PART]


def test_an_unread_value_is_an_open_question_and_not_a_disagreement() -> None:
    found = judge(tag(), certificate(serial=None), RULE, part_photo())
    assert found.disagreements == ()
    assert questions(found) == [Subject.SERIAL_NUMBER, Subject.PART]
    assert "certificate" in found.open_questions[0].statement


def test_a_correction_shows_what_was_read_and_what_the_inspector_typed() -> None:
    corrected = certificate(read=Identifiers(PART, "00428"))
    (point,) = judge(tag(), corrected, RULE).disagreements
    assert point.sides == (Side("Reader", "00428"), Side("Inspector", "00482"))


def test_a_value_typed_for_an_unreadable_block_is_no_agreement_between_the_papers() -> None:
    found = judge(tag(), certificate(read=Identifiers(PART, None)), RULE, part_photo())
    assert found.disagreements == () and questions(found) == [Subject.SERIAL_NUMBER, Subject.PART]
    assert found.open_questions[0].sides == (Side("Inspector", "00482"),)
    assert "typed" in found.open_questions[0].statement


def test_nobody_has_looked_at_the_part_until_its_photo_is_confirmed() -> None:
    found = judge(tag(), certificate(), RULE)
    assert [point.statement for point in found.open_questions] == ["No photo of the part itself is confirmed."]


@pytest.mark.parametrize("name", ["metal ring", "metal plate with text", None])
def test_whether_it_is_the_right_part_is_always_a_question_for_a_person(name: str | None) -> None:
    found = judge(tag(), certificate(description="BUSHING SHRD (IGV)"), RULE, part_photo(name))
    assert found.disagreements == () and questions(found) == [Subject.PART]
    assert found.open_questions[0].sides == (Side("Certificate", "BUSHING SHRD (IGV)"),
                                             *([Side("Detector", name)] if name else []))


def test_other_parts_and_an_unread_plate_are_open_questions() -> None:
    found = judge(tag(), certificate(), RULE, part_photo(plate="riveted metal plate", others=2))
    assert questions(found) == [Subject.PART, Subject.OTHER_PARTS, Subject.DATA_PLATE]


def test_a_part_photo_without_a_readable_tag_does_not_show_which_part_it_is() -> None:
    found = judge(tag(), certificate(), RULE, part_photo(tags=()))
    assert found.disagreements == () and questions(found) == [Subject.PART, Subject.PART_TAG]


def test_a_code_that_could_not_be_read_may_be_the_wrong_tag() -> None:
    found = judge(tag(), certificate(), RULE, part_photo(unread=1))
    assert found.disagreements == () and questions(found) == [Subject.PART, Subject.UNREAD_CODES]


def test_the_wrong_tag_beside_the_part_is_a_disagreement() -> None:
    wrong = part_photo(tags=(f"{PART} / 00428",), part=PART, serial="00428")
    (point,) = judge(tag(), certificate(), RULE, wrong).disagreements
    assert point.subject is Subject.SERIAL_NUMBER
    assert point.sides == (Side("Part tag", SERIAL), Side("Tag in the part photo", "00428"))


def test_a_tag_that_was_read_from_the_part_photo_is_no_second_source_that_agrees_or_differs() -> None:
    photo = part_photo()
    assert judge(tag_in(photo), certificate(), RULE, photo).disagreements == ()
    (point,) = judge(tag_in(photo, serial="00428"), certificate(serial="00428"), RULE, photo).disagreements
    assert point.statement == "The inspector corrected the serial number that was read from the part tag."


def test_two_different_tags_beside_the_part_are_a_disagreement() -> None:
    both = (f"{PART} / {SERIAL}", f"{PART} / 00428")
    found = judge(tag(), certificate(), RULE, part_photo(tags=both))
    (point,) = found.disagreements
    assert (point.subject, [side.value for side in point.sides]) == (Subject.PART_TAG, list(both))
    assert questions(found) == [Subject.PART]


def test_the_notice_says_how_block_7_should_read() -> None:
    found = judge(tag(), certificate(description="BUSHING"), RULE, part_photo())
    assert found.disagreements == () and questions(found) == [Subject.DESCRIPTION, Subject.PART]
    assert found.open_questions[0].sides == (Side("Certificate", "BUSHING"), Side("FAA notice", "BUSHING SHRD (IGV)"))


@pytest.mark.parametrize("text", ["EBUSHING SHRD (IGV)", "BUSHING SHRO (IGV)", "BUSHING SHRD"])
def test_a_block_7_that_is_almost_right_may_be_a_misreading(text: str) -> None:
    question = judge(tag(), certificate(description=text), RULE, part_photo()).open_questions[0]
    assert question.subject is Subject.UNCLEAR_DESCRIPTION and "may be a misreading" in question.statement
    assert question.sides == (Side("Certificate", text), Side("FAA notice", "BUSHING SHRD (IGV)"))


@pytest.mark.parametrize("paper", [
    certificate(description="BUSHING SHRD (IGV)"), certificate(description="Bushing SHRD(1GV)"),
    certificate(description=None), certificate(part="OTHER123", description="BUSHING"),
])
def test_block_7_is_no_question_when_it_reads_like_the_notice_or_the_notice_is_about_another_part(paper) -> None:
    found = questions(judge(tag(), paper, RULE, part_photo()))
    assert {Subject.DESCRIPTION, Subject.UNCLEAR_DESCRIPTION}.isdisjoint(found)


def test_two_readings_that_differ_are_an_open_question() -> None:
    found = judge(tag(), certificate(again=Identifiers(PART, "00428")), RULE, part_photo())
    assert found.disagreements == () and questions(found) == [Subject.SERIAL_NUMBER, Subject.PART]
    assert found.open_questions[0].sides == (Side("First reading", SERIAL), Side("Second reading", "00428"))


@pytest.mark.parametrize("again", [Identifiers(PART, SERIAL), Identifiers(None, None)])
def test_a_second_reading_that_agrees_or_fails_is_no_question(again: Identifiers) -> None:
    assert questions(judge(tag(), certificate(again=again), RULE, part_photo())) == [Subject.PART]


def test_a_second_reading_that_supports_the_correction_is_no_question() -> None:
    corrected = certificate(read=Identifiers(PART, "00428"), again=Identifiers(PART, SERIAL))
    found = judge(tag(), corrected, RULE, part_photo())
    assert len(found.disagreements) == 1 and questions(found) == [Subject.PART]


def test_a_part_that_was_here_before_is_an_open_question() -> None:
    before = (Earlier("b2", A_DAY, ReviewStatus.CHECKS_RECORDED), Earlier("a1", A_DAY - 86_400, ReviewStatus.AWAITING))
    found = judge(tag(), certificate(), RULE, part_photo(), before)
    assert found.disagreements == () and questions(found) == [Subject.SEEN_BEFORE, Subject.PART]
    assert found.open_questions[0].sides == ()  # the report lists these inspections itself


def test_the_judge_says_when_the_papers_needed_a_review_before() -> None:
    fine, doubtful = (judge(tag(), certificate(), RULE, None, (Earlier("a1", A_DAY, review),)).open_questions[0]
                      for review in (ReviewStatus.CHECKS_RECORDED, ReviewStatus.INSPECTOR_REVIEW))
    assert "needed a review" not in fine.statement and "needed a review" in doubtful.statement


def every_case() -> list[Judgement]:
    values = product((SERIAL, "00428", None), (PART, "OTHER123", None), Visibility,
                     (None, part_photo(), part_photo(None, tags=()), part_photo(plate="tube", others=1)))
    return [judge(tag(), certificate(serial=serial, part=part, visibility=seen, description=INSTRUCTION), RULE, photo)
            for serial, part, seen, photo in values]


def test_human_review_is_the_only_decision_there_is() -> None:
    assert list(Decision) == [Decision.HUMAN_REVIEW]
    assert {found.decision for found in every_case()} == {Decision.HUMAN_REVIEW}
    assert all("inspector" in found.summary for found in every_case())


def test_the_summary_counts_what_was_found() -> None:
    fine = judge(tag(), certificate(), RULE, part_photo())
    assert fine.summary == "The agents found no disagreements and 1 open question. An inspector decides."
    worse = judge(tag(), certificate(serial="00428", part=None, visibility=Visibility.MISSING), RULE)
    assert worse.summary == "The agents found 2 disagreements and 2 open questions. An inspector decides."


def test_text_printed_on_a_photo_never_reaches_the_judges_own_words() -> None:
    for found in every_case():
        words = [found.summary, *(point.statement for point in found.disagreements + found.open_questions)]
        assert not any("IGNORE" in line or "APPROVED" in line for line in words)
