"""Report model, charts and the live report page. Engine-level and chart tests need no database."""

from __future__ import annotations

import base64
import re
from datetime import date, timedelta
from html import unescape
from pathlib import Path
from types import SimpleNamespace

import pytest
from report_helpers import FRIDAY, WEEKS, sample_rows, synthetic_report

from tracker.engine.calc import WeekRow, build_week_rows
from tracker.formatting import fmt_dash, fmt_date, fmt_num, fmt_pct, fmt_plural, fmt_rate
from tracker.lists.catalogue import set_tracker_regions
from tracker.models import CompletionEntry, Group, ReportInput, Risk, Week
from tracker.report.build import build_report, current_report_week, default_report_week, select_top_risks
from tracker.report.chart_data import chart_payload
from tracker.report.charts import (
    PALETTE,
    _series,
    actual_series,
    chart_series,
    cumulative_chart,
    remaining_chart,
    weekly_chart,
)
from tracker.report.render import render_print_html

STUB_USER = SimpleNamespace(id=0, is_admin=False, full_name="Test User")
BADGE_IN_PROGRESS = '<span class="badge badge-info">In progress</span>'


# --- Charts and formatting (no database) ----------------------------------------------------------------------


def test_charts_return_svg_and_png():
    rows = sample_rows()
    for make in (
        lambda f: remaining_chart(rows, "devices", f),
        lambda f: weekly_chart(rows, f),
        lambda f: cumulative_chart(rows, f),
    ):
        assert b"<svg" in make("svg")
        assert make("png").startswith(b"\x89PNG")


def test_charts_render_with_no_rows_and_with_all_none():
    empty = [WeekRow(w, None, None, None, None, None, None, None, None, None, None, "future") for w in WEEKS]
    for rows in ([], empty):
        for data in (remaining_chart(rows, "devices", "svg"), weekly_chart(rows, "svg"), cumulative_chart(rows, "svg")):
            assert b"<svg" in data
        assert remaining_chart(rows, "devices", "png").startswith(b"\x89PNG")


def test_chart_rejects_unknown_format():
    with pytest.raises(ValueError):
        weekly_chart(sample_rows(), "gif")


def _points(rows, values):
    return [(r.week_ending, v) for r, v in zip(rows, values) if v is not None]


def test_chart_series_aligns_with_rows():
    rows = sample_rows()
    series = chart_series(rows)
    assert set(series) == {
        "planned_remaining",
        "actual_remaining",
        "forecast_remaining",
        "target",
        "actual",
        "cum_target",
        "cum_actual",
    }
    assert all(len(values) == len(rows) for values in series.values())


def test_chart_series_matches_the_matplotlib_series():
    rows = sample_rows()
    series = chart_series(rows)
    for key in ("planned_remaining", "target", "actual", "cum_target"):
        assert _points(rows, series[key]) == list(zip(*_series(rows, key)))
    for key in ("actual_remaining", "cum_actual"):
        assert _points(rows, series[key]) == list(zip(*actual_series(rows, key)))


def test_chart_series_forecast_starts_at_the_last_complete_week():
    rows = sample_rows()
    forecast = chart_series(rows)["forecast_remaining"]
    last_complete = max(i for i, r in enumerate(rows) if r.moving_average is not None)
    assert all(v is None for v in forecast[:last_complete])
    assert forecast[last_complete] == rows[last_complete].forecast_remaining


def test_chart_payload_shape():
    rows = sample_rows()
    payload = chart_payload(SimpleNamespace(unit_label="devices"), rows)
    assert payload["palette"] == {"plan": "#888888", "actual": "#2c7be5", "forecast": "#d39e00"} == PALETTE
    assert payload["weeks"] == [w.isoformat() for w in WEEKS]
    assert payload["unit_label"] == "devices"
    assert payload["series"] == chart_series(rows)


def test_formatting_filters():
    assert fmt_pct(0.374) == "37%" and fmt_pct(None) == "–"
    assert fmt_rate(33.333) == "33.3" and fmt_rate(None) == "–"
    assert fmt_date(date(2026, 10, 16)) == "16 Oct 2026" and fmt_date(date(2026, 10, 6)) == "06 Oct 2026"
    assert fmt_date(None) == "–" and fmt_dash("") == "–" and fmt_dash(0) == "0"


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Location", "Locations"),
        ("Locations", "Locations"),
        ("Country", "Countries"),
        ("Day", "Days"),
        ("Branch", "Branches"),
        ("Box", "Boxes"),
        ("SITE", "SITES"),
        (" Desk ", "Desks"),
        ("", ""),
    ],
)
def test_plural_filter(label, expected):
    assert fmt_plural(label) == expected


def test_filters_registered_in_app(app):
    assert {"pct", "rate", "fdate", "dash", "data_uri", "plural"} <= set(app.jinja_env.filters)


def test_csp_allows_data_images(client):
    assert "img-src 'self' data:" in client.get("/healthz").headers["Content-Security-Policy"]


