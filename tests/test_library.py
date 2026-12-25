"""The library finds the official source that belongs to one of our own sentences."""
from __future__ import annotations

from urllib.parse import urlsplit

import pytest
from evidence import INSTRUCTION, certificate, part_photo, tag

from partsdesk.agents.finding import Subject
from partsdesk.agents.judge import Point, judge
from partsdesk.domain import Earlier, Identifiers, ReviewStatus, Visibility
from partsdesk.memory.library import PASSAGES, find
from partsdesk.rules import FAA_NOTICE_URL, GE_FOOTER_RULE

OFFICIAL = {"www.ecfr.gov", "www.faa.gov", "www.easa.europa.eu"}
SOURCE_OF = {
    Subject.SERIAL_NUMBER: "serial-number", Subject.PART_NUMBER: "part-number", Subject.SEEN_BEFORE: "serial-number",
    Subject.ISSUER_FOOTER: "missing-section", Subject.DESCRIPTION: "short-description",
    Subject.UNCLEAR_DESCRIPTION: "short-description", Subject.DATA_PLATE: "data-plate",
}
# There is no official sentence in the library about these, and a wrong source would be worse than none.
WITHOUT_SOURCE = {Subject.OTHER_PARTS, Subject.UNREAD_CODES, Subject.PART_TAG}


def every_point() -> list[Point]:
    """Each kind of sentence that the judge can say."""
    unread, other = Identifiers(None, None), Identifiers("OTHER123", "00428")
    before = (Earlier("a1", 1.0, ReviewStatus.CHECKS_RECORDED),)
    reviewed = (Earlier("a1", 1.0, ReviewStatus.INSPECTOR_REVIEW),)
    cases = [
        judge(tag(), certificate(part="OTHER123", serial="00428"), GE_FOOTER_RULE, None, before),
        judge(tag(read=other), certificate(read=other, visibility=Visibility.MISSING), GE_FOOTER_RULE, None, reviewed),
        judge(tag(), certificate(read=unread, visibility=Visibility.UNRESOLVED), GE_FOOTER_RULE, part_photo()),
        judge(tag(), certificate(part=None, serial=None), GE_FOOTER_RULE, part_photo(tags=("A / 1", "B / 2"))),
        judge(tag(), certificate(again=other, description="BUSHING"), GE_FOOTER_RULE,
              part_photo(plate="metal plate", others=2, unread=1, tags=())),
        judge(tag(), certificate(description="BUSHING SHRO (IGV)"), GE_FOOTER_RULE,
              part_photo(part="OTHER123", serial="00428")),
    ]
    return [point for case in cases for point in (*case.disagreements, *case.open_questions)]


@pytest.mark.parametrize("subject,source", SOURCE_OF.items())
def test_every_sentence_of_the_judge_finds_its_own_source(subject: Subject, source: str) -> None:
    sentences = {point.statement for point in every_point() if point.subject is subject}
    assert sentences
    assert {sentence: find(sentence).id for sentence in sentences} == dict.fromkeys(sentences, source)


def test_a_sentence_that_no_source_is_about_gets_none() -> None:
    points = [point for point in every_point() if point.subject in WITHOUT_SOURCE]
    assert {point.subject for point in points} == WITHOUT_SOURCE
    assert [point.statement for point in points if find(point.statement)] == []


def test_the_question_about_the_part_finds_what_is_known_about_block_7() -> None:
    sources = {point.statement: find(point.statement) for point in every_point() if point.subject is Subject.PART}
    assert {sentence: source and source.id for sentence, source in sources.items()} == {
        "Check by eye that the part is what block 7 of the certificate describes.": "short-description",
        "No photo of the part itself is confirmed.": None,
    }


@pytest.mark.parametrize("nothing", ["", "???", "the and of", INSTRUCTION])
def test_words_that_are_not_in_the_library_find_nothing(nothing: str) -> None:
    assert find(nothing) is None


def test_every_passage_names_an_official_page() -> None:
    assert len({passage.id for passage in PASSAGES}) == len(PASSAGES)
    for passage in PASSAGES:
        address = urlsplit(passage.url)
        assert address.scheme == "https" and address.hostname in OFFICIAL
        assert passage.title and passage.text.endswith(".") and passage.source


def test_only_what_could_be_confirmed_is_quoted_from_the_notice() -> None:
    """The rule says that the falsified forms lacked a section. No search confirmed it, so the form explains it."""
    about_the_notice = [passage for passage in PASSAGES if "notice" in passage.source]
    assert [(passage.id, passage.url) for passage in about_the_notice] == [("short-description", FAA_NOTICE_URL)]
    assert find("The issuer's template has a User/Installer Responsibilities section.").source == "FAA Form 8130-3"
