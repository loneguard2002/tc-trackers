"""Short, one-year and two-year trackers on screen and in the pictures (database).

Each page must fit the screen without a sideways scroll. With ``TWO_YEAR_SHOTS`` naming a folder, the test also saves
the pages, the report PDF and PNG, the chart pictures and the email's chart there for a visual check.
"""

from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

import pytest
from conftest import browser_sign_in

from tracker.engine.weeks import week_ending_for
from tracker.mail.compose import chart_png
from tracker.models import CompletionEntry, Group, Week
from tracker.report.build import build_report

pytestmark = pytest.mark.browser

FITS = "document.documentElement.scrollWidth <= document.documentElement.clientWidth"


def make_tracker(db, tracker_factory, length: int):
    """``length`` weeks from ten weeks ago, 10 a week planned, eight weeks recorded."""
    first = week_ending_for(date.today() - timedelta(weeks=10), 4)
    tracker = tracker_factory(
        name=f"{length}-week tracker", first_week_ending=first, last_week_ending=first + timedelta(weeks=length - 1)
    )
    group = Group(tracker_id=tracker.id, name="Site A", baseline=10 * length)
    db.add(group)
    db.flush()
    for n in range(length):
        db.add(Week(tracker_id=tracker.id, week_ending=first + timedelta(weeks=n), target=10))
    for n in range(8):
        week = first + timedelta(weeks=n)
        db.add(
            CompletionEntry(
                tracker_id=tracker.id,
                group_id=group.id,
                quantity=9 + n % 3,
                entry_date=week - timedelta(days=1),
                week_ending=week,
            )
        )
    db.commit()
    return tracker


@pytest.mark.parametrize("length", [20, 52, 104])
@pytest.mark.parametrize("width", [1280, 390])
def test_long_trackers_read_well(page, live_server, db, tracker_factory, user_factory, grant, length, width):
    tracker = make_tracker(db, tracker_factory, length)
    user = user_factory()
    grant(user, tracker, "editor")
    browser_sign_in(page, live_server, user)
    page.set_viewport_size({"width": width, "height": 900})
    shots = os.environ.get("TWO_YEAR_SHOTS")
    pages = {
        "glance": (f"/trackers/{tracker.id}/report?view=new", ".chart-host-remaining-glance :is(svg, canvas)"),
        "classic": (f"/trackers/{tracker.id}/report?view=classic", ".chart-host-weekly :is(svg, canvas)"),
        "targets": (f"/trackers/{tracker.id}/targets", "[data-targets-form]"),
    }
    for name, (url, ready) in pages.items():
        page.goto(f"{live_server}{url}")
        page.wait_for_selector(ready)
        assert page.evaluate(FITS), f"{name} scrolls sideways at {width}px"
        if shots:
            page.screenshot(path=f"{shots}/{length}w-{width}-{name}.png", full_page=True)
            if name == "targets":
                page.locator(".target-year").first.screenshot(path=f"{shots}/{length}w-{width}-first-year.png")
    if shots and width == 1280:
        folder = Path(shots)
        for picture in ("remaining-glance", "weekly"):
            response = page.request.get(f"{live_server}/trackers/{tracker.id}/report/chart/{picture}.svg")
            (folder / f"{length}w-{picture}.svg").write_bytes(response.body())
        for kind in ("pdf", "png"):
            response = page.request.get(f"{live_server}/trackers/{tracker.id}/report.{kind}?view=new")
            (folder / f"{length}w-report.{kind}").write_bytes(response.body())
        report = build_report(db, tracker, None, date.today(), with_charts=False)
        (folder / f"{length}w-email-chart.png").write_bytes(chart_png(report))
