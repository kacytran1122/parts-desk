"""The landing page and the worksheet, as `npm run build` in frontend/ leaves them for the app and the public demo."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
from pathlib import Path

import cv2
import numpy as np
import pytest
from bench_scene import training_scene

from partsdesk.api.base import PAGES
from partsdesk.domain import CaptureKind, CaptureSource
from partsdesk.inputs.training import FOLDER as PHOTOS
from partsdesk.vision.template import ANCHORS, MARKER_SIZE, PAGE, TAG_PAGE, TAG_QR

ROOT = Path(__file__).resolve().parents[1]
APP, DEMO = PAGES / "app", PAGES / "public"
ROUTES = {"/", "/desk"}


@dataclass
class Page(HTMLParser):
    """Collects every tag, and every piece of text together with the tag it stands in."""

    text: str
    tags: list[tuple[str, dict[str, str | None]]] = field(default_factory=list)
    words: list[tuple[str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__init__()
        self._open = ""
        self.feed(self.text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))
        self._open = tag

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.words.append((self._open, data.strip()))

    def values(self, name: str) -> list[str]:
        return [attrs[name] for _, attrs in self.tags if attrs.get(name)]


def page(path: Path) -> Page:
    return Page(path.read_text(encoding="utf-8"))


@pytest.fixture(params=["app/landing", "app/desk", "public/landing", "public/desk"])
def any_page(request: pytest.FixtureRequest) -> tuple[Path, Page]:
    path = PAGES / f"{request.param}.html"
    return path.parent, page(path)


def test_links_and_files_exist(any_page: tuple[Path, Page]) -> None:
    folder, found = any_page
    ids = set(found.values("id"))
    for link in found.values("href") + found.values("src"):
        if link.startswith("/static/fixtures/"):
            assert (PHOTOS / link.removeprefix("/static/fixtures/")).is_file(), link
        elif link.startswith("/static/"):
            assert (folder / link.removeprefix("/")).is_file(), link
        elif link.startswith("#"):
            assert link[1:] in ids, link
        else:
            assert link in ROUTES or link.startswith("https://"), link


def test_nothing_needs_inline_code_that_the_security_policy_blocks(any_page: tuple[Path, Page]) -> None:
    _, found = any_page
    assert not [tag for tag, attrs in found.tags if tag == "style" or "style" in attrs]
    assert not [name for _, attrs in found.tags for name in attrs if name.startswith("on")]
    assert not [attrs for tag, attrs in found.tags if tag == "script" and not attrs.get("src")]


def test_pages_are_usable_without_seeing_them(any_page: tuple[Path, Page]) -> None:
    _, found = any_page
    ids = found.values("id")
    assert len(ids) == len(set(ids)), "duplicate id"
    assert [tag for tag, _ in found.tags].count("h1") == 1
    assert all("alt" in attrs for tag, attrs in found.tags if tag == "img")
    for name in ("aria-labelledby", "aria-controls", "for"):
        assert set(found.values(name)) <= set(ids), name


def test_the_demo_shares_everything_but_the_worksheet_with_the_app() -> None:
    def files(folder: Path) -> dict[str, bytes]:
        return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}

    app, shared = files(APP), files(DEMO)
    assert set(shared) == set(app)
    assert {name for name in app if shared[name] != app[name]} == {"desk.html", "static/assets/desk.js"}


STYLES = {name: re.sub(r"/\*.*?\*/", "", (APP / f"static/assets/{name}.css").read_text(encoding="utf-8"), flags=re.S)
          for name in ("landing", "desk")}


def colors(theme: str) -> dict[str, str]:
    """The colors of one theme. The dark theme changes some of the light one's."""
    css = STYLES["desk"]
    light, dark = (dict(re.findall(r"--([\w-]+): (#[0-9a-f]+)", css[css.index(start):].split("}", 1)[0]))
                   for start in ("\n:root {", "\n:root.dark {"))
    return light if theme == "light" else {**light, **dark}


def contrast(one: str, other: str) -> float:
    """How well two colors can be told apart, from 1 to 21, as WCAG 2.2 defines it."""
    def brightness(color: str) -> float:
        digits = color[1:] if len(color) == 7 else "".join(2 * digit for digit in color[1:])
        parts = np.array([int(digits[start:start + 2], 16) for start in (0, 2, 4)]) / 255
        linear = np.where(parts <= 0.04045, parts / 12.92, ((parts + 0.055) / 1.055) ** 2.4)
        return float(linear @ (0.2126, 0.7152, 0.0722))

    darker, lighter = sorted((brightness(one), brightness(other)))
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_text_and_the_edges_of_fields_can_be_seen(theme: str) -> None:
    color = {**colors(theme), "white": "#fff"}
    pairs = [(text, ground) for text in ("ink", "faded", "signal-text")
             for ground in ("page", "sheet", "well", "wash", "panel")]
    pairs += [("white", "signal"), ("good", "good-bg"), ("warn", "warn-bg"), ("info", "info-bg")]
    for text, ground in pairs:
        assert contrast(color[text], color[ground]) >= 4.5, (text, ground)
    edges_and_big_letters = (("field-line", "well"), ("field-line", "sheet"), ("flare", "page"), ("flare", "sheet"))
    for bold, ground in edges_and_big_letters:
        assert contrast(color[bold], color[ground]) >= 3, (bold, ground)
    assert re.search(r"\ninput, select \{[^}]*border: 2px solid var\(--field-line\)", STYLES["desk"])


@pytest.mark.parametrize("name", STYLES)
def test_styles_use_only_colors_and_curves_that_exist(name: str) -> None:
    assert set(re.findall(r"var\((--[\w-]+)", STYLES[name])) <= set(re.findall(r"(--[\w-]+):", STYLES[name]))


