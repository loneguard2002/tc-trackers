"""The guide's screenshots: pictures of the app filled with fictional sample data, and the check that each still
matches the screen it shows (database, browser).

``pytest -m guide`` fails when a pictured screen's layout has changed; ``GUIDE_SCREENSHOTS=update pytest -m guide``
takes the pictures again. The time is frozen at ``FROZEN_AT`` so the dates on the screens never change.
"""

from __future__ import annotations

import io
import os
from datetime import timedelta

import pytest
import time_machine
from conftest import ROOT, browser_sign_in
from guide_compare import same_layout
from guide_sample import FROZEN_AT, SHOTS, build_sample
from PIL import Image, ImageDraw

from tracker.guide.content import ADMIN_SECTIONS, ROLE_SECTIONS
from tracker.mail import domains as mail_domains

SHOT_DIR = ROOT / "tracker" / "static" / "guide"
OUT_OF_DATE = "Guide screenshots are out of date: run GUIDE_SCREENSHOTS=update pytest -m guide"
# The report's glance chart draws its lines over about two seconds; the picture waits until they are drawn.
CHART_SETTLE_MS = 4000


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


def _all_steps():
    for section in (*ROLE_SECTIONS, *ADMIN_SECTIONS):
        yield from section.steps


def test_every_shot_is_used_and_exists():
    used = [step.shot for step in _all_steps() if step.shot]
    assert len(used) == len(set(used)), "a screenshot is used by two steps"
    assert set(used) == set(SHOTS)
    missing = [name for name in SHOTS if not (SHOT_DIR / f"{name}.png").is_file()]
    assert not missing, f"no picture for {missing}"


@pytest.mark.guide
@pytest.mark.browser
@pytest.mark.parametrize("name", SHOTS)
def test_guide_screenshot(name, app, db, live_server, browser, monkeypatch):
    shot = SHOTS[name]
    # The Email tab lists the domains mail may go to; the pictures show a made-up one only.
    monkeypatch.setattr(mail_domains, "DEFAULT_DOMAINS", ("example.com",))
    # The session cookie's expiry is worked out at the frozen time, weeks before the browser's real clock; a long
    # lifetime keeps the browser from dropping it as already expired.
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=3650)
    with time_machine.travel(FROZEN_AT, tick=True):
        sample = build_sample(db)
        context = browser.new_context(
            viewport={"width": 1280, "height": 900}, color_scheme="light", locale="en-GB", timezone_id="Europe/London"
        )
        try:
            page = context.new_page()
            browser_sign_in(page, live_server, getattr(sample, shot.user))
            path = shot.path.format(tracker=sample.tracker.id, empty=sample.empty_tracker.id, site=sample.site.id)
            page.goto(f"{live_server}{path}")
            page.wait_for_load_state("networkidle")
            # As tall as the page, so a bar that sticks to the bottom of the window (Save targets, for one) sits at the
            # end of the page instead of across the part pictured.
            height = page.evaluate("document.documentElement.scrollHeight")
            page.set_viewport_size({"width": 1280, "height": max(900, height)})
            if page.locator(".chart-host").count():
                page.wait_for_selector(".chart-host :is(svg, canvas)")
                page.wait_for_timeout(CHART_SETTLE_MS)
            actual = page.locator(shot.selector).screenshot(animations="disabled", caret="hide")
        finally:
            context.close()
    target = SHOT_DIR / f"{name}.png"
    if os.environ.get("GUIDE_SCREENSHOTS") == "update":
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(actual)
        return
    if not target.is_file() or not same_layout(target.read_bytes(), actual):
        pytest.fail(OUT_OF_DATE, pytrace=False)
