"""The guide's screenshots: pictures of the app filled with fictional sample data, and the check that each still
matches the screen it shows (database, browser).

``pytest -m guide`` fails when a pictured screen's layout has changed; ``GUIDE_SCREENSHOTS=update pytest -m guide``
takes the pictures again. The time is frozen at ``FROZEN_AT`` so the dates on the screens never change.
"""

from __future__ import annotations

import io
import os
import random
from datetime import timedelta

import pytest
import time_machine
from conftest import ROOT, browser_sign_in
from guide_compare import same_layout
from guide_sample import FROZEN_AT, SHOTS, build_sample
from PIL import Image, ImageDraw, ImageFilter

from tracker.guide.content import ADMIN_SECTIONS, ROLE_SECTIONS, START_SECTION
from tracker.mail import domains as mail_domains
from tracker.whatsnew import loader as whatsnew_loader

SHOT_DIR = ROOT / "tracker" / "static" / "guide"
OUT_OF_DATE = "Guide screenshots are out of date: run GUIDE_SCREENSHOTS=update pytest -m guide"
# The report's glance chart draws its lines over about two seconds; the picture waits until they are drawn.
CHART_SETTLE_MS = 4000
# Wide enough that no pictured table or row of buttons is cut off at the right.
VIEWPORT_WIDTH = 1440


def _png(image: Image.Image) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _blocks(height: int = 300, shift: int = 0) -> Image.Image:
    """A made-up screen: a heading bar and two boxes, the second moved right by ``shift`` pixels."""
    image = Image.new("RGB", (400, height), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 20, 380, 50), fill=(30, 30, 30))
    draw.rectangle((20 + shift, 80, 220 + shift, 160), fill=(18, 96, 208))
    draw.rectangle((20, 190, 300, 260), fill=(0, 143, 130))
    return image


def test_same_layout_tolerates_font_noise_but_not_moves():
    expected = _blocks()
    noisy = expected.copy()
    for x in range(0, 400, 40):  # a few pixels drawn differently, as font smoothing does
        noisy.putpixel((x, 35), (200, 200, 200))
        noisy.putpixel((x, 120), (255, 255, 255))
    assert same_layout(_png(expected), _png(expected))
    assert same_layout(_png(expected), _png(noisy))
    assert not same_layout(_png(expected), _png(_blocks(shift=40)))
    assert not same_layout(_png(expected), _png(_blocks(height=320)))


def _page() -> Image.Image:
    """A made-up 1000 x 1400 page of cards, each with a heading and lines of text, drawn at twice the size and scaled
    down so the edges are smoothed as on a screen."""
    large = Image.new("RGB", (2000, 2800), (245, 247, 250))
    draw = ImageDraw.Draw(large)
    for row in range(6):
        for column in range(3):
            left, top = 40 + column * 640, 40 + row * 460
            draw.rectangle((left, top, left + 600, top + 420), fill="white", outline=(200, 205, 215), width=2)
            draw.rectangle((left + 30, top + 30, left + 400, top + 60), fill=(30, 30, 30))
            for line in range(8):
                y = top + 100 + line * 36
                draw.rectangle((left + 30, y, left + 130 + (line * 53 + column * 97) % 420, y + 14), fill=(90, 90, 90))
    return large.resize((1000, 1400), Image.Resampling.LANCZOS)


def test_same_layout_catches_one_block_gone_from_a_large_picture():
    expected = _page()
    gone = expected.copy()
    gone.paste((255, 255, 255), (400, 600, 520, 660))  # 120 x 60 pixels of one card blanked out
    assert not same_layout(_png(expected), _png(gone))