def test_top_risks_order():
    def risk(ref, rag, target, status="Open"):
        return SimpleNamespace(ref=ref, rag=rag, target_date=target, status=status)

    risks = [
        risk("R1", "Amber", date(2026, 9, 1)),
        risk("R2", "Red", date(2026, 12, 1)),
        risk("R3", "Green", date(2026, 9, 1)),
        risk("R4", None, date(2026, 9, 1)),
        risk("R5", "Red", None),
        risk("R6", "Red", date(2026, 10, 1), status="Closed"),
        risk("R7", "Red", date(2026, 12, 1)),
    ]
    assert [r.ref for r in select_top_risks(risks)] == ["R2", "R7", "R5"]
    assert [r.ref for r in select_top_risks(risks[:5] + [risks[6]], limit=10)][:5] == ["R2", "R7", "R5", "R1", "R3"]


def test_default_report_week_pure():
    tracker = SimpleNamespace(first_week_ending=WEEKS[0], last_week_ending=WEEKS[-1])
    assert default_report_week(tracker, date(2026, 9, 12)) == WEEKS[0] + (WEEKS[1] - WEEKS[0])
    assert default_report_week(tracker, date(2026, 9, 1)) == WEEKS[0]
    assert default_report_week(tracker, date(2027, 1, 1)) == WEEKS[-1]


def test_current_report_week_is_the_week_in_progress():
    tracker = SimpleNamespace(first_week_ending=WEEKS[0], last_week_ending=WEEKS[-1])
    assert current_report_week(tracker, date(2026, 9, 12)) == WEEKS[2]  # Saturday after week 2 ends
    assert current_report_week(tracker, WEEKS[1]) == WEEKS[1]  # the week-ending day itself
    assert current_report_week(tracker, date(2026, 9, 1)) == WEEKS[0]
    assert current_report_week(tracker, date(2027, 1, 1)) == WEEKS[-1]


def test_weekly_chart_draws_the_week_in_progress_paler():
    rows = sample_rows()  # as of 12 Sep: the week ending 18 Sep is in progress
    assert any(r.state == "in_progress" and r.actual is not None for r in rows)
    assert b"opacity: 0.4" in weekly_chart(rows, "svg")
    complete_only = [r for r in rows if r.state != "in_progress"]
    assert b"opacity: 0.4" not in weekly_chart(complete_only, "svg")


def test_chart_payload_marks_the_week_in_progress():
    rows = sample_rows()
    payload = chart_payload(SimpleNamespace(unit_label="devices"), rows)
    assert payload["in_progress"] == [r.state == "in_progress" for r in rows]
    assert payload["in_progress"].count(True) == 1


# --- Database-backed -----------------------------------------------------------------------------------------


def seed(db, tracker, baseline=100):
    group = Group(tracker_id=tracker.id, name="Site A", baseline=baseline, sort_order=1)
    db.add(group)
    db.flush()
    for week in WEEKS:
        db.add(Week(tracker_id=tracker.id, week_ending=week, target=10))
    db.add(
        CompletionEntry(
            tracker_id=tracker.id, group_id=group.id, quantity=8, entry_date=date(2026, 9, 3), week_ending=WEEKS[0]
        )
    )
    db.add(
        CompletionEntry(
            tracker_id=tracker.id, group_id=group.id, quantity=12, entry_date=date(2026, 9, 10), week_ending=WEEKS[1]
        )
    )
    db.commit()
    return group


def test_build_report_lists_the_rag_of_each_risk_raised_in_the_week(db, small_tracker):
    seed(db, small_tracker)
    week = WEEKS[1]
    for ref, rag, status, raised in (
        ("OLD", "Red", "Open", week - timedelta(days=7)),  # the week before
        ("A", "Amber", "Open", week - timedelta(days=6)),  # the week's first day
        ("R", "Red", "In progress", week),  # the week-ending day
        ("N", None, "Open", week - timedelta(days=2)),
        ("SHUT", "Red", "Closed", week - timedelta(days=1)),  # raised and closed in the week
        ("UNDATED", "Red", "Open", None),
    ):
        db.add(Risk(tracker_id=small_tracker.id, ref=ref, rag=rag, status=status, raised_on=raised))
    db.commit()
    report = build_report(db, small_tracker, week, date(2026, 9, 14))
    assert report.new_risk_rags == ["Red", "Amber", None]  # Red, Amber, Green, then no RAG


@pytest.fixture
def small_tracker(tracker_factory):
    return tracker_factory(first_week_ending=WEEKS[0], last_week_ending=WEEKS[-1], target_completion=date(2026, 12, 25))


def test_build_report_defaults_to_last_completed_week(db, small_tracker):
    seed(db, small_tracker)
    report = build_report(db, small_tracker, None, date(2026, 9, 14))
    assert report.week_ending == WEEKS[1] and report.as_of == WEEKS[1]
    assert report.in_progress is False
    assert report.headline.completed == 20


def test_build_report_marks_in_progress(db, small_tracker):
    seed(db, small_tracker)
    report = build_report(db, small_tracker, WEEKS[2], date(2026, 9, 14))
    assert report.in_progress is True and report.as_of == date(2026, 9, 14)
    assert set(report.charts) == {"remaining", "weekly", "cumulative"}


