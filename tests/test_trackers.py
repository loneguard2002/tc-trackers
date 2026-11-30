"""Trackers, settings, groups, roles and the home page (database required)."""

import html as html_lib
import json
import re
from datetime import date, time, timedelta

from sqlalchemy import select

from tests.conftest import post
from tracker.engine.weeks import week_ending_for
from tracker.models import AuditLog, CompletionEntry, Group, ReportInput, Risk, Tracker, TrackerRole, Week
from tracker.trackers import load_engine_inputs, tracker_summary

SETTINGS = {
    "name": "Rollout",
    "unit_label": "thin clients",
    "group_label": "Location",
    "description": "",
    "week_ending_weekday": "4",
    "start_date": "2026-09-02",
    "last_week_ending": "2026-12-25",
    "target_completion": "2026-12-18",
    "completed_before_first": "0",
    "moving_average_weeks": "3",
}


def make_group(db, tracker, name="Site A", baseline=40, **kw):
    group = Group(tracker_id=tracker.id, name=name, baseline=baseline, **kw)
    db.add(group)
    db.commit()
    return group


def add_entry(db, tracker, group, entry_date, quantity, week_ending):
    db.add(
        CompletionEntry(
            tracker_id=tracker.id, group_id=group.id, entry_date=entry_date, quantity=quantity, week_ending=week_ending
        )
    )
    db.commit()


def audit_actions(db, tracker_id):
    return [a for a in db.scalars(select(AuditLog).where(AuditLog.tracker_id == tracker_id).order_by(AuditLog.id))]


def test_admin_creates_tracker_without_a_role(client, logged_in_admin, db, labels_form):
    response = post(client, "/trackers/new", {**SETTINGS, **labels_form})
    assert response.status_code == 302
    tracker = db.scalars(select(Tracker)).one()
    assert db.get(TrackerRole, (logged_in_admin.id, tracker.id)) is None
    assert any(a.action == "tracker_created" for a in audit_actions(db, tracker.id))


def test_non_admin_cannot_create_tracker(client, logged_in_user):
    assert client.get("/trackers/new").status_code == 403
    assert post(client, "/trackers/new", SETTINGS).status_code == 403


def test_first_week_snaps_to_week_ending_day(client, logged_in_admin, db, labels_form):
    post(client, "/trackers/new", {**SETTINGS, **labels_form})  # Wednesday 2 Sep 2026, Friday week-ending
    assert db.scalars(select(Tracker)).one().first_week_ending == date(2026, 9, 4)


def test_last_week_beyond_two_years_rejected(client, logged_in_admin, db, labels_form):
    response = post(client, "/trackers/new", {**SETTINGS, **labels_form, "last_week_ending": "2028-09-01"})
    assert response.status_code == 400 and b"104 weeks (2 years)" in response.data
    assert db.scalars(select(Tracker)).first() is None


def test_a_two_year_tracker_is_created(client, logged_in_admin, db, labels_form):
    post(client, "/trackers/new", {**SETTINGS, **labels_form, "last_week_ending": "2028-08-25"})
    assert db.scalars(select(Tracker)).one().last_week_ending == date(2028, 8, 25)


def test_weekday_change_refused_with_entries(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    group = make_group(db, tracker)
    add_entry(db, tracker, group, date(2026, 9, 1), 3, date(2026, 9, 4))
    response = post(client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "week_ending_weekday": "3"})
    assert response.status_code == 400
    assert b"The week-ending day cannot change once entries exist." in response.data
    db.refresh(tracker)
    assert tracker.week_ending_weekday == 4


def test_settings_saved_and_audited(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    response = post(client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "name": "Renamed"})
    assert response.status_code == 302
    db.refresh(tracker)
    assert tracker.name == "Renamed"
    assert any(a.action == "settings_updated" and "name" in a.detail for a in audit_actions(db, tracker.id))


