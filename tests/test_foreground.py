import numpy as np

from partsdesk.vision.foreground import _edge, _family


def test_reject_empty_and_background_but_scale_main_contour():
    mask = np.zeros((100, 100))
    assert _edge(mask, 200, 300) is None
    assert _edge(mask + 1, 200, 300) is None
    mask[10:60, 20:80] = 1
    mask[:5, :5] = 1
    edge = _edge(mask, 200, 300)
    assert edge.min(axis=0).tolist() == [40, 30]
    assert edge.max(axis=0).tolist() == [158, 177]


def test_family_requires_distinct_winner_and_can_abstain():
    names = np.array(["other", "propeller", "propeller", "flight instrument"])
    assert _family(names, np.array([.2, .31, .312, .24])) == "propeller"
    assert _family(names, np.array([.2, .31, .312, .31])) is None
    assert _family(names, np.array([.32, .30, .26, .2])) is None
    assert _family(names, np.array([.1, .2, .26, .2])) is None


def test_strong_shape_survives_abstention_only_when_regions_agree():
    from partsdesk.vision.part_photo import SeenObject, _Canvas, _keep_shape

    canvas = _Canvas(np.zeros((640, 640, 3), dtype=np.uint8))
    outline = ((20, 20), (50, 20), (50, 50), (20, 50))
    cylinder = SeenObject("metal cylinder", .96, outline, b"")
    assert _keep_shape(cylinder, None, outline, canvas)
    assert not _keep_shape(cylinder, "flight instrument", outline, canvas)
    assert not _keep_shape(cylinder, None, ((0, 0), (600, 0), (600, 600), (0, 600)), canvas)
