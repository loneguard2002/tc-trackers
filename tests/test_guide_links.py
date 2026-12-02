"""The "Help with this page" link in the top bar (database)."""

from __future__ import annotations

import re
from html import unescape

from conftest import sign_in

from tracker.guide.content import ADMIN_SECTIONS, NO_HELP_LINK, ROLE_SECTIONS, START_SECTION, step_slug
from tracker.guide.links import help_link, help_topic_url
from tracker.whatsnew.notes import help_topics


def _link(html: str) -> str:
    match = re.search(r'<a class="help-link" href="([^"]+)"', html)
    assert match, "no Help with this page link"
    return unescape(match.group(1))


def test_entries_tab_links_to_recording_for_an_editor(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "editor")
    html = client.get(f"/trackers/{tracker.id}/entries").get_data(as_text=True)
    assert _link(html) == f"/help?section=editor&tracker={tracker.id}#step-record-what-was-completed"


def test_home_links_to_getting_started(client, logged_in_user):
    assert _link(client.get("/").get_data(as_text=True)) == "/help?section=start#step-find-your-trackers"


def test_admin_screen_links_to_its_admin_step(client, db, user_factory, give_set):
    user = user_factory()
    give_set(["manage_lists"], user=user)
    sign_in(client, user)
    html = client.get("/admin/regions").get_data(as_text=True)
    assert _link(html).endswith("#step-keep-the-lists-current")


def test_owner_on_groups_tab_lands_on_a_step_that_exists(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    link = _link(client.get(f"/trackers/{tracker.id}/groups").get_data(as_text=True))
    path, slug = link.split("#")
    assert f'id="{slug}"' in client.get(path).get_data(as_text=True)


def test_every_link_target_exists_on_the_help_page(app, client, db, user_factory, tracker_factory):
    admin = user_factory(is_admin=True)
    tracker = tracker_factory()
    sign_in(client, admin)
    named = {
        endpoint
        for section in (START_SECTION, *ROLE_SECTIONS, *ADMIN_SECTIONS)
        for step in section.steps
        for endpoint in step.endpoints
    } - set(NO_HELP_LINK)
    pages: dict[str, str] = {}
    with app.test_request_context():
        sign_in_user = admin
        for endpoint in sorted(named):
            for role, chosen in ((None, None), ("owner", tracker), ("editor", tracker), ("viewer", tracker)):
                link = help_link(endpoint, sign_in_user, chosen, role)
                assert link, endpoint
                assert "#" in link, endpoint
                path, slug = link.split("#")
                if path not in pages:
                    pages[path] = client.get(path).get_data(as_text=True)
                assert f'id="{slug}"' in pages[path], f"{endpoint}: {link}"


def test_no_link_on_help_or_error_pages(client, logged_in_user):
    assert 'class="help-link"' not in client.get("/help").get_data(as_text=True)
    assert 'class="help-link"' not in client.get("/trackers/999999/entries").get_data(as_text=True)


def test_no_link_when_signed_out(client):
    assert 'class="help-link"' not in client.get("/login").get_data(as_text=True)


def test_tracker_nav_has_no_second_help_link(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "viewer")
    assert "How to use this tracker" not in client.get(f"/trackers/{tracker.id}/report").get_data(as_text=True)


def test_role_page_without_javascript_links_to_its_role_step(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    link = _link(client.get(f"/trackers/{tracker.id}/role-guide").get_data(as_text=True))
    assert link == f"/help?section=owner&tracker={tracker.id}"
    assert "#" not in link


def test_help_topic_url_has_three_shapes(app):
    with app.test_request_context():
        assert help_topic_url("viewer") == "/help?section=viewer#guide-viewer"
        assert help_topic_url("start") == "/help?section=start#guide-start"
        assert help_topic_url("people") == "/help#guide-people"
        assert help_topic_url("step-send-feedback") == "/help?section=start#step-send-feedback"
        owner_step = step_slug(ROLE_SECTIONS[0].steps[0])
        assert help_topic_url(owner_step) == f"/help?section=owner#{owner_step}"
        admin_step = step_slug(ADMIN_SECTIONS[0].steps[0])
        assert help_topic_url(admin_step) == f"/help#{admin_step}"


def test_help_topics_cover_every_section_and_step():
    topics = help_topics()
    for section in (START_SECTION, *ROLE_SECTIONS, *ADMIN_SECTIONS):
        assert section.key in topics
        for step in section.steps:
            assert step_slug(step) in topics


def test_every_help_topic_bookmark_exists_on_the_help_page(app, client, db, user_factory, tracker_factory):
    sign_in(client, user_factory(is_admin=True))
    pages: dict[str, str] = {}
    with app.test_request_context():
        urls = {topic: help_topic_url(topic) for topic in help_topics()}
    for topic, url in urls.items():
        path, anchor = url.split("#")
        if path not in pages:
            pages[path] = client.get(path).get_data(as_text=True)
        assert f'id="{anchor}"' in pages[path], f"{topic}: {url}"


def test_an_unknown_help_topic_goes_to_the_top_of_help_with_a_warning(app, caplog):
    with app.test_request_context():
        assert help_topic_url("step-that-was-renamed") == "/help"
    assert "step-that-was-renamed" in caplog.text