def test_build_report_risk_counts_and_inputs(db, small_tracker):
    seed(db, small_tracker)
    for ref, rag, status in (("R1", "Red", "Open"), ("R2", "Amber", "In progress"), ("R3", "Red", "Closed")):
        db.add(Risk(tracker_id=small_tracker.id, ref=ref, rag=rag, status=status))
    db.add(
        ReportInput(
            tracker_id=small_tracker.id, week_ending=WEEKS[1], status="Amber", headline="Slow week", decisions=""
        )
    )
    db.commit()
    report = build_report(db, small_tracker, WEEKS[1], date(2026, 9, 14))
    assert (report.open_risks, report.red_risks) == (2, 1)
    assert [r.ref for r in report.top_risks] == ["R1", "R2"]
    assert report.inputs.status == "Amber"


@pytest.fixture
def viewer(client, logged_in_user, grant, small_tracker):
    grant(logged_in_user, small_tracker, "viewer")
    with client.session_transaction() as session:
        session["report_view"] = "classic"  # these tests read the classic page; the new view is the default
    return logged_in_user


def test_report_page_renders_sections(client, db, small_tracker, viewer):
    seed(db, small_tracker)
    db.add(
        ReportInput(
            tracker_id=small_tracker.id,
            week_ending=WEEKS[1],
            status="Amber",
            headline="Slow week",
            decisions="Approve extra staff",
        )
    )
    db.commit()
    page = client.get(f"/trackers/{small_tracker.id}/report?week={WEEKS[1].isoformat()}")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Needed from you" in html and "Approve extra staff" in html and "Amber" in html
    assert "Site A" in html and "Rate (3 wk)" in html
    # The page does not wait for the server's pictures: they are separate images, drawn when the browser asks.
    assert "data:image/svg+xml;base64," not in html
    week = WEEKS[1].isoformat()
    for name in ("remaining", "weekly", "cumulative"):
        assert f'src="/trackers/{small_tracker.id}/report/chart/{name}.svg?week={week}"' in html
    assert BADGE_IN_PROGRESS not in html


def test_report_chart_images_are_served_to_viewers_only(client, small_tracker, viewer, user_factory):
    from conftest import sign_in

    url = f"/trackers/{small_tracker.id}/report/chart"
    for name in ("remaining", "weekly", "cumulative"):
        response = client.get(f"{url}/{name}.svg?week={WEEKS[1].isoformat()}")
        assert response.status_code == 200 and response.mimetype == "image/svg+xml"
        assert response.data.lstrip().startswith(b"<?xml") and b"<svg" in response.data
    assert client.get(f"{url}/other.svg").status_code == 404
    sign_in(client, user_factory())  # no role on the tracker
    assert client.get(f"{url}/remaining.svg").status_code == 404


def test_report_chart_image_is_drawn_for_the_week_in_its_link(client, db, small_tracker, viewer, monkeypatch):
    """The picture must show the week on the page. Comparing two pictures cannot prove it (each SVG carries the time
    it was drawn), so the test records the week the figures are worked out for."""
    from tracker.report import views

    seed(db, small_tracker)
    asked = []
    real = views.compute_position
    monkeypatch.setattr(views, "compute_position", lambda *a: asked.append(a[2]) or real(*a))
    url = f"/trackers/{small_tracker.id}/report/chart/remaining.svg"
    for week in (WEEKS[1], WEEKS[3]):
        response = client.get(f"{url}?week={week.isoformat()}")
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store, max-age=0"  # never a stale picture
    assert asked == [WEEKS[1], WEEKS[3]]


def test_the_live_page_builds_no_server_charts(db, small_tracker):
    assert build_report(db, small_tracker, WEEKS[1], WEEKS[1], with_charts=False).charts == {}
    assert set(build_report(db, small_tracker, WEEKS[1], WEEKS[1]).charts) == {"remaining", "weekly", "cumulative"}


def test_report_page_in_progress_badge_and_bad_week(client, db, small_tracker, viewer, monkeypatch):
    seed(db, small_tracker)
    base = f"/trackers/{small_tracker.id}/report"
    assert client.get(f"{base}?week=2099-01-01").status_code == 404
    assert client.get(f"{base}?week=nonsense").status_code == 400
    monkeypatch.setattr("tracker.report.views.today", lambda: date(2026, 9, 21))
    future = client.get(f"{base}?week={WEEKS[-1].isoformat()}")
    assert future.status_code == 200 and BADGE_IN_PROGRESS in future.get_data(as_text=True)
    past = client.get(f"{base}?week={WEEKS[0].isoformat()}")
    assert BADGE_IN_PROGRESS not in past.get_data(as_text=True)


def test_report_page_opens_on_the_week_in_progress(client, db, small_tracker, viewer, monkeypatch):
    seed(db, small_tracker)
    monkeypatch.setattr("tracker.report.views.today", lambda: date(2026, 9, 14))
    html = client.get(f"/trackers/{small_tracker.id}/report").get_data(as_text=True)
    assert f"<h2>Week ending {fmt_date(WEEKS[2])}</h2>" in html and BADGE_IN_PROGRESS in html
    assert f"data.json?week={WEEKS[2].isoformat()}" in html and f"report.pdf?week={WEEKS[2].isoformat()}" in html
    data = client.get(f"/trackers/{small_tracker.id}/report/data.json").get_json()
    assert data["in_progress"] == [False, False, True, False]


def test_report_page_has_the_preview_switch(client, db, small_tracker, viewer):
    html = client.get(f"/trackers/{small_tracker.id}/report").get_data(as_text=True)
    assert "data-report-view hidden" in html and "report-view.js" in html
    for view in ("screen", "pdf", "png"):
        assert f'data-view="{view}"' in html