@pytest.mark.parametrize("name", STYLES)
def test_nothing_moves_for_people_who_asked_for_less_motion(name: str) -> None:
    inside = r"(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*"  # rules, also rules within rules
    still, blocks = re.subn(r"@media \(prefers-reduced-motion: no-preference\) \{" + inside + r"\}", "", STYLES[name])
    assert blocks == 1
    assert not re.search(r"@keyframes|(?<![\w-])(?:animation|transition|scroll-behavior)[\w-]*:", still)


def test_the_camera_looks_for_papers_in_the_shape_that_is_printed() -> None:
    scenes = (ROOT / "frontend/src/desk/scenes.ts").read_text(encoding="utf-8")
    shapes = re.findall(r"size: (\[.*?\]),\s+squares: (\[.*\])", scenes)
    tag, certificate, _ = [(tuple(json.loads(size)), json.loads(squares)) for size, squares in shapes]
    left, top, right, _ = TAG_QR
    assert tag == (TAG_PAGE, [[left, top, right - left]])
    assert certificate == (PAGE, [[x, y, MARKER_SIZE] for x, y in ANCHORS.values()])


def landing(start: str, end: str) -> str:
    """One piece of the landing page, as text with its tags."""
    html = unescape((APP / "landing.html").read_text(encoding="utf-8")).replace("<!-- -->", "")  # React's seams
    return html[html.index(start):html.index(end)]


def part_section() -> str:
    return landing('id="the-part"', "final-cta")


def shown_labels() -> dict[str, str]:
    words = (ROOT / "frontend/src/desk/words.ts").read_text(encoding="utf-8")
    return dict(re.findall(r'(\w+): "([^"]+)"', words[words.index("const LABELS"):words.index("const WARN")]))


def test_the_landing_page_stays_short() -> None:
    words = " ".join(text for tag, text in page(APP / "landing.html").words if tag != "title").split()
    assert len(words) <= 200


@pytest.mark.parametrize(("photo", "start", "end"), [("missing", 'class="hero-visual"', 'id="how-it-works"'),
                                                     ("mismatch", 'strips">', 'id="the-part"')])
def test_the_landing_page_tells_the_truth_about_its_training_photos(
    photo: str, start: str, end: str, service, fixture_bytes,
) -> None:
    key = service.open_inspection("inspector").inspection.id
    for kind, name in ((CaptureKind.TAG, "tag"), (CaptureKind.CERTIFICATE, photo)):
        waiting = service.capture(key, kind, fixture_bytes(name), CaptureSource.FIXTURE)
        snapshot = service.confirm(key, waiting.inspection.active_capture_id)
    result = next(item.result for item in snapshot.findings if item.check == "identifier_agreement")
    told = re.sub(r"<[^>]+>", "", landing(start, end))
    assert shown_labels()[result] in told
    serials = {snapshot.confirmed(kind).effective.serial for kind in (CaptureKind.TAG, CaptureKind.CERTIFICATE)}
    assert serials == set(re.findall(r"(?<!\d)\d{5}(?!\d)", told))
    assert f"fixtures/{photo}.png" in landing("<main", "final-cta")


def test_the_landing_page_says_that_one_photo_is_enough_for_the_part_and_its_tag() -> None:
    assert "Lay its tag beside it. One photo shows both." in part_section()
    assert "only the papers" not in part_section(), "the public demo checks parts, too"


def test_the_landing_page_shows_the_training_part_with_its_real_and_its_measured_size() -> None:
    bushing = training_scene(np.zeros((61, 105, 3), np.uint8), "1856M94P01", "00482").bushing
    width, height = 2 * bushing.outer, bushing.height
    shown = [int(value) for value in re.findall(r"<text[^>]*>(\d+) mm</text>", part_section())]
    assert np.allclose(shown, (width, height), rtol=0.1)
    assert f"Really {width} by {height}." in part_section()
    assert f"{shown[0]} by {shown[1]} mm" in part_section(), "a screen reader skips the drawing"


def test_the_lines_over_the_training_part_lie_on_the_part() -> None:
    scene = training_scene(np.zeros((61, 105, 3), np.uint8), "1856M94P01", "00482")
    lower, upper = np.split(scene.camera.project(scene.bushing.rims()), 2)
    ellipse = r'<ellipse cx="(\d+)" cy="(\d+)" rx="(\d+)" ry="(\d+)" transform="rotate\(([\d.]+) \1 \2\)"'
    drawn = [tuple(map(float, found)) for found in re.findall(ellipse, part_section())]
    assert len(drawn) == 2
    for (x, y, rx, ry, turn), rim in zip(drawn, (lower, upper), strict=True):
        points = cv2.ellipse2Poly((int(x), int(y)), (int(rx), int(ry)), round(turn), 0, 360, 5)
        assert np.allclose([points.min(axis=0), points.max(axis=0)], [rim.min(axis=0), rim.max(axis=0)], atol=14)


def test_the_photo_on_the_landing_page_is_the_training_photo() -> None:
    left, top, width, height = map(int, re.search(r'viewBox="(\d+) (\d+) (\d+) (\d+)"', part_section()).groups())
    photo = cv2.imread(str(PHOTOS / "part.jpg"))[top:top + height, left:left + width]
    shown = cv2.imread(str(APP / "static/img/part.webp"))
    small = [cv2.resize(picture, (120, 80), interpolation=cv2.INTER_AREA).astype(int) for picture in (photo, shown)]
    assert np.abs(small[0] - small[1]).max() < 12
