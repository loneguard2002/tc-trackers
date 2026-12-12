"""Fixes for the 2026-12-01 security review, first batch (database for the most). Each test names its finding."""

from __future__ import annotations

from conftest import sign_in

from tracker.models import Risk


def test_head_on_a_form_page_is_refused_and_saves_nothing(client, db, tracker_factory, user_factory, grant):
    # Finding 16: HEAD ran the saving branch of views that test `request.method == "GET"`, with no token check.
    tracker = tracker_factory()
    editor = user_factory()
    grant(editor, tracker, "editor")
    risk = Risk(tracker_id=tracker.id, ref="R1", description="Supplier late", rag="Red", status="Open")
    db.add(risk)
    db.commit()
    sign_in(client, editor)
    assert client.head(f"/trackers/{tracker.id}/risks/{risk.id}").status_code == 405
    db.refresh(risk)
    assert risk.description == "Supplier late"
    assert client.get(f"/trackers/{tracker.id}/risks/{risk.id}").status_code == 200
    assert client.head(f"/trackers/{tracker.id}/report").status_code == 200  # a page that only shows still answers


VALID = {
    "name": "Rollout",
    "unit_label": "devices",
    "group_label": "Location",
    "week_ending_weekday": "4",
    "start_date": "2026-09-04",
    "last_week_ending": "2026-12-25",
}


def _errors(**changes) -> list[str]:
    from tracker.trackers.forms import validate_tracker_form

    return validate_tracker_form(VALID | changes)[1]


def test_a_valid_tracker_still_passes():
    assert _errors() == []


def test_tracker_texts_are_bounded_and_hold_no_line_break():
    # Findings 12 (texts the charts draw) and 15 (a line break in the name refused the reminder email).
    assert _errors(name="x" * 150) == [] and _errors(name="x" * 151) == ["The name must be at most 150 characters."]
    assert _errors(unit_label="u" * 41) == ["The unit being counted must be at most 40 characters."]
    assert _errors(group_label="g" * 41) == ["The grouping label must be at most 40 characters."]
    assert _errors(description="d" * 2001) == ["The description must be at most 2000 characters."]
    assert _errors(name="Rollout\nphase 2") == ["The name cannot contain line breaks or other control characters."]
    assert _errors(description="Line one\nLine two") == []  # the description may have paragraphs


def test_tracker_dates_stay_between_2000_and_2100():
    # Finding 8: a first week-ending in the year 1 overflowed the reminder scan and the home card.
    assert "The first week-ending must be between 2000 and 2100." in _errors(start_date="0001-01-01")
    assert "The last week-ending must be between 2000 and 2100." in _errors(last_week_ending="9999-12-31")
    assert _errors(target_completion="2101-01-01") == ["The target completion date must be between 2000 and 2100."]
    assert _errors(completed_before_first=str(2**31)) == [
        "The quantity completed before the first week must be at most 2,147,483,647."
    ]


def test_group_figures_fit_the_database_and_names_hold_no_line_break():
    # Finding 7: the baseline had no upper bound.
    from tracker.trackers.forms import validate_group_form

    assert validate_group_form({"name": "Site A", "baseline": "100"})[1] == []
    assert validate_group_form({"name": "Site A", "baseline": str(2**31)})[1] == [
        "The baseline must be at most 2,147,483,647."
    ]
    assert validate_group_form({"name": "Site\nA", "baseline": "1"})[1] == [
        "The name cannot contain line breaks or other control characters."
    ]


def test_chart_titles_cut_the_unit_and_show_dollar_signs_as_text():
    # Finding 12: the unit was drawn in full and parsed as maths.
    from tracker.report.charts import unit_title

    assert unit_title("u" * 500, "remaining") == "U" + "u" * 39 + " remaining"
    assert unit_title("$x$", "remaining") == r"\$x\$ remaining"


def _zip(members: dict[str, bytes]) -> bytes:
    import zipfile
    from io import BytesIO

    out = BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return out.getvalue()


def test_a_workbook_that_unpacks_too_large_is_refused_before_it_is_read():
    # Finding 4: a 1 MB upload could unpack to 50 MB of XML, all held in memory.
    import pytest

    from tracker.importer import ImportError_, read_workbook
    from tracker.importer.workbook import TOO_LARGE_MESSAGE

    bomb = _zip({"xl/worksheets/sheet1.xml": b" " * (6 * 1024 * 1024)})
    assert len(bomb) < 100_000
    with pytest.raises(ImportError_, match="too large to import"):
        read_workbook(bomb, 4)
    many = _zip({f"xl/media/{n}.txt": b"x" for n in range(201)})
    with pytest.raises(ImportError_) as caught:
        read_workbook(many, 4)
    assert str(caught.value) == TOO_LARGE_MESSAGE


def test_tracker_import_applies_the_same_text_limits():
    import pytest

    from tracker.importer import ImportError_, create_tracker_from_preview

    with pytest.raises(ImportError_, match="The name cannot contain line breaks"):
        create_tracker_from_preview(None, None, "Rollout\nphase 2", "devices", "Location", 1, False)


def test_the_from_address_is_one_address_at_an_allowed_domain(client, db, logged_in_admin):
    # Finding 14: "pt@tradition.com, me@elsewhere.example" put a second mailbox in To on every report.
    from conftest import post

    from tracker.models import AppSetting, AuditLog

    def save(sender: str) -> int:
        return post(client, "/admin/smtp", {"smtp_auth": "none", "smtp_from": sender}).status_code

    assert save("pt@example.com, me@elsewhere.test") == 400
    assert save("pt@example.com me@elsewhere.test") == 400
    assert save("me@elsewhere.test") == 400
    assert db.query(AppSetting).filter_by(key="smtp_from").count() == 0
    assert save("Reports <reports@example.com>") == 302
    entry = db.query(AuditLog).filter_by(action="smtp_settings_updated").one()
    assert entry.detail["smtp_from"] == {"before": "", "after": "Reports <reports@example.com>"}
    assert save("") == 302  # blank: send from the SMTP user


def test_an_email_settings_holder_cannot_add_a_second_mailbox(client, db, user_factory, give_set):
    from conftest import post

    holder = user_factory()
    give_set(["manage_email_settings"], user=holder)
    sign_in(client, holder)
    assert post(client, "/admin/smtp", {"smtp_from": "pt@example.com,me@elsewhere.test"}).status_code == 400
    assert post(client, "/admin/smtp", {"smtp_from": "pt@example.com"}).status_code == 302
