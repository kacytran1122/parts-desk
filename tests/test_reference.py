from pathlib import Path

import numpy as np

from partsdesk.agents.part_agent import _part
from partsdesk.vision import reference
from partsdesk.vision.part_photo import SeenObject


def test_search_abstains_or_returns_an_example_without_identifiers():
    index = reference.ReferenceIndex(Path(reference.__file__).with_name("reference.npz"))
    assert len(index.records) == len(index.views) == len(index.details)
    assert all(record.startswith("https://n2t.net/ark:/65665/") for record in index.records)
    assert index.search(index.views[0] * 0, index.details[0]) is None
    match = index.search(index.views[0], index.details[0])
    assert match is not None and match.record == index.records[0]
    finding = _part(SeenObject("metal disc", None, (), b"photo", reference=match))
    assert finding.text == (match.title, match.record)
    assert finding.source == "CLIP + Smithsonian" and finding.confidence is None


def test_many_views_of_one_object_cannot_outvote_a_conflicting_category():
    index = reference.ReferenceIndex(Path(reference.__file__).with_name("reference.npz"))
    index.records = ["one", "one", "one", "two", "three", "four"]
    index.labels = ["instrument"] * 3 + ["engine"] * 3
    scores = np.array([.92, .92, .92, .919, .917, .916])
    assert index.choose(scores, scores) is None
    assert index.choose(scores, scores * 0) is None
