"""The Help page: who sees what, and the links to it (database)."""

from __future__ import annotations

import pytest
from conftest import browser_sign_in
from test_report_page_browser import RECORDER

from tracker.guide.content import ROLE_SECTIONS, step_slug
from tracker.guide.views import shot_size


def test_help_needs_sign_in(client):
    response = client.get("/help")
    assert response.status_code == 302 and "/login" in response.headers["Location"]


def test_sidebar_has_help_for_everyone(client, logged_in_user):
    html = client.get("/").get_data(as_text=True)
    assert 'href="/help"' in html and "<span>Help</span>" in html


def test_help_with_no_roles_opens_on_getting_started(client, logged_in_user):
    html = client.get("/help").get_data(as_text=True)
    assert 'aria-current="page"' in html and ">Getting started<" in html
    assert 'id="step-find-your-trackers"' in html
    assert "Create the tracker" not in html


def test_getting_started_is_the_first_tab_and_can_be_asked_for(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    html = client.get("/help?section=start").get_data(as_text=True)
    assert html.index(">Getting started<") < html.index(">Owner<")
    assert 'id="step-send-feedback"' in html


def test_every_shown_step_has_its_bookmark(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    html = client.get("/help?section=owner").get_data(as_text=True)
    for step in ROLE_SECTIONS[0].steps:
        assert f'id="{step_slug(step)}"' in html


def test_steps_show_their_list(client, logged_in_user):
    html = client.get("/help?section=owner").get_data(as_text=True)
    assert "<strong>Who sees it</strong>" in html
    assert "Nothing is saved until you press Create tracker." in html


def test_pictures_carry_their_size(client, logged_in_user):
    html = client.get("/help?section=owner").get_data(as_text=True)
    width, height = shot_size("owner-groups")
    assert f'width="{width}" height="{height}"' in html


def test_help_opens_on_the_highest_role(client, logged_in_user, grant, tracker_factory):
    grant(logged_in_user, tracker_factory(name="First"), "editor")
    grant(logged_in_user, tracker_factory(name="Second"), "viewer")
    html = client.get("/help").get_data(as_text=True)
    assert "Editor: the weekly routine" in html
    assert "Record what was completed" in html


def test_help_from_a_tracker_uses_its_label(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory(group_label="Site")
    grant(logged_in_user, tracker, "owner")
    html = client.get(f"/help?tracker={tracker.id}").get_data(as_text=True)
    assert "Add the sites" in html and "Sites tab" in html
    assert f"tracker={tracker.id}" in html and "section=editor" in html


@pytest.mark.parametrize("value", ["other", "999999", "abc"])
def test_help_ignores_a_tracker_you_cannot_open(client, logged_in_user, grant, tracker_factory, value):
    other = tracker_factory(name="Secret Tracker Name", group_label="Site")
    mine = tracker_factory(name="Mine")
    grant(logged_in_user, mine, "owner")
    arg = other.id if value == "other" else value
    response = client.get(f"/help?tracker={arg}")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "groups" in html and "Secret Tracker Name" not in html and "sites" not in html


def test_permission_steps_say_what_they_need(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    html = client.get("/help?section=owner").get_data(as_text=True)
    assert "Needs the Create trackers permission" in html
    assert "Needs the Manage teams permission" in html


def test_admin_parts_follow_permissions(client, db, user_factory, give_set):
    from conftest import sign_in

    user = user_factory()
    give_set(["manage_teams"], user=user)
    sign_in(client, user)
    html = client.get("/help").get_data(as_text=True)
    assert "People and teams" in html and "Arrange teams" in html
    assert "Approve and manage people" not in html
    assert "Email settings" not in html and "Administrators only" not in html

    admin = user_factory(is_admin=True)
    sign_in(client, admin)
    html = client.get("/help").get_data(as_text=True)
    for heading in ("People and teams", "Lists", "Trackers", "Application", "Administrators only"):
        assert f">{heading}<" in html


def test_create_teams_step_needs_both_permissions(client, db, user_factory, give_set):
    from conftest import sign_in

    only_create = user_factory()
    give_set(["create_teams"], user=only_create)
    sign_in(client, only_create)
    assert "Create teams" not in client.get("/help").get_data(as_text=True)

    both = user_factory()
    give_set(["create_teams", "manage_teams"], user=both)
    sign_in(client, both)
    assert "Create teams" in client.get("/help").get_data(as_text=True)


def test_archive_step_says_owner_only(client, db, user_factory, give_set):
    from conftest import sign_in

    user = user_factory()
    give_set(["archive_trackers"], user=user)
    sign_in(client, user)
    assert "Only on trackers you are Owner of." in client.get("/help").get_data(as_text=True)


def test_tracker_nav_links_to_help(client, logged_in_user, grant, tracker_factory):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "viewer")
    html = client.get(f"/trackers/{tracker.id}/report").get_data(as_text=True)
    start = html.index('<p class="tracker-role">')
    line = html[start : html.index("</p>", start)]
    assert "How to use this tracker" not in line
    assert '<a class="help-link"' in html and "Help with this page" in html


def test_steps_show_their_screenshot(client, logged_in_user):
    html = client.get("/help?section=owner").get_data(as_text=True)
    start = html.index("<img", html.index('id="guide-owner"'))
    tag = html[start : html.index(">", start)]
    assert 'src="/static/guide/owner-groups.png"' in html
    assert 'alt="Screenshot: Add the groups"' in html
    assert 'class="guide-shot"' in tag and 'loading="lazy"' in tag


def test_admin_pictures_follow_permissions(client, db, user_factory, give_set):
    from conftest import sign_in

    user = user_factory()
    give_set(["manage_teams"], user=user)
    sign_in(client, user)
    html = client.get("/help").get_data(as_text=True)
    assert 'src="/static/guide/admin-teams.png"' in html
    assert 'alt="Screenshot: Arrange teams"' in html
    assert "admin-users.png" not in html and "admin-smtp.png" not in html

    admin = user_factory(is_admin=True)
    sign_in(client, admin)
    assert 'src="/static/guide/admin-permsets.png"' in client.get("/help").get_data(as_text=True)


def test_no_admin_pictures_without_permissions(client, logged_in_user):
    html = client.get("/help").get_data(as_text=True)
    assert "/static/guide/admin-" not in html


def test_stuck_list_is_always_shown(client, logged_in_user):
    html = client.get("/help").get_data(as_text=True)
    assert "Stuck?" in html and "The Entries tab has no form." in html


@pytest.mark.browser
def test_help_page_fits_a_phone_and_has_no_errors(page, live_server, user_factory):
    user = user_factory(is_admin=True)
    page.set_viewport_size({"width": 390, "height": 844})
    page.add_init_script(RECORDER)
    browser_sign_in(page, live_server, user)
    page.goto(f"{live_server}/help")
    page.wait_for_selector("h1")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert page.evaluate("window.__csp") == []
    assert page.evaluate("window.__errors") == []
