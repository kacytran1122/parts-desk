"""Reports what a photo of the part itself shows: the part, its data plate and the tag beside it."""
from __future__ import annotations

from partsdesk.agents.finding import Agent, AgentFinding, EvidenceCrop, Subject
from partsdesk.vision.detector import MODEL_NAME
from partsdesk.vision.part_photo import PartReading, SeenObject

QR_READER = "OpenCV QR reader"


def _seen(subject: Subject, item: SeenObject, claim: str) -> AgentFinding:
    return AgentFinding(Agent.PART, subject, claim, MODEL_NAME, item.name, item.score, EvidenceCrop.of(item.crop_png))


def _part(item: SeenObject | None) -> AgentFinding:
    if item is None:
        return AgentFinding(Agent.PART, Subject.PART, "No part was found in the photo. The detector can miss small or "
                                                      "wrapped parts.", MODEL_NAME)
    return _seen(Subject.PART, item, f"The clearest part in the photo looks like a {item.name}. "
                                     "The name is only a hint.")


def _other_parts(number: int) -> tuple[AgentFinding, ...]:
    if not number:
        return ()
    objects = "1 more object looks like a part" if number == 1 else f"{number} more objects look like parts"
    return (AgentFinding(Agent.PART, Subject.OTHER_PARTS, f"{objects}. Only the clearest one was checked.", MODEL_NAME,
                         str(number)),)


def _data_plate(item: SeenObject | None) -> AgentFinding:
    if item is None:
        return AgentFinding(Agent.PART, Subject.DATA_PLATE, "No data plate was found. Many small parts have none.",
                            MODEL_NAME)
    return _seen(Subject.DATA_PLATE, item, "Something that looks like a data plate was found. Its text was not read.")


def _tag(reading: PartReading) -> AgentFinding:
    crop = EvidenceCrop.of(reading.tag_png) if reading.tag_png else None
    # The QR pattern allows only letters and digits, so these two values are safe to repeat.
    tags = sorted({(item.tag.part, item.tag.serial) for item in reading.tags})
    if not tags:
        return AgentFinding(Agent.PART, Subject.PART_TAG, "No readable part tag is in the photo.", QR_READER)
    if len(tags) > 1:
        return AgentFinding(Agent.PART, Subject.PART_TAG, "The photo shows tags for different parts.", QR_READER,
                            crop=crop, text=tuple(f"{part} / {serial}" for part, serial in tags))
    ((part, serial),) = tags
    return AgentFinding(Agent.PART, Subject.PART_TAG, f"The tag in the photo reads part {part}, serial {serial}.",
                        QR_READER, f"{part} / {serial}", crop=crop)


def report(reading: PartReading) -> tuple[AgentFinding, ...]:
    """Always the part, its plate and the tag, also when they were not found."""
    return _part(reading.part), *_other_parts(reading.other_parts), _data_plate(reading.plate), _tag(reading)
