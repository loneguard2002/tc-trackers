"""The What's new page people read, and the unread count beside it in the menu (database)."""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone

import pytest
from conftest import sign_in

from tracker.models import ChangeNote

URL = "/whats-new"
NOW = datetime.now(timezone.utc)


def text_of(response) -> str:
    return html.unescape(response.get_data(as_text=True))


@pytest.fixture
def reader(client, user_factory):
    user = user_factory(created_at=NOW - timedelta(days=1000))
    sign_in(client, user)
    return user


def _note(db, key, *, published_at, title=None, body="Words.", area="general", audience="everyone", help_topic=None):
    db.add(
        ChangeNote(
            key=key,
            title=title or key,
            body=body,
            area=area,
            audience=audience,
            help_topic=help_topic,
            suggest="no",
            status="published",
            published_at=published_at,
        )
    )
    db.commit()


def test_page_lists_new_then_by_month(client, db, reader):
    reader.whats_new_seen_at = NOW - timedelta(days=2)
    db.commit()
    _note(db, "fresh-one", published_at=NOW - timedelta(hours=2))
    _note(db, "fresh-two", published_at=NOW - timedelta(hours=1))
    earlier = NOW - timedelta(days=60)
    _note(db, "earlier", published_at=earlier)
    page = text_of(client.get(URL))
    new_part, _, rest = page.partition(earlier.strftime("%B %Y"))
    assert "New since your last visit" in new_part
    assert new_part.index("fresh-two") < new_part.index("fresh-one")
    assert "earlier" in rest
    assert "fresh-one" not in rest


def test_opening_the_page_clears_the_count_and_banner(client, db, reader):
    _note(db, "one", published_at=NOW - timedelta(hours=2))
    _note(db, "two", published_at=NOW - timedelta(hours=1))
    home = text_of(client.get("/"))
    assert 'title="new since your last visit">2<' in home
    client.get(URL)
    db.expire_all()
    assert reader.whats_new_seen_at is not None
    assert reader.banner_closed_at == reader.whats_new_seen_at
    assert 'title="new since your last visit"' not in text_of(client.get("/"))


def test_page_hides_notes_for_other_audiences(client, db, reader):
    _note(db, "for-everyone", published_at=NOW - timedelta(hours=1))
    _note(db, "for-team-managers", published_at=NOW - timedelta(hours=1), audience="manage_teams")
    page = text_of(client.get(URL))
    assert "for-everyone" in page
    assert "for-team-managers" not in page


def test_body_is_escaped_and_split_into_paragraphs(client, db, reader):
    _note(db, "risky", published_at=NOW - timedelta(hours=1), body="First <script>x</script> & co\n\nSecond")
    raw = client.get(URL).get_data(as_text=True)
    assert "<p>First &lt;script&gt;x&lt;/script&gt; &amp; co</p>" in raw
    assert "<p>Second</p>" in raw


def test_area_filter_and_help_link(client, db, reader):
    _note(db, "teams-note", published_at=NOW - timedelta(hours=1), area="teams", help_topic="people")
    _note(db, "trackers-note", published_at=NOW - timedelta(hours=1), area="trackers")
    page = text_of(client.get(URL + "?area=teams"))
    assert "teams-note" in page
    assert "trackers-note" not in page
    assert 'href="/help#guide-people"' in page


def test_role_topic_links_to_its_tab_and_a_step_to_its_bookmark(client, db, reader):
    _note(db, "viewer-note", published_at=NOW - timedelta(hours=1), help_topic="viewer")
    _note(db, "step-note", published_at=NOW - timedelta(hours=2), help_topic="step-send-feedback")
    page = text_of(client.get(URL))
    assert 'href="/help?section=viewer#guide-viewer"' in page
    assert 'href="/help?section=start#step-send-feedback"' in page


def test_empty_state(client, reader):
    assert "Nothing new yet." in text_of(client.get(URL))


def test_older_than_20_months_behind_show_older(client, db, reader):
    _note(db, "recent", published_at=NOW - timedelta(days=30))
    _note(db, "ancient", published_at=NOW - timedelta(days=800))
    page = text_of(client.get(URL))
    assert "recent" in page
    assert "ancient" not in page
    assert "Show older changes" in page
    page = text_of(client.get(URL + "?all=1"))
    assert "ancient" in page
    assert "Show older changes" not in page


def test_the_menu_link_is_there_for_everyone(client, reader):
    page = text_of(client.get("/"))
    assert 'href="/whats-new"' in page


def test_signed_out_goes_to_sign_in(client):
    assert client.get(URL).status_code == 302


def test_filter_and_older_keep_the_new_section_for_the_visit(client, db, reader):
    reader.whats_new_seen_at = NOW - timedelta(days=2)
    db.commit()
    _note(db, "fresh-teams", published_at=NOW - timedelta(hours=1), area="teams")
    _note(db, "ancient", published_at=NOW - timedelta(days=800))
    first = client.get(URL).get_data(as_text=True)
    since = re.search(r'<input type="hidden" name="since" value="([^"]+)">', first).group(1)
    filtered = text_of(client.get(URL, query_string={"area": "teams", "since": since}))
    assert "New since your last visit" in filtered
    assert "fresh-teams" in filtered
    older_link = html.unescape(re.search(r'href="([^"]*all=1[^"]*)"', first).group(1))
    assert "since=" in older_link
    assert "New since your last visit" in text_of(client.get(older_link))


def test_a_since_in_the_future_or_garbled_is_ignored(client, db, reader):
    reader.whats_new_seen_at = NOW - timedelta(days=2)
    db.commit()
    _note(db, "fresh", published_at=NOW - timedelta(hours=1))
    future = (NOW + timedelta(days=5)).isoformat()
    assert "New since your last visit" in text_of(client.get(URL, query_string={"since": future}))
    assert client.get(URL, query_string={"since": "yesterday"}).status_code == 200


def test_a_blank_line_with_spaces_still_splits_paragraphs(client, db, reader):
    _note(db, "spaced", published_at=NOW - timedelta(hours=1), body="First\n  \t\nSecond")
    raw = client.get(URL).get_data(as_text=True)
    assert "<p>First</p>" in raw and "<p>Second</p>" in raw
