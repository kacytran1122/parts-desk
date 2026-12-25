"""What the reader got wrong before, and where the inspector should look closely now."""
from __future__ import annotations

from dataclasses import replace

import pytest
from evidence import PART, SERIAL, certificate, tag

from partsdesk.agents.finding import Subject
from partsdesk.agents.reflection import Hint, reflect
from partsdesk.domain import Capture, CaptureStatus, Identifiers
from partsdesk.memory.lessons import Lesson, learn

SAME = Identifiers(PART, SERIAL)


def waiting(paper: Capture) -> Capture:
    """A reading that the inspector has not confirmed yet."""
    return replace(paper, status=CaptureStatus.PENDING, confirmed=None, confirmed_at=None)


def test_a_correction_becomes_a_lesson() -> None:
    assert learn([("00008", "00002")]) == (Lesson("8", "2", 1),)


def test_right_readings_teach_nothing() -> None:
    assert learn([(SERIAL, SERIAL), (PART, PART)]) == ()


def test_a_value_of_another_length_cannot_be_compared_letter_by_letter() -> None:
    assert learn([("0048", "00482")]) == ()


def test_the_most_frequent_mistake_comes_first() -> None:
    assert learn([("5", "S"), ("8", "B"), ("8", "B")]) == (Lesson("8", "B", 2), Lesson("5", "S", 1))


def test_a_lesson_is_forgotten_after_enough_right_readings() -> None:
    mistake, right = ("2", "8"), ("22222", "22222")
    assert learn([mistake, *[right] * 3]) == (Lesson("2", "8", 1),)
    assert learn([mistake, *[right] * 4]) == ()


def test_two_equal_readings_and_no_lesson_give_no_hint() -> None:
    assert reflect(waiting(certificate(again=SAME)), ()) == ()


def test_a_second_reading_that_differs_is_shown_before_the_inspector_confirms() -> None:
    (hint,) = reflect(waiting(certificate(again=Identifiers(PART, "00428"))), ())
    assert hint == Hint(Subject.SERIAL_NUMBER, "A second reading gave 00428. Compare every character with the paper.")


def test_a_number_that_only_the_second_reading_could_read_is_offered_and_not_filled_in() -> None:
    paper = waiting(certificate(serial=None, again=SAME))
    (hint,) = reflect(paper, ())
    assert hint.subject is Subject.SERIAL_NUMBER and SERIAL in hint.text and "type it" in hint.text
    assert paper.raw.serial is None


def test_a_number_that_a_second_reading_cannot_confirm_needs_a_closer_look() -> None:
    (hint,) = reflect(waiting(certificate(again=Identifiers(None, SERIAL))), ())
    assert hint.subject is Subject.PART_NUMBER and "could not confirm" in hint.text


def test_a_number_that_neither_reading_could_read_needs_no_hint() -> None:
    assert reflect(waiting(certificate(serial=None, again=Identifiers(PART, None))), ()) == ()


def test_an_earlier_correction_points_at_the_character() -> None:
    (hint,) = reflect(waiting(certificate(again=SAME)), (Lesson("2", "8", 1), Lesson("7", "1", 4)))
    assert hint.subject is Subject.SERIAL_NUMBER
    assert hint.text == "Inspectors have corrected 2 to 8 before. Look closely at each 2."


def test_all_the_corrections_that_fit_a_number_are_one_sentence() -> None:
    past = (Lesson("8", "2", 3), Lesson("0", "O", 2), Lesson("8", "B", 1))
    hints = {hint.subject: hint.text for hint in reflect(waiting(certificate(again=SAME)), past)}
    assert hints[Subject.SERIAL_NUMBER] == ("Inspectors have corrected 8 to 2, 0 to O and 8 to B before. "
                                            "Look closely at each 8 and 0.")
    assert len(hints) == 2  # one for the part number, too


@pytest.mark.parametrize("paper", [tag(), certificate(again=Identifiers(PART, "00428"))])
def test_only_a_certificate_that_waits_gets_hints(paper: Capture) -> None:
    lessons = (Lesson("8", "2", 9),)
    assert reflect(None, lessons) == ()
    assert reflect(waiting(tag()), lessons) == ()  # a QR code is not read letter by letter
    assert reflect(paper, lessons) == ()  # confirmed already
