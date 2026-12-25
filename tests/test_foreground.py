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


def test_assembly_can_expand_a_hub_but_not_to_an_offset_stand_or_background():
    from partsdesk.vision.part_photo import SeenObject, _assembly, _Canvas

    canvas = _Canvas(np.zeros((640, 640, 3), dtype=np.uint8))
    hub = ((150, 150), (350, 150), (350, 350), (150, 350))
    wheel = ((100, 100), (400, 100), (400, 400), (100, 400))
    stand = ((100, 270), (400, 270), (400, 500), (100, 500))
    background = ((0, 0), (600, 0), (600, 600), (0, 600))
    for outline, expected in ((wheel, wheel), (stand, hub), (background, hub)):
        item = SeenObject("metal object", .45, outline, b"")
        assert _assembly(item, hub, canvas) == expected


def test_test_piece_requires_both_plume_and_hot_region():
    from partsdesk.vision.foreground import _specimen

    scene = np.zeros((320, 320, 3), np.uint8)
    scene[60:245, 100:140] = 128
    assert _specimen(scene) is None
    scene[110:160, 210:300] = [0, 0, 255]
    assert _specimen(scene) is None
    scene[115:155, 145:200] = [255, 0, 0]
    outline = _specimen(scene)
    assert outline is not None
    assert outline[:, 0].max() < 145