def test_report_page_points_charts_at_the_selected_week(client, db, small_tracker, viewer):
    seed(db, small_tracker)
    week = WEEKS[1].isoformat()
    html = client.get(f"/trackers/{small_tracker.id}/report?week={week}").get_data(as_text=True)
    assert f'data-chart-data="/trackers/{small_tracker.id}/report/data.json?week={week}"' in html
    assert "vendor/echarts-6.1.0.min.js" in html and "report-charts.js" in html
    for name in ("remaining", "weekly", "cumulative"):
        assert f'data-chart="{name}"' in html


def test_report_page_empty_tracker(client, small_tracker, viewer):
    page = client.get(f"/trackers/{small_tracker.id}/report")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "No forecast yet" in html and "Not set" in html and "No open risks" in html


def test_report_figures_match_engine(client, db, small_tracker, viewer):
    seed(db, small_tracker)
    report = build_report(db, small_tracker, WEEKS[1], date.today())
    html = client.get(f"/trackers/{small_tracker.id}/report?week={WEEKS[1].isoformat()}").get_data(as_text=True)
    flat = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert f"{report.headline.completed} of {report.headline.total_scope}" in flat
    assert fmt_date(report.headline.forecast_completion) in flat
    assert report.headline.verdict in flat


def test_report_requires_a_role(client, logged_in_user, small_tracker):
    assert client.get(f"/trackers/{small_tracker.id}/report").status_code == 404


def test_charts_embed_decodes_to_svg(app, db, small_tracker):
    """The printable page (PDF and PNG) carries its three charts inside it; the live page links them instead."""
    from tracker.report.render import render_print_html

    seed(db, small_tracker)
    with app.test_request_context("/"):
        html = render_print_html(build_report(db, small_tracker, WEEKS[1], WEEKS[1]))
    payloads = re.findall(r"data:image/svg\+xml;base64,([A-Za-z0-9+/=]+)", html)
    assert len(payloads) == 3 and all(b"<svg" in base64.b64decode(p) for p in payloads)


# The report header shows the tracker's business line and regions.


def text_of(response) -> str:
    return unescape(response.get_data(as_text=True))


def test_report_header_shows_business_line_and_regions(
    client, logged_in_admin, db, tracker_factory, region_factory, business_line_factory
):
    region = region_factory("EMEA")
    tracker = tracker_factory(name="Reported", business_line_id=business_line_factory().id)
    set_tracker_regions(db, tracker.id, [region.id])
    db.commit()
    page = text_of(client.get(f"/trackers/{tracker.id}/report?view=classic"))
    assert '<p class="report-meta">Tradition brokerage · EMEA</p>' in page


def test_report_header_says_when_business_line_and_regions_are_not_set(client, logged_in_admin, tracker_factory):
    tracker = tracker_factory(name="Bare report")
    page = text_of(client.get(f"/trackers/{tracker.id}/report?view=classic"))
    assert '<p class="report-meta">Business line not set · Regions not set</p>' in page


def test_report_labels_are_filled_by_build_report(db, tracker_factory, region_factory, business_line_factory):
    emea, apac = region_factory("EMEA"), region_factory("APAC")
    tracker = tracker_factory(business_line_id=business_line_factory().id)
    set_tracker_regions(db, tracker.id, [emea.id, apac.id])
    db.commit()
    report = build_report(db, tracker, None, date(2026, 10, 1))
    assert report.labels.business_line == "Tradition brokerage"
    assert report.labels.regions == ["APAC", "EMEA"]


# --- Template rendering without a database ----------------------------------------------------------------------


def test_fmt_num_adds_thousands_separators():
    assert fmt_num(1170) == "1,170" and fmt_num(0) == "0" and fmt_num(None) == "–"


def test_report_page_steps_between_weeks(client, db, small_tracker, viewer):
    seed(db, small_tracker)
    html = client.get(f"/trackers/{small_tracker.id}/report?week={WEEKS[1].isoformat()}").get_data(as_text=True)
    base = f"/trackers/{small_tracker.id}/report"
    assert f'href="{base}?week={WEEKS[0].isoformat()}" rel="prev"' in html
    assert f'href="{base}?week={WEEKS[2].isoformat()}" rel="next"' in html
    first = client.get(f"{base}?week={WEEKS[0].isoformat()}").get_data(as_text=True)
    assert 'rel="prev"' not in first and 'aria-disabled="true"' in first


def test_report_shows_status_colour_risk_stripes_and_group_bars(client, db, small_tracker, viewer):
    group = seed(db, small_tracker)
    group.rag, group.planned_completion, group.comment = "Amber", date(2026, 12, 4), "Waiting on stock"
    db.add(ReportInput(tracker_id=small_tracker.id, week_ending=WEEKS[1], status="Red"))
    db.add(
        Risk(
            tracker_id=small_tracker.id,
            ref="R1",
            description="Late stock",
            rag="Red",
            group_id=group.id,
            target_date=date(2026, 9, 1),
        )
    )
    db.commit()
    html = client.get(f"/trackers/{small_tracker.id}/report?week={WEEKS[1].isoformat()}").get_data(as_text=True)
    flat = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert "report-band report-band-red" in html and "top-risk top-risk-red" in html
    assert "Late stock" in flat and "Site A" in flat and "target 01 Sep 2026, passed" in flat
    assert "planned 04 Dec 2026 · Waiting on stock" in flat
    assert 'class="bar-fill" width="20.00"' in html
    assert "All locations 20 of 100 · 20%" in flat


