import json
from pathlib import Path

import numpy as np

from partsdesk.agents import part_agent, visual
from partsdesk.agents.examiner import Examiner
from partsdesk.agents.finding import Agent, Subject
from partsdesk.domain import CaptureKind
from partsdesk.vision.part_photo import PartReading, SeenObject

ROOT = Path(part_agent.__file__).parents[1] / "vision"


def test_catalog_has_cited_separate_views():
    planner = visual.VisualPlanner(ROOT)
    records = json.loads((ROOT / "catalog.json").read_text())["entries"]
    assert set(planner.gallery.records) == set(records)
    assert all(url.startswith(("https://n2t.net/ark:/65665/", "https://baspartsales.com/products/",
                               "https://safeskiesparts.com/products/", "https://www.globalparts.com/products/"))
               for url in records)
    assert np.allclose(np.linalg.norm(planner.gallery.views, axis=1), 1, atol=.002)
    vector = planner.gallery.views[0]
    review = planner.review(vector, vector)
    assert {f.agent for f in review.findings} >= {Agent.FAMILY, Agent.GALLERY, Agent.VISUAL_REVIEW}
    empty = planner.review(vector * 0, vector * 0)
    assert not empty.family and not any(f.subject == Subject.EXAMPLE for f in empty.findings)


def test_vote_conflict_retries_and_does_not_disclose_unrelated_specs():
    planner = visual.VisualPlanner(ROOT)
    planner.classifier.predict = lambda *_: visual.Vote("valve", .12, .01)
    planner.gallery.search = lambda _: (visual.Vote("radio", .8, 3), {"radio": (.8, "missing")})
    review = planner.review(np.ones(512), np.ones(512))
    assert review.family is None
    assert [f.subject for f in review.findings] == [
        Subject.FAMILY, Subject.NEIGHBORS, Subject.DETAIL, Subject.VISUAL_REVIEW]
    assert "closer" in review.findings[-1].claim


def test_source_fields_never_supply_part_number_or_serial():
    record = "https://baspartsales.com/products/example"
    catalog = visual.CatalogAgent({record: {"title": "Example motor", "fields": {"Listed P/N": "XYZ123",
                                                                              "Voltage": "24V"}}})
    review = visual.Review("motor", (catalog.lookup(record),))
    photo = SeenObject("shape", None, (), b"pixels", review=review)
    reading = PartReading(photo, 0, None, (), None, 0, None)
    exam = Examiner(None, None, lambda *_: reading).examine(CaptureKind.PART, b"photo")
    assert exam.identifiers.part is None and exam.identifiers.serial is None
    assert exam.findings[0].value == "motor"
    assert exam.findings[1].text == (record, "Listed P/N\tXYZ123", "Voltage\t24V")


def test_one_object_does_not_get_multiple_votes():
    model = {"views": np.array([[1.0]] * 5 + [[.97], [.96]]),
             "classes": np.array(["instrument", "radio"]), "targets": np.array([0] * 5 + [1, 1])}
    gallery = visual.GalleryAgent(model, ["one"] * 5 + ["two", "three"])
    vote, _ = gallery.search(np.ones(1))
    assert vote.family == "radio" and vote.margin == 2


def test_attribution_only_for_the_original_file(monkeypatch):
    import hashlib

    from partsdesk.agents import provenance

    record = {"title": "Gauge", "record": "https://example.org/gauge", "fields": {"Diameter": "82 mm"}}
    monkeypatch.setattr(provenance, "_sources", lambda: {hashlib.sha256(b"original").hexdigest(): record})
    assert not provenance.attribute(b"different")
    finding, = provenance.attribute(b"original")
    assert finding.subject == Subject.PHOTO_SOURCE and finding.value == "Gauge"
    assert finding.text == (record["record"], "Diameter\t82 mm")


def test_distant_photo_cannot_become_a_part_from_the_classifier_alone():
    planner = visual.VisualPlanner(ROOT)
    planner.classifier.predict = lambda *_: visual.Vote("motor", .78, .35)
    empty = np.zeros(512)
    assert not planner.review(empty, empty).family


def test_mechanical_expert_uses_matching_classes_and_handles_neutral_features():
    planner = visual.VisualPlanner(ROOT)
    model = planner.classifier
    assert set(model.classes) >= set(planner.gallery.labels)
    assert model.output.shape == (len(model.classes) + model.focus.sum() + 1, model.hidden.shape[0])
    assert {"valve", "pump", "generator", "magneto", "actuator", "wheel"} <= set(np.array(model.classes)[model.focus])
    for vector in (model.center, *planner.gallery.views[::500]):
        vote = model.predict(vector, vector)
        assert vote.family in model.classes
        assert 0 <= vote.margin <= vote.strength <= 1
        assert model.predict(vector, vector) == vote


def test_expert_reranks_only_when_it_recognizes_a_mechanical_family():
    model = visual.FamilyAgent(ROOT / "mechanical.npz")
    model.output[:] = 0
    model.offset[:] = 0
    model.offset[model.classes.index("instrument")] = 2
    model.offset[len(model.classes)] = 8
    assert model.predict(model.center, model.center).family == np.array(model.classes)[model.focus][0]
    model.offset[-1] = 10
    assert model.predict(model.center, model.center).family == "instrument"


def test_tuned_encoder_runs_on_patch_tokens():
    encoder = visual.TunedEncoder(ROOT)
    vote = encoder.predict(np.zeros((1, 50, 768), dtype=np.float32))
    assert vote.family in encoder.classes
    assert 0 <= vote.margin <= vote.strength <= 1


def test_encoder_override_requires_in_domain_evidence():
    planner = visual.VisualPlanner(ROOT)
    planner.classifier.predict = lambda *_: visual.Vote("motor", .8, .6)
    planner.encoder.predict = lambda _: visual.Vote("valve", .92, .85)
    scene = np.zeros(512)
    tokens = np.zeros((1, 50, 768))
    assert planner.review(scene, scene, tokens).family is None
    planner.gallery.search = lambda _: (visual.Vote("motor", .8, 3), {"motor": (.8, "unused")})
    review = planner.review(scene, scene, tokens)
    assert review.family == "valve"
    assert review.findings[0].source == "Three-block CLIP encoder"
    assert "disagree" in review.findings[-1].claim
    assert not any(f.subject == Subject.EXAMPLE for f in review.findings)
