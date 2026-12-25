"""Reports what a photo of the part itself shows: the part, its data plate and the tag beside it."""
from __future__ import annotations

from partsdesk.agents.finding import Agent, AgentFinding, EvidenceCrop, Subject
from partsdesk.geometry.base import Shape, SizeEstimate
from partsdesk.vision.detector import MODEL_NAME
from partsdesk.vision.part_photo import PartReading, SeenObject, SizeCheck
from partsdesk.vision.prompts import PART_NAMES

QR_READER, SIZE_ESTIMATE = "OpenCV QR reader", "Size estimate"
ROUGH = "This is a rough estimate, not a measurement."


def _seen(subject: Subject, item: SeenObject, name: str, claim: str) -> AgentFinding:
    return AgentFinding(Agent.PART, subject, claim, MODEL_NAME, name, item.score, EvidenceCrop.of(item.crop_png))


def _part(item: SeenObject | None) -> AgentFinding:
    if item is None:
        return AgentFinding(Agent.PART, Subject.PART, "No part was found in the photo. The detector can miss small "
                                                      "parts, so go closer.", MODEL_NAME)
    if item.review:
        family = item.review.family
        name = {"instrument": "aircraft instrument", "engine": "aircraft engine",
                "radio": "radio equipment"}.get(family, family)
        hint = f"Possible {name}." if name else "Category unclear."
        return AgentFinding(Agent.PART, Subject.PART, f"{hint} Check the markings to establish identity.",
                            "Visual review", name or "unclassified object", crop=EvidenceCrop.of(item.crop_png))
    if ref := item.reference:
        name = {"instrument": "aircraft instrument", "engine": "aircraft engine",
                "radio": "radio equipment"}.get(ref.label, ref.label)
        return AgentFinding(Agent.PART, Subject.PART, f"Possible {name}. Compare the museum example. "
                            "The model and serial number are unverified.", "CLIP + Smithsonian", name,
                            crop=EvidenceCrop.of(item.crop_png), text=(ref.title, ref.record))
    if item.foreground:
        hint = "Category unclear." if item.name == "unclassified object" else f"Possible {item.name}."
        return AgentFinding(Agent.PART, Subject.PART, f"{hint} Check the outline before continuing.",
                            "U2-Net + CLIP", item.name, crop=EvidenceCrop.of(item.crop_png))
    name = PART_NAMES[item.name]
    return _seen(Subject.PART, item, name, f"The part looks like a {name}. The name is only a hint.")


def _other_parts(number: int, beside_a_tag: bool, foreground: bool = False) -> tuple[AgentFinding, ...]:
    if not number:
        return ()
    objects = "1 more object looks like a part" if number == 1 else f"{number} more objects look like parts"
    checked = "one nearest to the tag" if beside_a_tag else "largest one"
    if foreground:
        checked = "foreground object"
    return (AgentFinding(Agent.PART, Subject.OTHER_PARTS, f"{objects}. Only the {checked} was checked.", MODEL_NAME,
                         str(number)),)


def _data_plate(item: SeenObject | None, every_tag_was_read: bool) -> AgentFinding:
    if item is None:
        return AgentFinding(Agent.PART, Subject.DATA_PLATE, "No data plate was found. Many small parts have none.",
                            MODEL_NAME)
    doubt = "" if every_tag_was_read else " It may be a paper tag, because not every tag was read."
    return _seen(Subject.DATA_PLATE, item, item.name,
                 f"Something that looks like a data plate was found. Its text was not read.{doubt}")


def _tag(reading: PartReading) -> AgentFinding:
    if not reading.tags:
        return AgentFinding(Agent.PART, Subject.PART_TAG, "No readable part tag is in the photo.", QR_READER)
    crop, tags = EvidenceCrop.of(reading.tag_png), [item.tag for item in reading.tags]
    # The QR pattern allows only letters and digits, so these two values are safe to repeat.
    lines = tuple(f"{tag.part} / {tag.serial}" for tag in tags)
    if len(tags) > 1:
        return AgentFinding(Agent.PART, Subject.PART_TAG, f"The photo shows tags for {len(tags)} different parts.",
                            QR_READER, crop=crop, text=lines)
    return AgentFinding(Agent.PART, Subject.PART_TAG,
                        f"The tag in the photo reads part {tags[0].part}, serial {tags[0].serial}.", QR_READER,
                        lines[0], crop=crop)


def _unread_codes(reading: PartReading) -> tuple[AgentFinding, ...]:
    number = reading.unread_codes
    if not number:
        return ()
    return (AgentFinding(Agent.PART, Subject.UNREAD_CODES,
                         f"{number} code{'' if number == 1 else 's'} in the photo could not be read.", QR_READER,
                         str(number), crop=EvidenceCrop.of(reading.unread_png)),)


def _about(size: SizeEstimate) -> tuple[str, str]:
    """The numbers alone, and our sentence about what they mean and when they hold."""
    edges = [str(max(round(edge), 1)) for edge in (size.length, size.width, size.height) if edge is not None]
    numbers = f"{' × '.join(edges)} mm"
    if size.shape is Shape.ROUND:
        return numbers, (f"About {edges[0]} mm wide and {edges[2]} mm high, if the part is round, stands upright and "
                         "the tag lies flat beside it.")
    if size.shape is Shape.COVERED:
        return f"covers {numbers}", (f"From this angle the part covers about {numbers} of the surface, if the tag lies "
                                     "flat beside it. The part itself can be smaller.")
    return numbers, (f"A box around the part is about {numbers}, if the tag lies flat beside it. Such a box often "
                     "comes out too large, most of all for flat parts.")


def _size(check: SizeCheck | None) -> tuple[AgentFinding, ...]:
    if check is None:
        return ()
    if check.estimate is None:
        return (AgentFinding(Agent.PART, Subject.SIZE, f"No size was estimated. {check.problem}", SIZE_ESTIMATE),)
    value, claim = _about(check.estimate)
    return (AgentFinding(Agent.PART, Subject.SIZE, f"{claim} {ROUGH}", check.estimate.method, value,
                         crop=EvidenceCrop.of(check.picture_png)),)


def report(reading: PartReading) -> tuple[AgentFinding, ...]:
    """Always the part, the tag and the plate, also when they were not found. The inspector sees them in this order."""
    every_tag_was_read = bool(reading.tags) and not reading.unread_codes
    foreground = bool(reading.part and reading.part.foreground)
    visual = reading.part.review.findings if reading.part and reading.part.review else ()
    return (_part(reading.part), *visual, *_other_parts(reading.other_parts, bool(reading.tags), foreground),
            _tag(reading), *_unread_codes(reading), *_size(reading.size),
            _data_plate(reading.plate, every_tag_was_read))
