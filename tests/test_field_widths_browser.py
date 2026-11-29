"""Field widths follow docs/design-rules.md rule 4: sized to what a field holds, never stretched by a wide box; full
width on a phone (database)."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect  # noqa: F401
from test_teams_new_view import swaps  # noqa: F401  (the fixture)
from test_teams_structure_browser import admin_page, clean  # noqa: F401  (the fixture)

pytestmark = pytest.mark.browser


def width(page, selector: str) -> float:
    return page.locator(selector).first.bounding_box()["width"]


def test_the_access_page_sizes_its_fields(admin_page, live_server, swaps):  # noqa: F811
    admin_page.set_viewport_size({"width": 1600, "height": 900})
    admin_page.goto(f"{live_server}/admin/teams/{swaps['team'].id}?tab=trackers")
    tracker_id = re.search(r"/trackers/(\d+)/roles", admin_page.content()).group(1)
    admin_page.goto(f"{live_server}/trackers/{tracker_id}/roles")
    assert width(admin_page, "select#role") <= 193  # S: 12rem
    assert 470 <= width(admin_page, "select#user_id") <= 481  # L: 30rem
    assert width(admin_page, "select[name='team_id']") <= 321  # M: 20rem
    person = admin_page.locator("select#user_id").bounding_box()
    give = admin_page.get_by_role("button", name="Give access").bounding_box()
    assert give["x"] - (person["x"] + person["width"]) < 240  # the button follows its fields
    filt = admin_page.locator("input[data-select-filter='user_id']").bounding_box()
    assert filt["y"] < person["y"] and abs(filt["width"] - person["width"]) <= 1  # the filter sits above, as wide
    clean(admin_page)


def test_fields_fill_a_phone(admin_page, live_server, swaps):  # noqa: F811
    admin_page.set_viewport_size({"width": 390, "height": 844})
    admin_page.goto(f"{live_server}/admin/teams/{swaps['team'].id}")
    role = admin_page.locator("select#role").bounding_box()
    assert role["width"] > 193  # no size cap on a phone
    assert admin_page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    clean(admin_page)