def test_same_layout_tolerates_blur_and_scattered_pixels_on_a_large_picture():
    expected = _page()
    assert same_layout(_png(expected), _png(expected.filter(ImageFilter.GaussianBlur(0.6))))
    scattered = expected.copy()
    pick = random.Random(1)
    for _ in range(expected.width * expected.height // 100):  # one pixel in a hundred drawn in another colour
        scattered.putpixel((pick.randrange(expected.width), pick.randrange(expected.height)), (255, 0, 255))
    assert same_layout(_png(expected), _png(scattered))


def test_same_layout_compares_the_shared_area_when_the_size_differs_slightly():
    expected = _page()
    taller = Image.new("RGB", (expected.width, expected.height + 3), "white")
    taller.paste(expected, (0, 0))
    assert same_layout(_png(expected), _png(taller))
    moved_down = Image.new("RGB", taller.size, "white")
    moved_down.paste(expected, (0, 3))
    assert not same_layout(_png(expected), _png(moved_down))


def _all_steps():
    for section in (START_SECTION, *ROLE_SECTIONS, *ADMIN_SECTIONS):
        yield from section.steps


def test_every_shot_is_used_and_exists():
    # A picture may serve more than one step (Create trackers shows the Owner's New tracker screen), but every picture
    # taken is used, and every step's picture is one that is taken.
    used = {step.shot for step in _all_steps() if step.shot}
    assert used == set(SHOTS)
    missing = [name for name in SHOTS if not (SHOT_DIR / f"{name}.png").is_file()]
    assert not missing, f"no picture for {missing}"


NO_PICTURE = {"Open a tracker", "Delete someone"}


def test_every_step_has_a_picture():
    assert [step.title for step in _all_steps() if not step.shot and step.title not in NO_PICTURE] == []


# Page background kept round every picture, so a part whose text starts at its own edge (a heading on the page itself
# rather than inside a card) does not touch the picture's frame.
MARGIN = 16


def _with_margin(box: dict, page_width: float, page_height: float) -> dict:
    """``box`` grown by MARGIN on every side, kept inside the page."""
    left, top = max(0, box["x"] - MARGIN), max(0, box["y"] - MARGIN)
    right = min(page_width, box["x"] + box["width"] + MARGIN)
    bottom = min(page_height, box["y"] + box["height"] + MARGIN)
    return {"x": left, "y": top, "width": right - left, "height": bottom - top}


def _span(top: dict, bottom: dict) -> dict:
    """The box from the top of ``top`` to the bottom of ``bottom``, as wide as both."""
    left = min(top["x"], bottom["x"])
    right = max(top["x"] + top["width"], bottom["x"] + bottom["width"])
    return {"x": left, "y": top["y"], "width": right - left, "height": bottom["y"] + bottom["height"] - top["y"]}


@pytest.fixture
def uk_browser():
    """A Chromium whose own language is British English, so date boxes read 14/10/2026: the context's locale sets the
    page's language only. Linux Chromium takes its language from ``LANG``; ``--lang`` does it elsewhere."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(
            args=["--lang=en-GB"], env={**os.environ, "LANG": "en_GB.UTF-8", "LANGUAGE": "en_GB"}
        )
        try:
            yield chromium
        finally:
            chromium.close()


@pytest.mark.guide
@pytest.mark.browser
@pytest.mark.parametrize("name", SHOTS)
def test_guide_screenshot(name, app, db, live_server, uk_browser, monkeypatch):
    shot = SHOTS[name]
    # The Email tab lists the domains mail may go to; the pictures show a made-up one only.
    monkeypatch.setattr(mail_domains, "DEFAULT_DOMAINS", ("example.com",))
    # Admin › What's new shows the sample's notes only, not the change notes in the repository.
    monkeypatch.setattr(whatsnew_loader, "CHANGES_DIR", ROOT / "tests" / "no-change-notes")
    # The session cookie's expiry is worked out at the frozen time, weeks before the browser's real clock; a long
    # lifetime keeps the browser from dropping it as already expired.
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=3650)
    with time_machine.travel(FROZEN_AT, tick=True):
        sample = build_sample(db)
        context = uk_browser.new_context(
            viewport={"width": VIEWPORT_WIDTH, "height": 900},
            color_scheme="light",
            locale="en-GB",
            timezone_id="Europe/London",
        )
        try:
            page = context.new_page()
            browser_sign_in(page, live_server, getattr(sample, shot.user))
            path = shot.path.format(**sample.path_values())
            page.goto(f"{live_server}{path}")
            page.wait_for_load_state("networkidle")
            # As tall as the page, so a bar that sticks to the bottom of the window (Save targets, for one) sits at the
            # end of the page instead of across the part pictured.
            height = page.evaluate("document.documentElement.scrollHeight")
            page.set_viewport_size({"width": VIEWPORT_WIDTH, "height": max(900, height)})
            if page.locator(".chart-host").count():
                page.wait_for_selector(".chart-host :is(svg, canvas)")
                page.wait_for_timeout(CHART_SETTLE_MS)
            box = page.locator(shot.selector).bounding_box()
            if shot.until:
                box = _span(box, page.locator(shot.until).bounding_box())
            size = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.scrollHeight]")
            clip = _with_margin(box, *size)
            actual = page.screenshot(clip=clip, animations="disabled", caret="hide")
        finally:
            context.close()
    target = SHOT_DIR / f"{name}.png"
    if os.environ.get("GUIDE_SCREENSHOTS") == "update":
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(actual)
        return
    if not target.is_file() or not same_layout(target.read_bytes(), actual):
        pytest.fail(OUT_OF_DATE, pytrace=False)


def test_pictures_keep_a_margin_inside_the_page():
    assert _with_margin({"x": 100, "y": 50, "width": 300, "height": 200}, 1440, 2000) == {
        "x": 84,
        "y": 34,
        "width": 332,
        "height": 232,
    }
    # At the page's edges the margin stops at the edge.
    assert _with_margin({"x": 4, "y": 0, "width": 1430, "height": 100}, 1440, 100) == {
        "x": 0,
        "y": 0,
        "width": 1440,
        "height": 100,
    }
