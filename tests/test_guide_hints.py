"""The hints at the dead ends: why entries or targets are missing, and who can fix it (database required)."""

from __future__ import annotations

from datetime import date

import pytest
from conftest import post

from tracker.models import Group

ENTRIES_TEXT = "No sites yet, so entries cannot be recorded."
OWNER_TEXT = "Add at least one on the Sites tab."
EDITOR_TEXT = "The tracker Owner adds them on the Sites tab."
REPORT_TEXT = "Add at least one site so people can record entries."
TARGETS_TEXT = "No weekly targets yet. Enter below how many devices you plan to complete each week."


@pytest.fixture
def tracker(tracker_factory):
    return tracker_factory(group_label="Site", first_week_ending=date(2026, 9, 4), last_week_ending=date(2026, 12, 25))


def page(client, url: str) -> str:
    response = client.get(url)
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_entries_hint_for_an_editor(client, db, logged_in_user, grant, tracker):
    grant(logged_in_user, tracker, "editor")
    html = page(client, f"/trackers/{tracker.id}/entries")
    assert ENTRIES_TEXT in html and EDITOR_TEXT in html
    assert "Add sites" not in html


def test_entries_hint_for_an_owner_links_to_groups(client, db, logged_in_user, grant, tracker):
    grant(logged_in_user, tracker, "owner")
    html = page(client, f"/trackers/{tracker.id}/entries")
    assert ENTRIES_TEXT in html and OWNER_TEXT in html
    assert f'href="/trackers/{tracker.id}/groups"' in html and "Add sites" in html


def test_retired_only_group_counts_as_none(client, db, logged_in_user, grant, tracker):
    grant(logged_in_user, tracker, "editor")
    db.add(Group(tracker_id=tracker.id, name="Old", baseline=0, retired=True))
    db.commit()
    assert ENTRIES_TEXT in page(client, f"/trackers/{tracker.id}/entries")


def test_no_entries_hint_once_a_group_exists(client, db, logged_in_user, grant, tracker):
    grant(logged_in_user, tracker, "editor")
    db.add(Group(tracker_id=tracker.id, name="Site A", baseline=0))
    db.commit()
    assert "guide-hint" not in page(client, f"/trackers/{tracker.id}/entries")


@pytest.mark.parametrize("view", ["new", "classic"])
@pytest.mark.parametrize("role, shown", [("owner", True), ("editor", False), ("viewer", False)])
def test_report_hint_only_for_owners(client, db, logged_in_user, grant, tracker, view, role, shown):
    grant(logged_in_user, tracker, role)
    html = page(client, f"/trackers/{tracker.id}/report?view={view}")
    assert (REPORT_TEXT in html) is shown


def test_targets_hint_until_a_target_is_set(client, db, logged_in_user, grant, tracker):
    grant(logged_in_user, tracker, "editor")
    assert TARGETS_TEXT in page(client, f"/trackers/{tracker.id}/targets")
    response = post(client, f"/trackers/{tracker.id}/targets", {"target-2026-09-04": "5"})
    assert response.status_code == 302
    assert "guide-hint" not in page(client, f"/trackers/{tracker.id}/targets")


def test_archived_tracker_shows_no_hints(client, db, logged_in_user, grant, tracker):
    grant(logged_in_user, tracker, "owner")
    tracker.status = "archived"
    db.commit()
    for path in ("entries", "report?view=new", "report?view=classic", "targets"):
        assert "guide-hint" not in page(client, f"/trackers/{tracker.id}/{path}"), path
