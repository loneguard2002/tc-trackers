"""The announcement banner on Home and its close button (database)."""

from __future__ import annotations

import html
from datetime import datetime, timedelta, timezone

import pytest
from conftest import post, sign_in

from tracker.models import ChangeNote

NOW = datetime.now(timezone.utc)
BANNER = "New: Teams: the Org chart."


def text_of(response) -> str:
    return html.unescape(response.get_data(as_text=True))


def _announced(db, key="org-chart", title="Teams: the Org chart", audience="everyone", published_at=None, days=14):
    published_at = published_at or NOW - timedelta(hours=1)
    db.add(
        ChangeNote(
            key=key,
            title=title,
            body="Words.",
            area="teams",
            audience=audience,
            suggest="suggested",
            status="published",
            announce=True,
            published_at=published_at,
            announce_until=published_at + timedelta(days=days),
        )
    )
    db.commit()


@pytest.fixture
def reader(client, user_factory):
    user = user_factory(created_at=NOW - timedelta(days=100))
    sign_in(client, user)
    return user


def test_home_shows_the_announced_note(client, db, reader):
    _announced(db)
    page = text_of(client.get("/"))
    assert BANNER in page
    assert "See what changed ›" in page
    assert 'aria-label="Close this announcement"' in page


def test_closing_hides_it_for_that_person_only(client, db, reader, user_factory):
    _announced(db)
    response = post(client, "/whats-new/banner/close")
    assert response.status_code == 302
    assert BANNER not in text_of(client.get("/"))
    other = user_factory(created_at=NOW - timedelta(days=100))
    sign_in(client, other)
    assert BANNER in text_of(client.get("/"))


def test_unannounced_expired_or_invisible_shows_nothing(client, db, reader):
    _announced(db, key="old", published_at=NOW - timedelta(days=20))
    _announced(db, key="admins", audience="admin")
    db.add(
        ChangeNote(
            key="quiet",
            title="Quiet",
            body="Words.",
            area="teams",
            audience="everyone",
            suggest="no",
            status="published",
            published_at=NOW - timedelta(hours=1),
        )
    )
    db.commit()
    assert 'class="announce-banner"' not in text_of(client.get("/"))


def test_a_later_announcement_shows_after_closing(client, db, reader):
    _announced(db, key="first", title="First change", published_at=NOW - timedelta(days=2))
    post(client, "/whats-new/banner/close")
    _announced(db, key="second", title="Second change", published_at=datetime.now(timezone.utc))
    assert "New: Second change." in text_of(client.get("/"))


def test_a_title_ending_in_punctuation_gets_no_second_stop(client, db, reader):
    _announced(db, title="Can you see the Org chart?")
    page = text_of(client.get("/"))
    assert "New: Can you see the Org chart?</strong>" in page