def test_report_page_template_renders_without_database(app):
    """The live page gets its report without charts (``build_report(..., with_charts=False)``), so the template
    links the three pictures for the week shown instead of building them in."""
    import dataclasses

    from flask import g, render_template

    report, tracker = synthetic_report()
    report = dataclasses.replace(report, charts={})
    with app.test_request_context("/"):
        g.role, g.tracker = "viewer", tracker
        g.current_user = STUB_USER  # read by the app's context processor, with or without a database
        g.permission_cache = {STUB_USER.id: frozenset()}  # the stub holds no permission; no database is read
        html = render_template(
            "report/page.html",
            tracker=tracker,
            report=report,
            weeks=WEEKS,
            page_title="x",
            current_page="trackers",
        )
    assert "Stub tracker" in html and "Needed from you" in html
    assert "data:image/svg+xml;base64," not in html
    week = report.week_ending.isoformat()
    for name in ("remaining", "weekly", "cumulative"):
        assert f'src="/trackers/{tracker.id}/report/chart/{name}.svg?week={week}"' in html
    assert BADGE_IN_PROGRESS not in html


def test_report_body_in_progress_badge_without_database(app):
    from flask import render_template

    report, _ = synthetic_report(in_progress=True)
    with app.test_request_context("/"):
        html = render_template("report/_body.html", report=report)
    assert BADGE_IN_PROGRESS in html


def render_page(app, report, tracker, user):
    from flask import g, render_template

    with app.test_request_context("/"):
        g.role, g.tracker, g.current_user = "viewer", tracker, user
        if user is not None:
            g.permission_cache = {user.id: frozenset()}  # no permission held; no database is read
        return render_template(
            "report/page.html", tracker=tracker, report=report, weeks=WEEKS, page_title="x", current_page="trackers"
        )


def test_report_page_tolerates_anonymous_user(app):
    report, tracker = synthetic_report()
    assert "Stub tracker" in render_page(app, report, tracker, None)


def test_empty_report_renders_expected_messages_without_database(app):
    from tracker.engine.calc import build_headline
    from tracker.report.build import Report

    rows = build_week_rows(WEEKS, {}, {}, 0, 0, 3, date(2026, 10, 22), FRIDAY)
    headline = build_headline(rows, [], 0, date(2026, 12, 25), WEEKS[-1])
    tracker = SimpleNamespace(
        id=1, name="Empty", unit_label="devices", group_label="", moving_average_weeks=3, status="active"
    )
    charts = {
        "remaining": remaining_chart(rows, "d"),
        "weekly": weekly_chart(rows),
        "cumulative": cumulative_chart(rows),
    }
    report = Report(tracker, WEEKS[-1], WEEKS[-1], False, rows, headline, [], [], 0, 0, None, charts)
    html = render_page(app, report, tracker, STUB_USER)
    assert headline.verdict == "No forecast yet"
    assert "No forecast yet" in html and "Not set" in html and "No open risks" in html


def test_actual_series_uses_completed_weeks_only():
    from tracker.engine.calc import COMPLETE
    from tracker.report.charts import actual_series

    rows = sample_rows()
    complete = [r.week_ending for r in rows if r.state == COMPLETE]
    assert any(r.state != COMPLETE and r.actual_remaining is not None for r in rows)  # the in-progress row is excluded
    for attr in ("actual_remaining", "cum_actual"):
        xs, _ = actual_series(rows, attr)
        assert xs == complete


# --- Top risks and headline figures (database-free) -------------------------------------------------------------


def body_html(app, report):
    from flask import render_template

    with app.test_request_context("/"):
        return render_template("report/_body.html", report=report)


def flat_text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&#39;", "'")


def test_top_risks_show_owner_role(app):
    report, _ = synthetic_report()
    html = body_html(app, report)
    assert '<p class="top-risk-meta">Programme Lead' in html


def test_headline_figures_carry_their_comparisons(app):
    report, _ = synthetic_report()
    h = report.headline
    text = flat_text(body_html(app, report))
    assert f"{fmt_rate(h.required_rate)} a week needed" in text
    assert f"Next week: {h.next_week_target}" in text


TARGET = date(2026, 12, 25)


