"""What's new in a real browser: an approver publishes and announces a change note, and a person sees the banner,
the count and the note (database, browser)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest
from conftest import browser_sign_in
from playwright.sync_api import expect

from tracker.whatsnew import loader

pytestmark = pytest.mark.browser

NOTE = (
    "---\ntitle: Teams: the Org chart\narea: teams\naudience: everyone\nannounce: suggested\n---\n"
    "The Whole structure is now called Org chart.\n"
)


def test_publish_and_announce_reaches_a_user(browser, live_server, user_factory, give_set, tmp_path, monkeypatch):
    monkeypatch.setattr(loader, "CHANGES_DIR", tmp_path)
    (tmp_path / "2026-12-01-org-chart.md").write_text(NOTE, encoding="utf-8")
    long_ago = datetime.now(timezone.utc) - timedelta(days=30)
    keeper = user_factory(full_name="Kim Keeper", created_at=long_ago)
    give_set(["manage_whats_new"], user=keeper)
    reader = user_factory(full_name="Rae Reader", created_at=long_ago)

    approver = browser.new_context().new_page()
    browser_sign_in(approver, live_server, keeper)
    approver.goto(f"{live_server}/admin/whats-new")
    card = approver.locator(".note-card").filter(has_text="Teams: the Org chart")
    card.get_by_role("link", name="Edit").click()
    expect(approver.get_by_label("Announce it on Home")).to_be_checked()
    approver.get_by_role("button", name="Publish and announce").click()
    expect(approver.get_by_text("Published and announced on Home.")).to_be_visible()

    person = browser.new_context().new_page()
    browser_sign_in(person, live_server, reader)
    person.goto(f"{live_server}/")
    banner = person.get_by_role("region", name="Announcement")
    expect(banner).to_contain_text("New: Teams: the Org chart.")
    expect(person.locator('a[href="/whats-new"] .nav-count')).to_contain_text("1")
    banner.get_by_role("link", name="See what changed ›").click()
    expect(person.get_by_role("heading", name="New since your last visit")).to_be_visible()
    expect(person.get_by_text("The Whole structure is now called Org chart.")).to_be_visible()
    person.goto(f"{live_server}/")
    expect(person.get_by_role("region", name="Announcement")).to_have_count(0)
    expect(person.locator('a[href="/whats-new"] .nav-count')).to_have_count(0)


def test_narrow_screens_do_not_scroll_sideways(browser, live_server, user_factory, give_set, tmp_path, monkeypatch):
    monkeypatch.setattr(loader, "CHANGES_DIR", tmp_path)
    (tmp_path / "2026-12-01-org-chart.md").write_text(NOTE, encoding="utf-8")
    keeper = user_factory(created_at=datetime.now(timezone.utc) - timedelta(days=30))
    give_set(["manage_whats_new"], user=keeper)
    page = browser.new_context(viewport={"width": 375, "height": 800}).new_page()
    browser_sign_in(page, live_server, keeper)
    for path in ("/admin/whats-new", "/admin/whats-new?edit=1", "/whats-new"):
        page.goto(f"{live_server}{path}")
        assert page.evaluate("document.documentElement.scrollWidth") <= 375, path


def test_choosing_an_area_filters_at_once(page, live_server, user_factory):
    browser_sign_in(page, live_server, user_factory())
    page.goto(f"{live_server}/whats-new")
    expect(page.locator(".whatsnew-filter").get_by_role("button", name="Show")).to_be_hidden()
    page.select_option("#whatsnew-area", "teams")
    expect(page).to_have_url(re.compile(r"area=teams"))
    expect(page.locator("#whatsnew-area")).to_have_value("teams")