def test_settings_refuse_range_excluding_entries(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    group = make_group(db, tracker)
    add_entry(db, tracker, group, date(2026, 12, 20), 3, date(2026, 12, 25))
    response = post(
        client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "last_week_ending": "2026-12-11"}
    )
    assert response.status_code == 400
    assert b"outside the new week range" in response.data


def test_settings_page_lines_follow_the_tracker(client, logged_in_admin, db, tracker_factory, monkeypatch):
    from tracker.trackers import views

    class Monday14September(date):
        """The day after the two recorded weeks, so the forecast windows do not move with the real date."""

        @classmethod
        def today(cls):
            return date(2026, 9, 14)

    monkeypatch.setattr(views, "date", Monday14September)
    tracker = tracker_factory()
    group = make_group(db, tracker, baseline=100)
    add_entry(db, tracker, group, date(2026, 9, 1), 10, date(2026, 9, 4))
    add_entry(db, tracker, group, date(2026, 9, 8), 20, date(2026, 9, 11))
    html = client.get(f"/trackers/{tracker.id}/settings").get_data(as_text=True)
    assert "Reads as <strong>30 of 100 <span data-live-unit>devices</span></strong>" in html
    assert "<strong data-live-groups>Locations</strong>" in html
    # Entries exist, so the day buttons are locked and the saved day is sent in a hidden field.
    assert 'value="4" checked disabled' in html and '<input type="hidden" name="week_ending_weekday" value="4">' in html
    forecasts = json.loads(html_lib.unescape(re.search(r'data-forecasts="([^"]*)"', html).group(1)))
    assert sorted(forecasts, key=int) == [str(n) for n in range(1, 13)]
    # Each period averages at most that many complete weeks, oldest first, starting from the recorded 10 and 20.
    assert all(len(forecasts[str(n)]["window"]) <= n for n in range(1, 13))
    assert forecasts["12"]["window"][:2] == [10, 20]
    assert "Off. The report goes out only when someone sends it from the Email tab." in html


def test_settings_page_names_the_next_send(client, logged_in_admin, db, tracker_factory):
    first = week_ending_for(date.today() - timedelta(days=14), 4)
    tracker = tracker_factory(
        first_week_ending=first,
        last_week_ending=first + timedelta(weeks=8),
        schedule_enabled=True,
        send_time=time(9, 30),
        send_timezone="Europe/Zurich",
    )
    html = client.get(f"/trackers/{tracker.id}/settings").get_data(as_text=True)
    assert "Next send: <strong>" in html and "at 09:30</strong> (Europe/Zurich) to 0 recipients" in html


def test_new_tracker_page_has_no_live_lines(client, logged_in_admin):
    html = client.get("/trackers/new").get_data(as_text=True)
    assert 'name="week_ending_weekday" value="4" checked' in html and "live-line" not in html


def test_editor_cannot_open_settings(client, logged_in_user, db, tracker_factory, grant):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "editor")
    assert client.get(f"/trackers/{tracker.id}/settings").status_code == 404