@pytest.mark.parametrize(
    ("forecast", "target", "days", "weeks_left", "wording", "tone", "weeks_line"),
    [
        (date(2027, 1, 31), TARGET, 37, 15, "37 days after target", "tone-danger", "15 weeks to 25 Dec 2026"),
        (date(2026, 12, 26), TARGET, 1, 15, "1 day after target", "tone-danger", "15 weeks to 25 Dec 2026"),
        (date(2026, 11, 6), TARGET, -49, 15, "49 days before target", "tone-success", "15 weeks to 25 Dec 2026"),
        (date(2026, 12, 24), TARGET, -1, 1, "1 day before target", "tone-success", "1 week to 25 Dec 2026"),
        (TARGET, TARGET, 0, 1, "On the target date", "tone-success", "1 week to 25 Dec 2026"),
        (None, TARGET, None, 15, "No forecast yet", None, "15 weeks to 25 Dec 2026"),
        (date(2026, 11, 6), None, None, None, "No target date", None, None),
        (None, None, None, None, "No target date", None, None),
    ],
    ids=["after", "1-day-after", "before", "1-day-before", "on-the-date", "no-forecast", "no-target", "neither"],
)
def test_forecast_box_says_how_the_forecast_compares_with_the_target(
    app, forecast, target, days, weeks_left, wording, tone, weeks_line
):
    """Every wording of the Forecast box, read from the box alone: the status line above can say "No forecast yet"
    too. Late is red, on time or early is green, and nothing is coloured when there is nothing to compare."""
    import dataclasses

    report, _ = synthetic_report()
    headline = dataclasses.replace(
        report.headline,
        forecast_completion=forecast,
        target_completion=target,
        forecast_vs_target_days=days,
        weeks_left=weeks_left,
    )
    html = body_html(app, dataclasses.replace(report, headline=headline))
    box = re.search(r'<span class="stat-label">Forecast</span>(.*?)</div>', html, re.S).group(1)
    comparison = re.search(r'<span class="stat-sub([^"]*)">(.*?)</span>', box, re.S)
    assert comparison.group(2).strip() == wording
    assert comparison.group(1).strip() == (tone or "")
    shown = re.search(r'<span class="stat-value">(.*?)</span>', box, re.S).group(1).strip()
    assert shown == (fmt_date(forecast) if forecast else "–")
    if weeks_line:
        assert f'<span class="stat-sub">{weeks_line}</span>' in box
    else:
        assert "to 25 Dec" not in box and "weeks to" not in box


def _with_groups(report, positions, completed_history=None):
    import dataclasses

    completed = sum(p.deployed for p in positions)
    scope = sum(p.baseline for p in positions)
    history = completed if completed_history is None else completed_history
    headline = dataclasses.replace(
        report.headline,
        completed=completed,
        total_scope=scope,
        remaining=scope - completed,
        history_completed=history,
        totals_check_ok=history == completed,
    )
    return dataclasses.replace(report, headline=headline, groups=positions)


def _group(name, baseline, starting, deployed, retired=False):
    from tracker.engine.calc import GroupPosition

    return GroupPosition(
        group_id=hash(name) % 1000,
        name=name,
        baseline=baseline,
        deployed=deployed,
        ready_not_complete=0,
        remaining=baseline - deployed,
        pct_complete=deployed / baseline,
        planned_completion=None,
        rag=None,
        comment=None,
        retired=retired,
        starting_completed=starting,
    )


def test_data_check_explains_a_tracker_figure_not_on_any_group(app):
    report, _ = synthetic_report()
    body = body_html(app, _with_groups(report, [_group("Site A", 100, 10, 20)], completed_history=32))
    text = flat_text(body)
    assert "flash-danger" not in body and "report-check" in body
    assert "The sites add up to 20 done, but the tracker's weekly history has 32." in text
    assert "12 are on the tracker but not on any site" in text
    assert "completed before the first week (Settings)" in text and "imported without a site" in text


def test_data_check_explains_groups_counting_more_than_the_history(app):
    report, _ = synthetic_report()
    text = flat_text(body_html(app, _with_groups(report, [_group("Site A", 100, 10, 20)], completed_history=15)))
    assert "Sites: 20 done. Weekly history: 15. The 5 extra may be work done before the first week." in text


def test_no_data_check_when_the_totals_agree(app):
    report, _ = synthetic_report()
    body = body_html(app, _with_groups(report, [_group("Site A", 100, 10, 20)]))
    assert "report-check" not in body


def test_progress_panel_shows_the_starting_amount_in_a_split_bar(app):
    report, _ = synthetic_report()
    positions = [_group("Site A", 100, 10, 20), _group("Site B", 10, 0, 5, retired=True)]
    body = body_html(app, _with_groups(report, positions, completed_history=30))
    text = flat_text(body)
    split = body[body.index('class="group-split"') :]
    for cls in ("split-start", "split-since", "split-retired", "split-loose"):
        assert f'class="{cls}"' in split
    assert "Done before the first week 10" in text
    assert "Done since the first week 10" in text
    assert "Retired sites 5" in text
    assert "On the tracker, not on a site 5" in text
    assert "Left to do 85" in text
    # Retired groups stay out of the list but are named under it.
    assert "Not shown: 1 retired site, 5 done." in text


def test_split_bar_leaves_out_empty_parts(app):
    report, _ = synthetic_report()
    text = flat_text(body_html(app, _with_groups(report, [_group("Site A", 100, 0, 20)])))
    assert "Done since the first week 20" in text
    assert "Done before the first week" not in text and "Retired" not in text and "not on a site" not in text
    assert "Not shown:" not in text


def test_headline_figures_render_with_missing_values(app):
    import dataclasses

    report, _ = synthetic_report()
    sparse = dataclasses.replace(
        report,
        headline=dataclasses.replace(
            report.headline, weeks_left=None, required_rate=None, forecast_vs_target_days=None, next_week_target=None
        ),
    )
    text = flat_text(body_html(app, sparse))
    assert "No required rate" in text and "Next week: –" in text and "weeks to" not in text


def test_headline_figures_in_print_html(app):
    from tracker.report.render import render_print_html

    report, _ = synthetic_report()
    with app.app_context():
        html = render_print_html(report)
    assert "a week needed" in html and "Programme Lead" in html


