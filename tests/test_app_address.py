"""The app's address on Admin › Email settings, which every link in an email starts with (database for the most)."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from conftest import post, sign_in

from tracker import app_address
from tracker.calendar_invites.ics import inputs_url
from tracker.mail import sending
from tracker.models import AppSetting, AuditLog
from tracker.sched.reminders import build_reminder


@pytest.mark.parametrize(
    ("raw", "saved"),
    [
        ("https://trackers.example.com", "https://trackers.example.com"),
        ("  https://trackers.example.com/  ", "https://trackers.example.com"),
        ("http://tracker.internal:8080", "http://tracker.internal:8080"),
        ("https://intranet.example.com/trackers/", "https://intranet.example.com/trackers"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_an_address_is_kept_without_its_closing_slash(raw, saved):
    assert app_address.parse(raw) == (saved, None)


@pytest.mark.parametrize(
    "raw",
    [
        "trackers.example.com",
        "ftp://trackers.example.com",
        "https://",
        "https://someone@trackers.example.com",
        "https://trackers.example.com/?next=x",
        "https://trackers.example.com/#top",
        "https://trackers.example.com:99999",
        "https://trackers example.com",
        "javascript:alert(1)",
        "https://" + "a" * 200 + ".com",
    ],
)
def test_anything_but_a_plain_web_address_is_refused(raw):
    assert app_address.parse(raw) == (None, app_address.ERROR)


def test_an_address_on_the_server_itself_is_local():
    for url in ("http://localhost:5000", "http://127.0.0.1", "http://app.localhost", "http://[::1]:5050"):
        assert app_address.is_local(url), url
    assert not app_address.is_local("https://trackers.example.com")


def test_links_use_the_server_setting_until_an_address_is_saved(app, db, tracker_factory):
    tracker = tracker_factory()
    with app.app_context():
        assert app_address.app_url(db) == "http://localhost:5000"
        assert sending._link(db, tracker, date(2026, 9, 11)).startswith("http://localhost:5000/trackers/")
    db.add(AppSetting(key=app_address.KEY, value="https://trackers.example.com"))
    db.commit()
    with app.app_context():
        assert sending._link(db, tracker, date(2026, 9, 11)) == (
            f"https://trackers.example.com/trackers/{tracker.id}/report?week=2026-09-11"
        )
        assert inputs_url(tracker.id) == f"https://trackers.example.com/trackers/{tracker.id}/inputs"
        fire = datetime(2026, 9, 11, 9, 0, tzinfo=timezone.utc)
        reminder = build_reminder(db, tracker, date(2026, 9, 11), fire, ["lead@tradition.com"])
    page = reminder.get_body(("html",)).get_content()
    assert f"https://trackers.example.com/trackers/{tracker.id}/inputs?week=2026-09-11" in page
    assert "localhost" not in page


def test_an_administrator_sets_and_clears_the_address(client, db, logged_in_admin):
    page = client.get("/admin/smtp").get_data(as_text=True)
    assert 'name="app_url"' in page and "Links in emails" in page
    assert "which opens only on the server itself" in page  # the test app runs on localhost
    assert (
        post(client, "/admin/smtp", {"smtp_auth": "none", "app_url": "https://trackers.example.com/"}).status_code
        == 302
    )
    assert app_address.saved_url(db) == "https://trackers.example.com"
    page = client.get("/admin/smtp").get_data(as_text=True)
    assert 'value="https://trackers.example.com"' in page and "which opens only on the server itself" not in page
    entry = db.query(AuditLog).filter_by(action="app_url_changed").one()
    assert entry.detail == {"from": None, "to": "https://trackers.example.com"}
    assert post(client, "/admin/smtp", {"smtp_auth": "none", "app_url": "not an address"}).status_code == 400
    assert app_address.saved_url(db) == "https://trackers.example.com"
    assert post(client, "/admin/smtp", {"smtp_auth": "none", "app_url": ""}).status_code == 302
    assert db.query(AppSetting).filter_by(key=app_address.KEY).count() == 0
    assert db.query(AuditLog).filter_by(action="app_url_changed").count() == 2


def test_saving_other_settings_keeps_the_address(client, db, logged_in_admin):
    db.add(AppSetting(key=app_address.KEY, value="https://trackers.example.com"))
    db.commit()
    assert post(client, "/admin/smtp", {"smtp_auth": "none", "smtp_from": "reports@tradition.com"}).status_code == 302
    assert app_address.saved_url(db) == "https://trackers.example.com"
    assert db.query(AuditLog).filter_by(action="app_url_changed").count() == 0


def test_an_email_settings_holder_who_is_not_an_administrator_sees_the_address_read_only(
    client, db, user_factory, give_set
):
    db.add(AppSetting(key=app_address.KEY, value="https://trackers.example.com"))
    db.commit()
    holder = user_factory()
    give_set(["manage_email_settings"], user=holder)
    sign_in(client, holder)
    page = client.get("/admin/smtp").get_data(as_text=True)
    assert 'name="app_url"' not in page and "<code>https://trackers.example.com</code>" in page
    assert "Only an administrator can change the address links in emails start with." in page
    assert post(client, "/admin/smtp", {"app_url": "https://elsewhere.example.com"}).status_code == 400
    assert app_address.saved_url(db) == "https://trackers.example.com"