def test_retire_group_with_remaining_refused(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    group = make_group(db, tracker, baseline=10)
    post(client, f"/trackers/{tracker.id}/groups", {"action": "retire", "group_id": group.id})
    db.refresh(group)
    assert group.retired is False
    page = client.get(f"/trackers/{tracker.id}/groups")
    assert b"Correct the baseline to the deployed figure before retiring this group." in page.data


def test_retire_group_when_fully_deployed(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    group = make_group(db, tracker, baseline=10)
    add_entry(db, tracker, group, date(2026, 9, 1), 10, date(2026, 9, 4))
    post(client, f"/trackers/{tracker.id}/groups", {"action": "retire", "group_id": group.id})
    db.refresh(group)
    assert group.retired is True


def test_baseline_change_audited(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    group = make_group(db, tracker, baseline=10)
    post(
        client,
        f"/trackers/{tracker.id}/groups",
        {"action": "update", "group_id": group.id, "name": "Site A", "baseline": "12", "ready_not_complete": "0"},
    )
    db.refresh(group)
    assert group.baseline == 12
    rows = [a for a in audit_actions(db, tracker.id) if a.action == "baseline_changed"]
    assert rows[0].detail == {"baseline": [10, 12]}


def test_create_rename_and_reorder_groups(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    url = f"/trackers/{tracker.id}/groups"
    post(client, url, {"action": "create", "name": "Site A", "baseline": "10"})
    post(client, url, {"action": "create", "name": "Site B", "baseline": "20"})
    post(client, url, {"action": "create", "name": "Site B", "baseline": "5"})  # duplicate name refused
    first, second = db.scalars(select(Group).order_by(Group.sort_order, Group.id)).all()
    assert (first.name, second.name) == ("Site A", "Site B")
    post(client, url, {"action": "down", "group_id": first.id})
    db.expire_all()
    assert [g.name for g in db.scalars(select(Group).order_by(Group.sort_order, Group.id))] == ["Site B", "Site A"]
    post(client, url, {"action": "update", "group_id": first.id, "name": "Site C", "baseline": "10"})
    db.refresh(first)
    assert first.name == "Site C"


def test_editor_can_edit_snapshot_not_baseline(client, logged_in_user, db, tracker_factory, grant):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "editor")
    group = make_group(db, tracker, baseline=10)
    post(
        client,
        f"/trackers/{tracker.id}/groups",
        {
            "action": "update",
            "group_id": group.id,
            "name": "Hacked",
            "baseline": "99",
            "ready_not_complete": "4",
            "planned_completion": "2026-11-06",
            "rag": "Amber",
            "comment": "Stock late",
        },
    )
    db.refresh(group)
    assert (group.baseline, group.name) == (10, "Site A")
    assert (group.ready_not_complete, group.rag, group.comment) == (4, "Amber", "Stock late")
    assert group.planned_completion == date(2026, 11, 6)
    assert post(client, f"/trackers/{tracker.id}/groups", {"action": "retire", "group_id": group.id}).status_code == 403
    assert (
        post(client, f"/trackers/{tracker.id}/groups", {"action": "create", "name": "X", "baseline": "1"}).status_code
        == 403
    )


def test_groups_page_is_a_table_with_row_actions(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    first = make_group(db, tracker, baseline=10)
    second = make_group(db, tracker, name="Site B", baseline=5)
    add_entry(db, tracker, first, date(2026, 9, 1), 4, date(2026, 9, 4))
    url = f"/trackers/{tracker.id}/groups"
    html = client.get(url).get_data(as_text=True)
    assert f'href="{url}/new"' in html
    assert f'href="{url}/{first.id}"' in html and f'href="{url}/{second.id}"' in html
    assert html.count('value="delete"') == 1  # Site A has completions, so only Site B can be deleted
    assert "Cannot delete Site A" in html
    assert 'name="baseline"' not in html  # editing has its own page


def test_groups_page_shows_progress_totals_and_retired_in_the_one_table(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    first = make_group(db, tracker, baseline=10, rag="Red", ready_not_complete=2, sort_order=1)
    make_group(db, tracker, name="Site B", baseline=30, sort_order=2)
    make_group(db, tracker, name="Old site", baseline=0, retired=True, sort_order=3)
    add_entry(db, tracker, first, date(2026, 9, 1), 4, date(2026, 9, 4))
    html = client.get(f"/trackers/{tracker.id}/groups").get_data(as_text=True)
    # One locations table; the other is the role guide in the pop-up beside the tracker's tabs.
    assert html.count("<table") - html.count("role-guide-table") == 1 and "Retired locations (" not in html
    assert html.index("Site A") < html.index("Site B") < html.index("Old site")  # the owner's order, retired in place
    assert 'data-status="retired"' in html and 'data-status="active"' in html
    assert "rag-dot rag-dot-red" in html and "4 of 10" in html
    assert '<th scope="row">All active locations</th>' in html and "4 of 40" in html
    assert "Retire once nothing remains" in html  # both active groups still have work left
    assert "Showing 3 of 3 locations · 2 active" in html


def test_groups_page_controls_stay_hidden_without_javascript(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    make_group(db, tracker, sort_order=1)
    make_group(db, tracker, name="Site B", sort_order=2)
    html = client.get(f"/trackers/{tracker.id}/groups").get_data(as_text=True)
    assert 'data-search-for="groups-table"' in html and 'data-search-for="groups-table" hidden' in html
    assert 'data-status-for="groups-table" hidden' in html
    assert 'data-show-when-reordered="groups-table" hidden' in html  # the note
    assert html.count("data-hide-when-reordered") == 4  # Up and Down on both rows, shown without JavaScript
    assert 'class="sort-button" data-sort="name" hidden' in html


def test_a_group_action_returns_to_the_view_it_came_from(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    group = make_group(db, tracker, baseline=0)
    url = f"/trackers/{tracker.id}/groups"
    view = "?filter=active&q=site&sort=-progress&page=2&size=50&evil=1"
    response = post(client, url, {"action": "retire", "group_id": group.id, "view": view})
    assert response.headers["Location"] == f"{url}?filter=active&q=site&sort=-progress&page=2&size=50"
    response = post(client, url, {"action": "unretire", "group_id": group.id})
    assert response.headers["Location"] == url


def test_move_skips_retired_groups(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    first = make_group(db, tracker, sort_order=1)
    make_group(db, tracker, name="Retired", baseline=0, retired=True, sort_order=2)
    make_group(db, tracker, name="Site C", sort_order=3)
    post(client, f"/trackers/{tracker.id}/groups", {"action": "down", "group_id": first.id})
    db.expire_all()
    names = [g.name for g in db.scalars(select(Group).order_by(Group.sort_order, Group.id)) if not g.retired]
    assert names == ["Site C", "Site A"]


def test_add_group_page(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    url = f"/trackers/{tracker.id}/groups/new"
    page = client.get(url)
    assert page.status_code == 200 and b'name="baseline"' in page.data
    assert post(client, url, {"name": "Site A", "baseline": "-1"}).status_code == 400
    assert post(client, url, {"name": "Site A", "baseline": "10", "starting_completed": "2"}).status_code == 302
    group = db.scalars(select(Group)).one()
    assert (group.name, group.baseline, group.starting_completed) == ("Site A", 10, 2)
    response = post(client, url, {"name": "Site A", "baseline": "3"})
    assert response.status_code == 400 and b"A group with that name already exists." in response.data


def test_edit_group_page(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    group = make_group(db, tracker, baseline=10)
    url = f"/trackers/{tracker.id}/groups/{group.id}"
    page = client.get(url)
    assert page.status_code == 200
    assert b'value="Site A"' in page.data and b'aria-current="page"' in page.data
    form = {"name": "Site Z", "baseline": "12", "starting_completed": "1", "ready_not_complete": "3", "rag": "Amber"}
    assert post(client, url, {**form, "planned_completion": "not a date"}).status_code == 400
    assert post(client, url, {**form, "planned_completion": "2026-11-06", "comment": "Late"}).status_code == 302
    db.refresh(group)
    assert (group.name, group.baseline, group.starting_completed, group.ready_not_complete) == ("Site Z", 12, 1, 3)
    assert (group.rag, group.comment, group.planned_completion) == ("Amber", "Late", date(2026, 11, 6))
    assert client.get(f"/trackers/{tracker.id}/groups/999999").status_code == 404


def test_editor_edit_group_page_changes_status_only(client, logged_in_user, db, tracker_factory, grant):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "editor")
    group = make_group(db, tracker, baseline=10)
    url = f"/trackers/{tracker.id}/groups/{group.id}"
    page = client.get(url)
    assert page.status_code == 200 and b'name="baseline"' not in page.data
    post(client, url, {"name": "Hacked", "baseline": "99", "ready_not_complete": "4", "rag": "Red"})
    db.refresh(group)
    assert (group.name, group.baseline, group.ready_not_complete, group.rag) == ("Site A", 10, 4, "Red")
    assert client.get(f"/trackers/{tracker.id}/groups/new").status_code == 404
    assert 'value="delete"' not in client.get(f"/trackers/{tracker.id}/groups").get_data(as_text=True)


def test_delete_group(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    used = make_group(db, tracker, baseline=10)
    unused = make_group(db, tracker, name="Site B", baseline=5)
    add_entry(db, tracker, used, date(2026, 9, 1), 4, date(2026, 9, 4))
    risk = Risk(tracker_id=tracker.id, ref="R1", group_id=unused.id)
    db.add(risk)
    db.commit()
    url = f"/trackers/{tracker.id}/groups"
    page = post(client, url, {"action": "delete", "group_id": used.id}, follow_redirects=True)
    assert b"has completions recorded, so it cannot be deleted" in page.data
    post(client, url, {"action": "delete", "group_id": unused.id})
    db.expire_all()
    assert [grp.name for grp in db.scalars(select(Group))] == ["Site A"]
    assert db.get(Risk, risk.id).group_id is None
    assert any(a.action == "group_deleted" for a in audit_actions(db, tracker.id))


def test_editor_cannot_delete_group(client, logged_in_user, db, tracker_factory, grant):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "editor")
    group = make_group(db, tracker, baseline=10)
    assert post(client, f"/trackers/{tracker.id}/groups", {"action": "delete", "group_id": group.id}).status_code == 403
    assert db.get(Group, group.id) is not None


def test_viewer_cannot_open_groups(client, logged_in_user, db, tracker_factory, grant):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "viewer")
    assert client.get(f"/trackers/{tracker.id}/groups").status_code == 404


def test_countdown_plan_is_the_targets_due_by_the_report_week():
    from types import SimpleNamespace

    from tracker.engine.calc import build_week_rows
    from tracker.engine.weeks import week_endings
    from tracker.trackers.views import _plan_fraction

    weeks = week_endings(date(2026, 9, 4), date(2026, 11, 6))
    rows = build_week_rows(weeks, {w: 10 for w in weeks}, {}, 200, 0, 3, weeks[3], 4)
    headline = SimpleNamespace(total_scope=200, report_week=weeks[3])
    assert _plan_fraction(rows, headline) == 0.2  # four weeks of 10 out of 200
    gappy = build_week_rows(weeks, {w: 10 for w in weeks[1:]}, {}, 200, 0, 3, weeks[3], 4)
    assert _plan_fraction(gappy, headline) is None  # a week with no target: no full plan to compare with
    assert _plan_fraction(rows, SimpleNamespace(total_scope=0, report_week=weeks[3])) is None


def test_countdown_ring_shades_the_shortfall_and_ticks_the_plan():
    from tracker.trackers.views import _ring

    behind = _ring(0.16, 0.59)
    assert behind["short"] > 0 and behind["short_offset"] == round(-behind["c"] * 0.16, 1) and not behind["ahead"]
    assert behind["done"] == round(behind["c"] * 0.16, 1)
    ahead = _ring(0.72, 0.6)
    assert ahead["short"] == 0 and ahead["ahead"]
    quarter = _ring(0.1, 0.25)["tick"]  # the ring starts at twelve o'clock, so a quarter is at three o'clock
    assert (quarter["x1"], quarter["y1"], quarter["x2"], quarter["y2"]) == (94.0, 56.0, 111.0, 56.0)
    assert _ring(0.3, None)["tick"] is None and _ring(0.3, None)["short"] == 0


def test_countdown_timeline_marks_a_late_forecast_and_months():
    from tracker.trackers.views import TIMELINE_PAD, TIMELINE_WIDTH, _timeline

    start, today, last = date(2026, 9, 28), date(2026, 11, 24), date(2027, 1, 1)
    late = _timeline(start, today, date(2027, 1, 3), date(2027, 8, 1), last)
    assert TIMELINE_PAD < late["today"] < late["target"] < late["forecast"] < TIMELINE_WIDTH - TIMELINE_PAD
    assert late["late"] == {"x": late["target"], "width": round(late["forecast"] - late["target"], 1)}
    # Eleven months: every other month is labelled. A short line labels every month.
    assert [label for _, label in late["months"]][:3] == ["Oct", "", "Dec"]
    early = _timeline(start, today, date(2027, 1, 3), date(2026, 12, 20), last)
    assert early["late"] is None and early["forecast"] < early["target"]
    assert [label for _, label in early["months"]] == ["Oct", "Nov", "Dec", "Jan"]
    unknown = _timeline(start, today, None, None, last)
    assert unknown["target"] is None and unknown["forecast"] is None
    # A forecast years away keeps the month labels to about ten, so they never touch.
    far = _timeline(start, today, date(2027, 1, 3), date(2030, 6, 1), last)
    assert len([label for _, label in far["months"] if label]) <= 10


def test_an_owner_without_archive_trackers_cannot_archive(client, logged_in_user, tracker_factory, grant):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    assert post(client, f"/trackers/{tracker.id}/archive").status_code == 403
    assert 'id="archive"' not in client.get(f"/trackers/{tracker.id}/settings").get_data(as_text=True)


def test_archive_trackers_lets_an_owner_archive(client, logged_in_user, db, tracker_factory, grant, give_set):
    give_set(["archive_trackers"], user=logged_in_user)
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    settings = client.get(f"/trackers/{tracker.id}/settings").get_data(as_text=True)
    assert 'id="archive"' in settings and f'action="/trackers/{tracker.id}/archive"' in settings
    assert post(client, f"/trackers/{tracker.id}/archive").status_code == 302
    db.refresh(tracker)
    assert tracker.status == "archived"
    entry = db.scalar(select(AuditLog).where(AuditLog.tracker_id == tracker.id, AuditLog.action == "tracker_archived"))
    assert entry.user_id == logged_in_user.id


def test_archive_trackers_needs_the_owner_role_too(client, logged_in_user, db, tracker_factory, grant, give_set):
    give_set(["archive_trackers"], user=logged_in_user)
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "editor")
    assert post(client, f"/trackers/{tracker.id}/archive").status_code == 404  # below Owner, as on every Owner page
    db.refresh(tracker)
    assert tracker.status == "active"


def test_archived_tracker_refuses_changes(client, logged_in_admin, db, tracker_factory, user_factory, labels_form):
    tracker = tracker_factory(status="archived")
    group = make_group(db, tracker, baseline=10)
    other = user_factory()
    follow = {"follow_redirects": True}
    page = post(client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "name": "Changed"}, **follow)
    assert b"This tracker is archived." in page.data
    page = post(
        client,
        f"/trackers/{tracker.id}/groups",
        {"action": "update", "group_id": group.id, "baseline": "50", "name": "Site A"},
        **follow,
    )
    assert b"This tracker is archived." in page.data
    post(client, f"/trackers/{tracker.id}/groups", {"action": "create", "name": "New", "baseline": "1"})
    page = post(client, f"/trackers/{tracker.id}/roles", {"user_id": other.id, "role": "viewer"}, **follow)
    assert b"This tracker is archived." in page.data
    db.expire_all()
    assert db.get(Tracker, tracker.id).name == "Test tracker"
    assert db.get(Group, group.id).baseline == 10
    assert len(db.scalars(select(Group)).all()) == 1
    assert db.get(TrackerRole, (other.id, tracker.id)) is None


def test_roles_page_admin_only(client, logged_in_user, tracker_factory, grant):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    assert client.get(f"/trackers/{tracker.id}/roles").status_code == 403


def test_admin_sets_and_removes_roles_audited(client, logged_in_admin, db, tracker_factory, user_factory):
    tracker, member = tracker_factory(), user_factory(full_name="Member One")
    url = f"/trackers/{tracker.id}/roles"
    assert b"Member One" in client.get(url).data
    post(client, url, {"user_id": member.id, "role": "viewer"})
    assert db.get(TrackerRole, (member.id, tracker.id)).role == "viewer"
    post(client, url, {"user_id": member.id, "role": "editor"})
    db.expire_all()
    assert db.get(TrackerRole, (member.id, tracker.id)).role == "editor"
    post(client, url, {"user_id": member.id, "role": "remove"})
    db.expire_all()
    assert db.get(TrackerRole, (member.id, tracker.id)) is None
    actions = [a.action for a in audit_actions(db, tracker.id)]
    assert actions == ["role_set", "role_set", "role_removed"]
    assert post(client, url, {"user_id": member.id, "role": "boss"}).status_code == 400


def test_every_role_redirects_to_report(client, logged_in_user, tracker_factory, grant, db):
    tracker = tracker_factory()
    grant(logged_in_user, tracker, "owner")
    assert client.get(f"/trackers/{tracker.id}").headers["Location"].endswith(f"/trackers/{tracker.id}/report")
    role = db.get(TrackerRole, (logged_in_user.id, tracker.id))
    for name in ("viewer", "editor"):
        role.role = name
        db.commit()
        response = client.get(f"/trackers/{tracker.id}")
        assert response.status_code == 302
        assert response.headers["Location"].endswith(f"/trackers/{tracker.id}/report")


# --- Engine data loading -----------------------------------------------------------------------------------------


def test_load_engine_inputs_cuts_off_at_as_of_and_adds_imported(db, tracker_factory):
    tracker = tracker_factory()
    group = make_group(db, tracker, baseline=100, starting_completed=5)
    add_entry(db, tracker, group, date(2026, 9, 1), 3, date(2026, 9, 4))
    add_entry(db, tracker, group, date(2026, 9, 2), 4, date(2026, 9, 4))
    add_entry(db, tracker, group, date(2026, 9, 9), 8, date(2026, 9, 11))
    db.add(Week(tracker_id=tracker.id, week_ending=date(2026, 9, 4), target=10, imported_actual=2))
    db.commit()
    weeks, targets, actuals, groups, totals = load_engine_inputs(db, tracker, date(2026, 9, 4))
    assert weeks[0] == date(2026, 9, 4) and weeks[-1] == date(2026, 12, 25)
    assert targets[date(2026, 9, 4)] == 10
    assert actuals == {date(2026, 9, 4): 3 + 4 + 2}
    assert totals == {group.id: 7}
    assert groups[0].starting_completed == 5
    _, _, later, _, later_totals = load_engine_inputs(db, tracker, date(2026, 9, 11))
    assert later == {date(2026, 9, 4): 9, date(2026, 9, 11): 8}
    assert later_totals == {group.id: 15}


def test_tracker_summary_uses_default_report_week(db, tracker_factory):
    tracker = tracker_factory()
    group = make_group(db, tracker, baseline=100)
    add_entry(db, tracker, group, date(2026, 9, 3), 10, date(2026, 9, 4))
    add_entry(db, tracker, group, date(2026, 9, 10), 20, date(2026, 9, 11))
    # Today is Wed 9 Sep: latest week-ending passed is Fri 4 Sep; the later entry is not counted.
    headline = tracker_summary(db, tracker, date(2026, 9, 9))
    assert headline.report_week == date(2026, 9, 4)
    assert headline.completed == 10
    # Before the first week-ending: the first week is the report week.
    early = tracker_summary(db, tracker, date(2026, 9, 1))
    assert early.report_week == date(2026, 9, 4)
    assert early.completed == 0


def test_schedule_settings_saved_and_audited(client, logged_in_admin, db, tracker_factory, labels_form):
    from datetime import time

    tracker = tracker_factory()
    data = {**SETTINGS, **labels_form, "schedule_enabled": "1", "send_time": "08:30", "send_timezone": "Europe/Zurich"}
    assert post(client, f"/trackers/{tracker.id}/settings", data).status_code == 302
    db.refresh(tracker)
    assert tracker.schedule_enabled and tracker.send_time == time(8, 30) and tracker.send_timezone == "Europe/Zurich"
    changed = next(a for a in audit_actions(db, tracker.id) if a.action == "settings_updated").detail
    assert {"schedule_enabled", "send_time", "send_timezone"} <= set(changed)


def test_schedule_settings_reject_bad_time_and_zone(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    for bad in ({"send_time": "5pm"}, {"send_timezone": "Mars/Olympus"}):
        assert post(client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, **bad}).status_code == 400
    db.refresh(tracker)
    assert not tracker.schedule_enabled


def test_schedule_settings_refused_when_archived(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory(status="archived")
    post(client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "schedule_enabled": "1"})
    db.refresh(tracker)
    assert not tracker.schedule_enabled


def test_weekday_locked_by_target_only(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    db.add(Week(tracker_id=tracker.id, week_ending=date(2026, 9, 4), target=10))
    db.commit()
    response = post(client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "week_ending_weekday": "3"})
    assert response.status_code == 400
    assert b"The week-ending day cannot change once entries exist." in response.data


def test_weekday_locked_by_imported_actual_only(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    db.add(Week(tracker_id=tracker.id, week_ending=date(2026, 9, 4), imported_actual=5))
    db.commit()
    response = post(client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "week_ending_weekday": "3"})
    assert response.status_code == 400


def test_weekday_locked_by_weekly_input_only(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    db.add(ReportInput(tracker_id=tracker.id, week_ending=date(2026, 9, 4), status="Green"))
    db.commit()
    response = post(client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "week_ending_weekday": "3"})
    assert response.status_code == 400
    assert b"The week-ending day cannot change once entries exist." in response.data


def test_range_check_includes_targets(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    db.add(Week(tracker_id=tracker.id, week_ending=date(2026, 12, 25), target=10))
    db.commit()
    response = post(
        client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "last_week_ending": "2026-12-11"}
    )
    assert response.status_code == 400
    assert b"outside the new week range" in response.data


def test_range_check_includes_weekly_inputs(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    db.add(ReportInput(tracker_id=tracker.id, week_ending=date(2026, 12, 25), status="Amber"))
    db.commit()
    response = post(
        client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "last_week_ending": "2026-12-11"}
    )
    assert response.status_code == 400
    assert b"outside the new week range" in response.data


def test_settings_save_when_data_is_inside_range(client, logged_in_admin, db, tracker_factory, labels_form):
    tracker = tracker_factory()
    db.add(ReportInput(tracker_id=tracker.id, week_ending=date(2026, 9, 11), status="Amber"))
    db.commit()
    response = post(client, f"/trackers/{tracker.id}/settings", {**SETTINGS, **labels_form, "name": "Still fine"})
    assert response.status_code == 302


def test_group_action_with_an_id_that_cannot_exist_is_404(client, logged_in_admin, db, tracker_factory):
    tracker = tracker_factory()
    make_group(db, tracker, baseline=10)
    for big in ("9" * 20, "9" * 5000):
        response = post(client, f"/trackers/{tracker.id}/groups", {"action": "retire", "group_id": big})
        assert response.status_code == 404


def test_every_tracker_tab_has_an_icon(client, logged_in_admin, tracker_factory):
    tracker = tracker_factory(group_label="Datacentre")
    html = client.get(f"/trackers/{tracker.id}/settings").get_data(as_text=True)
    nav = re.search(r'<nav class="tabs" aria-label="Tracker sections">(.*?)</nav>', html, re.S).group(1)
    tabs = re.findall(r'<a class="tab[^"]*"[^>]*>(.*?)</a>', nav, re.S)
    labels = [re.sub(r"<[^>]+>", "", tab).strip() for tab in tabs]
    assert labels == [
        "Report",
        "Entries",
        "Weekly update",
        "Risks",
        "Targets",
        "Datacentres",
        "Email",
        "Settings",
        "Access",
    ]
    assert all(tab.lstrip().startswith('<svg class="icon"') for tab in tabs)
    icon_for = {label: re.search(r"<path d=\"([^\"]+)\"", tab).group(1) for label, tab in zip(labels, tabs)}
    assert len(set(icon_for.values())) == len(icon_for)  # nine different icons