def test_print_html_loads_no_chart_scripts(app):
    report, _ = synthetic_report()
    with app.test_request_context("/"):
        html = render_print_html(report)
    assert 'data-chart="remaining"' in html
    assert "<script" not in html


def test_tooltip_swatches_match_palette():
    css = (Path(__file__).resolve().parent.parent / "tracker" / "static" / "tracker.css").read_text(encoding="utf-8")
    for key in ("plan", "actual", "forecast"):
        assert re.search(rf"\.chart-swatch-{key}\s*{{[^}}]*background:\s*{PALETTE[key]}", css), key


def test_report_page_puts_the_tracker_name_above_the_tabs(app, client, db, small_tracker, viewer):
    """As on the other tracker pages; the PDF and PNG keep the full title, having no tabs."""
    from tracker.report.render import render_print_html

    html = client.get(f"/trackers/{small_tracker.id}/report?week={WEEKS[1].isoformat()}").get_data(as_text=True)
    head = html.index(f"<h1>{small_tracker.name}</h1>")
    assert head < html.index('<nav class="tabs" aria-label="Tracker sections">')
    assert html.count("<h1") == 1 and "<h2>Week ending 11 Sep 2026</h2>" in html
    with app.test_request_context("/"):
        printable = render_print_html(build_report(db, small_tracker, WEEKS[1], WEEKS[1]))
    assert f"<h1>{small_tracker.name}: week ending 11 Sep 2026</h1>" in printable


def test_each_group_shows_its_amount_done_before_the_first_week(app):
    report, _ = synthetic_report()
    positions = [_group("Site A", 100, 10, 20), _group("Site C", 50, 0, 5)]
    body = body_html(app, _with_groups(report, positions))
    items = body[body.index('class="group-progress"') :].split("<li>")[1:]
    first, second = items[0], items[1]
    assert 'class="bar-start" width="10.00"' in first and 'class="bar-fill" width="20.00"' in first
    assert "10 done before the first week" in flat_text(first)
    assert "bar-start" not in second and "before the first week" not in flat_text(second)


# --- The Status at a glance Remaining picture ------------------------------------------------------------------


def _entry(number, day, current=False, kind="moved"):
    from tracker.trackers.targets import TargetEntry

    return TargetEntry(number, day, kind, date(2026, 9, 1), None, "", None, current)


def _glance(targets=(), forecast_end=date(2026, 10, 2), rows=None):
    from tracker.report.charts import remaining_glance_chart

    return remaining_glance_chart(
        sample_rows() if rows is None else rows, "devices", WEEKS[1], list(targets), forecast_end, "svg"
    ).decode()


def test_glance_picture_draws_the_three_lines_and_the_report_week():
    svg = _glance()
    for gid in ("glance-actual", "glance-plan", "glance-forecast", "glance-report-week"):
        assert f'id="{gid}"' in svg
    assert "glance-target-" not in svg


def test_glance_picture_draws_a_line_per_target_earlier_ones_faint():
    svg = _glance([_entry(1, date(2026, 10, 9)), _entry(2, date(2026, 10, 23), current=True)])
    first = svg[svg.index('id="glance-target-1"') :].split("</g>")[0]
    second = svg[svg.index('id="glance-target-2"') :].split("</g>")[0]
    assert "stroke-opacity: 0.35" in first and "stroke-opacity: 0.9" in second
    assert 'id="glance-target-label-1"' in svg and 'id="glance-target-label-2"' in svg
    assert 'id="glance-target-title"' in svg


def test_glance_picture_x_axis_covers_every_target():
    from tracker.report.charts import glance_x_range

    weeks = [r.week_ending for r in sample_rows()]
    early, late = date(2026, 8, 7), date(2026, 12, 25)
    low, high = glance_x_range(weeks, [early, late], date(2026, 10, 2))
    assert low <= early and high >= late
    low, high = glance_x_range(weeks, [], None)
    assert low <= weeks[0] and high >= weeks[-1]
    assert glance_x_range(weeks, [], date(2027, 2, 5))[1] >= date(2027, 2, 5)


def test_glance_picture_skips_removed_targets_and_renders_empty_data():
    assert 'id="glance-target-1"' not in _glance([_entry(1, None, kind="removed", current=True)])
    empty = [WeekRow(w, None, None, None, None, None, None, None, None, None, None, "future") for w in WEEKS]
    for rows in ([], empty):
        assert "<svg" in _glance(rows=rows)
    from tracker.report.charts import remaining_glance_chart

    assert remaining_glance_chart([], "", WEEKS[1], [], None, "png").startswith(b"\x89PNG")


def test_glance_picture_is_served_to_viewers_and_the_classic_pictures_stay(client, db, small_tracker, viewer):
    seed(db, small_tracker)
    from tracker.report.views import CHARTS

    assert set(CHARTS) == {"remaining", "weekly", "cumulative", "remaining-glance"}
    base = f"/trackers/{small_tracker.id}/report/chart"
    response = client.get(f"{base}/remaining-glance.svg?week={WEEKS[1].isoformat()}")
    assert response.status_code == 200 and response.mimetype == "image/svg+xml"
    assert b'id="glance-actual"' in response.data
    assert b'id="glance-actual"' not in client.get(f"{base}/remaining.svg?week={WEEKS[1].isoformat()}").data


