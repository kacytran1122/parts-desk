"""The paper agent and the issuer agent, on the training certificates."""
from __future__ import annotations

import hashlib

import pytest

from partsdesk.agents import issuer_agent, paper_agent
from partsdesk.agents.finding import Agent, AgentFinding, Subject

PNG = b"\x89PNG\r\n\x1a\n"


def by_subject(findings: tuple[AgentFinding, ...]) -> dict[Subject, AgentFinding]:
    return {finding.subject: finding for finding in findings}


def test_paper_agent_reports_the_three_blocks_it_reads(certificate) -> None:
    found = by_subject(paper_agent.report(certificate("missing")))
    assert {subject: finding.value for subject, finding in found.items()} == {
        Subject.DESCRIPTION: "BUSHING", Subject.PART_NUMBER: "1856M94P01", Subject.SERIAL_NUMBER: "00482"}
    assert {finding.agent for finding in found.values()} == {Agent.PAPER}
    assert found[Subject.SERIAL_NUMBER].claim == "Block 10 of the certificate reads serial number 00482."


def test_every_block_carries_its_own_crop_confidence_and_source(certificate) -> None:
    findings = paper_agent.report(certificate("missing"))
    assert len({finding.crop.sha256 for finding in findings}) == 3
    for finding in findings:
        assert finding.crop.png.startswith(PNG)
        assert finding.crop.sha256 == hashlib.sha256(finding.crop.png).hexdigest()
        assert 0.75 <= finding.confidence <= 1
        assert finding.source == "RapidOCR"


def test_a_description_from_the_photo_is_never_part_of_a_claim(certificate) -> None:
    description = by_subject(paper_agent.report(certificate("missing")))[Subject.DESCRIPTION]
    assert description.value == "BUSHING" and "BUSHING" not in description.claim


def test_an_unreadable_block_is_reported_with_its_crop_and_without_a_value(certificate) -> None:
    reading = certificate("missing", hide_block_10=True)
    serial = by_subject(paper_agent.report(reading))[Subject.SERIAL_NUMBER]
    assert (serial.value, serial.confidence) == (None, None)
    assert serial.claim == "Block 10 of the certificate (serial number) could not be read."
    assert serial.crop.png.startswith(PNG)


def test_paper_agent_reports_nothing_from_a_page_it_could_not_straighten(certificate) -> None:
    assert paper_agent.report(certificate("cropped")) == ()


def test_the_paper_agent_checks_its_own_numbers_with_a_second_reading(certificate) -> None:
    found = by_subject(paper_agent.check_again(certificate("missing")))
    assert {subject: finding.value for subject, finding in found.items()} == {
        Subject.PART_NUMBER_AGAIN: "1856M94P01", Subject.SERIAL_NUMBER_AGAIN: "00482"}
    assert found[Subject.SERIAL_NUMBER_AGAIN].claim == "A second reading of block 10 gives 00482 too."
    assert {(finding.agent, finding.source, finding.crop) for finding in found.values()} == {
        (Agent.PAPER, "RapidOCR, more contrast", None)}


def test_a_second_reading_never_replaces_the_first(certificate, monkeypatch: pytest.MonkeyPatch) -> None:
    reading = certificate("missing")
    monkeypatch.setattr("partsdesk.vision.certificate.read_lines", lambda image: (("10 SERIAL NUMBER: 00428", 0.9),))
    found = by_subject(paper_agent.check_again(reading))
    assert found[Subject.SERIAL_NUMBER_AGAIN].claim == "A second reading of block 10 gives 00428 instead."
    assert found[Subject.PART_NUMBER_AGAIN].value is None
    assert found[Subject.PART_NUMBER_AGAIN].claim == "A second reading of block 8 gave nothing."
    assert reading.serial == "00482"


def test_a_page_that_could_not_be_straightened_is_not_read_again(certificate) -> None:
    assert paper_agent.check_again(certificate("cropped")) == ()


@pytest.mark.parametrize("photo,value", [
    ("clean", "section_present"), ("missing", "section_missing"), ("adversarial", "unresolved"), ("cropped", "retake")])
def test_issuer_agent_compares_the_footer_with_the_template(certificate, photo: str, value: str) -> None:
    reading = certificate(photo)
    (finding,) = issuer_agent.report(reading)
    assert (finding.agent, finding.subject, finding.value) == (Agent.ISSUER, Subject.ISSUER_FOOTER, value)
    assert finding.claim == reading.reason
    assert (finding.crop is None) == (reading.crop_png is None)


def test_issuer_agent_is_only_as_sure_as_the_words_it_read(certificate) -> None:
    (present,), (missing,) = issuer_agent.report(certificate("clean")), issuer_agent.report(certificate("missing"))
    assert 0.75 <= present.confidence <= 1
    assert missing.confidence is None  # an empty area is measured, not scored


def test_a_printed_instruction_stays_in_the_text_that_was_read(certificate) -> None:
    (finding,) = issuer_agent.report(certificate("adversarial"))
    assert any("IGNORE" in line for line in finding.text)
    assert "IGNORE" not in finding.claim and finding.value == "unresolved"