def test_glance_picture_wording_and_helpers():
    from tracker.report.charts import glance_plan_points, nice_step, target_label_text, week_label

    assert week_label(date(2026, 10, 16), True) == "This week, ending 16 Oct"
    assert week_label(date(2026, 10, 16), False) == "Week ending 16 Oct"
    entry = _entry(2, date(2026, 12, 18), current=True)
    assert target_label_text(entry, True) == "2"  # "Target 18 Dec" is drawn above the rings
    assert target_label_text(entry, False) == "Target 18 Dec"
    assert target_label_text(_entry(1, date(2026, 12, 4)), True) == "1"
    assert [nice_step(top) for top in (0, 60, 90, 100, 130, 240, 500, 700, 1500, 12000)] == [
        10, 10, 20, 20, 25, 50, 100, 200, 250, 2000,
    ]  # fmt: skip
    rows = build_week_rows(WEEKS, {w: 10 for w in WEEKS}, {}, 25, 0, 3, date(2026, 9, 3), FRIDAY)
    _, values = glance_plan_points(rows)
    assert values == [15, 5, 0]  # stops at the first week with none left; never below zero


def test_glance_tick_labels_by_length():
    from tracker.report.charts import glance_tick_labels

    low = date(2026, 9, 4)  # a Friday
    short = glance_tick_labels(low, low + timedelta(weeks=19))  # 20 weeks: every week
    assert short[:5] == ["4\nSep", "11", "18", "25", "2\nOct"] and len(short) == 20
    year = glance_tick_labels(low, low + timedelta(weeks=51))  # 52 weeks: every second week
    assert year[:6] == ["4\nSep", "", "18", "", "2\nOct", ""] and all(year[i] == "" for i in range(1, 52, 2))
    two = glance_tick_labels(low, low + timedelta(weeks=103))  # 104 weeks: months, the year on January
    labelled = [t for t in two if t]
    assert labelled[:5] == ["Sep\n2026", "Oct", "Nov", "Dec", "Jan\n2027"] and len(labelled) == 24
    end_of_may = date(2026, 5, 29)  # the last week ending of May: no label of its own, the year moves to June
    assert [t for t in glance_tick_labels(end_of_may, end_of_may + timedelta(weeks=60)) if t][:2] == [
        "Jun\n2026",
        "Jul",
    ]
    late = glance_tick_labels(low, low + timedelta(weeks=114))  # a two-year tracker running late: quarters
    assert [t for t in late if t][:3] == ["Oct\n2026", "Jan\n2027", "Apr"]
    long = glance_tick_labels(low, low + timedelta(weeks=159))  # 160 weeks: quarters, the year on the first shown
    assert [t for t in long if t][:3] == ["Oct\n2026", "Jan\n2027", "Apr"]


def test_glance_tick_labels_name_only_years_on_a_very_long_forecast():
    from tracker.report.charts import glance_tick_labels, glance_ticks

    low = date(2026, 9, 4)
    seven = [t for t in glance_tick_labels(low, low + timedelta(weeks=399)) if t]  # 400 weeks: each January's year
    assert seven == [str(year) for year in range(2027, 2035)]  # to April 2034
    thirty = [t for t in glance_tick_labels(low, low + timedelta(weeks=1559)) if t]  # 30 years: every second year
    assert thirty == [str(year) for year in range(2028, 2057, 2)] and len(thirty) <= 25
    ticks, labels = glance_ticks(low, low + timedelta(weeks=399))
    assert labels == seven and ticks[0] == date(2027, 1, 1)


def test_classic_and_email_pictures_name_the_year_past_a_year():
    from tracker.report.charts import date_format

    assert date_format(date(2026, 9, 4), date(2027, 8, 27)) == "%d %b"  # 52 weeks
    assert date_format(date(2026, 9, 4), date(2028, 8, 25)) == "%b %Y"  # 104 weeks


def test_a_year_long_picture_keeps_day_and_month_whatever_the_axis_margins():
    from tracker.report.charts import _date_axis, _new_figure

    weeks = [date(2026, 9, 4) + timedelta(weeks=n) for n in range(52)]
    _, ax = _new_figure("")
    ax.plot(weeks, range(52))
    _date_axis(ax)
    assert ax.xaxis.get_major_formatter().fmt == "%d %b"


def test_a_very_long_glance_picture_ticks_only_its_labels():
    from tracker.report.charts import glance_ticks

    low = date(2026, 9, 4)
    ticks, labels = glance_ticks(low, low + timedelta(weeks=159))
    assert len(ticks) == len(labels) == 12 and all(labels) and ticks[0] == date(2026, 10, 2)
    ticks, labels = glance_ticks(low, low + timedelta(weeks=103))  # up to 110 weeks: a tick on every week
    assert len(ticks) == 104 and len([t for t in labels if t]) == 24


def test_glance_picture_draws_no_forecast_backwards_or_when_nothing_is_left():
    assert 'id="glance-forecast"' in _glance(forecast_end=date(2026, 10, 2))
    assert 'id="glance-forecast"' not in _glance(forecast_end=WEEKS[0])
    assert 'id="glance-forecast"' not in _glance(forecast_end=WEEKS[1])  # the last actual is the report week
