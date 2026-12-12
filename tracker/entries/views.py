"""Views for completion entries, targets, weekly inputs and risks (spec section 5.1)."""

from __future__ import annotations

import csv
import dataclasses
import io
import re
import unicodedata
from datetime import date, datetime, timezone
from typing import NamedTuple
from zoneinfo import ZoneInfo

from flask import (
    Response,
    abort,
    flash,
    g,
    get_template_attribute,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from ..audit import NO_CHANGES_MESSAGE, change, record
from ..auth import current_user, require_tracker_role
from ..calendar_invites.ics import START, build_calendar, describe_series, fingerprint, inputs_url, series_for
from ..calendar_invites.service import (
    EVENT_GROUPS,
    EVENT_LABELS,
    email_set_up,
    events_for,
    record_event,
    sync_reminder,
)
from ..db import get_session
from ..engine.calc import COMPLETE
from ..engine.weeks import in_progress_week, week_endings
from ..ids import parse_id
from ..mail import smtp
from ..models import CalendarReminder, CompletionEntry, Group, ReportInput, ReportSend, Risk, Tracker, User, Week
from ..report.build import compute_position, default_report_week, select_top_risks
from ..servertable import DEFAULT_SIZE, clamp_page, like_pattern, read_state, sort_changes, state_args
from ..trackers.forms import RAG_VALUES, parse_date
from ..trackers.views import _jsonable, _ordered_groups, _refuse_if_archived
from . import bp
from .forms import (
    RISK_STATUSES,
    TARGET_NOTE_MAX,
    check_entry_date,
    format_date,
    next_risk_ref,
    parse_quantity,
    parse_target_notes,
    parse_targets,
    validate_inputs_form,
    validate_risk_form,
)
from .week_bar import deadline, next_reminder, short_date, week_state

# Entries page by weeks, so that a week is never split; the pager counts weeks.
WEEKS_PER_PAGE = 10
SORT_KEYS = ("date", "location", "quantity", "note")
DEFAULT_SORT, DEFAULT_DESCENDING = "date", True


def _audit(db, tracker: Tracker, action: str, entity: str, entity_id, detail: dict | None = None) -> None:
    record(
        db,
        user_id=current_user().id,
        tracker_id=tracker.id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        detail=detail,
    )


def _page(tracker: Tracker, title: str) -> dict:
    return {"tracker": tracker, "page_title": f"{tracker.name}: {title}", "current_page": "trackers"}


# --- Entries -------------------------------------------------------------------------------------------------


def _entry_filters(tracker: Tracker, week: date | None, group_id: int | None, q: str = "") -> list:
    conditions = [CompletionEntry.tracker_id == tracker.id]
    if week is not None:
        conditions.append(CompletionEntry.week_ending == week)
    if group_id is not None:
        conditions.append(CompletionEntry.group_id == group_id)
    if q:
        pattern = like_pattern(q)
        # The search reads the location's name and the note.
        named = select(Group.id).where(Group.tracker_id == tracker.id, Group.name.ilike(pattern, escape="\\"))
        conditions.append(or_(CompletionEntry.group_id.in_(named), CompletionEntry.note.ilike(pattern, escape="\\")))
    return conditions


def _text_key(text: str) -> list:
    """A sort key for text as lists.js compares it: ignoring case and accents, numbers inside the text in natural
    order (LD5 before LD10)."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))
    # re.split puts the digit runs at the odd places, so a number is only ever compared with a number.
    return [int(part) if n % 2 else part for n, part in enumerate(re.split(r"(\d+)", plain))]


def _sorted_entries(entries: list[CompletionEntry], sort: str, descending: bool, names: dict[int, str]) -> list:
    """One week's entries ordered by a column, as the browser tables order theirs: text ignoring case with natural
    numbers, empty values last in both directions, and rows equal on the column in the order given (newest first)."""
    if sort == "date":
        return sorted(entries, key=lambda e: e.entry_date, reverse=descending)
    if sort == "quantity":
        return sorted(entries, key=lambda e: e.quantity, reverse=descending)

    def text(entry: CompletionEntry) -> str:
        return names.get(entry.group_id, "") if sort == "location" else (entry.note or "")

    filled = [e for e in entries if text(e).strip()]
    empty = [e for e in entries if not text(e).strip()]
    return sorted(filled, key=lambda e: _text_key(text(e)), reverse=descending) + empty


# The quick-add form's last Record on this browser: {"tracker", "group_id", "entry_date", "entry", "message"}.
QUICK_ADD_KEY = "quick_add"


@bp.get("/trackers/<int:tracker_id>/entries")
@require_tracker_role("editor")
def list_entries(tracker_id: int):
    tracker = g.tracker
    recorded = session.get(QUICK_ADD_KEY)
    if recorded and recorded.get("tracker") == tracker.id:
        session.pop(QUICK_ADD_KEY)  # shown once; the next visit starts fresh
    else:
        recorded = None
    return _render_list(tracker, recorded=recorded)


def _list_source():
    """Where the list's filters, search, sort and page are read from: the address, or, for a refused Record, the
    ``filter_`` fields the form was sent with."""
    if request.method == "POST":
        return {key: request.form.get(f"filter_{key}") for key in ("week", "group", "q", "sort", "page")}
    return request.args


def _render_list(tracker: Tracker, form=None, errors: list[str] | None = None, recorded=None, status: int = 200):
    """The Entries page. ``form`` and ``errors`` refill a refused quick-add; ``recorded`` keeps the location and date
    of the last Record and names the entry it added."""
    db = get_session()
    today = date.today()
    current = in_progress_week(today, tracker.week_ending_weekday)
    # A refused Record comes back with the list filtered as it was when the form was sent.
    source = _list_source()
    week = parse_date(source.get("week"))
    group_id = parse_id(source.get("group"))
    # ``state`` is what the address carries; the rows per page do not apply, the pager counts weeks.
    state = dataclasses.replace(read_state(source, SORT_KEYS, DEFAULT_SORT, DEFAULT_DESCENDING), size=DEFAULT_SIZE)
    conditions = _entry_filters(tracker, week, group_id, state.q)
    # The matching weeks, newest first, with each one's quantity and number of entries; they page the list and give
    # the week totals, which cover every matching entry.
    matching = db.execute(
        select(CompletionEntry.week_ending, func.sum(CompletionEntry.quantity), func.count())
        .where(*conditions)
        .group_by(CompletionEntry.week_ending)
        .order_by(CompletionEntry.week_ending.desc())
    ).all()
    paged = clamp_page(dataclasses.replace(state, size=WEEKS_PER_PAGE), len(matching))
    state = dataclasses.replace(state, page=paged.page)
    first = (paged.page - 1) * WEEKS_PER_PAGE
    page_weeks = matching[first : first + WEEKS_PER_PAGE]
    totals = {week_ending: (int(total), count) for week_ending, total, count in matching}
    groups = _ordered_groups(db, tracker)
    names = {grp.id: grp.name for grp in groups}
    by_week: dict[date, list[CompletionEntry]] = {week_ending: [] for week_ending, _, _ in page_weeks}
    if by_week:
        # Loaded newest first; the sort below is stable, so rows equal on the sorted column keep this order.
        entries = db.scalars(
            select(CompletionEntry)
            .where(*conditions, CompletionEntry.week_ending.in_(list(by_week)))
            .order_by(CompletionEntry.entry_date.desc(), CompletionEntry.id.desc())
        ).all()
        for entry in entries:
            by_week[entry.week_ending].append(entry)
        for items in by_week.values():
            items[:] = _sorted_entries(items, state.sort, state.descending, names)
    targets = dict(db.execute(select(Week.week_ending, Week.target).where(Week.tracker_id == tracker.id)).all())
    # Location chips total the quantity recorded in the chosen week that matches the search, across every location.
    chip_counts = dict(
        db.execute(
            select(CompletionEntry.group_id, func.sum(CompletionEntry.quantity))
            .where(*_entry_filters(tracker, week, None, state.q))
            .group_by(CompletionEntry.group_id)
        ).all()
    )
    weeks = [w for w in week_endings(tracker.first_week_ending, tracker.last_week_ending) if w <= (current or today)]
    if week is not None and week not in weeks:
        weeks.append(week)
    if form is None:
        form = {"group_id": str(group_id) if group_id is not None else "", "entry_date": today.isoformat()}
        if recorded:
            form = {"group_id": str(recorded["group_id"]), "entry_date": recorded["entry_date"]}
    week_arg = week.isoformat() if week else None

    def link(group=group_id, **changes) -> str:
        """The address of this list with ``changes`` to its search, sort or page, keeping the filters."""
        return url_for(
            "entries.list_entries",
            tracker_id=tracker.id,
            week=week_arg,
            group=group,
            **state_args(state, DEFAULT_SORT, DEFAULT_DESCENDING, **changes),
        )

    if week is None and group_id is None and not state.q:
        overall_weeks = len(matching)  # nothing filtered: every week with entries matches
    else:
        overall_weeks = (
            db.scalar(
                select(func.count(func.distinct(CompletionEntry.week_ending))).where(
                    CompletionEntry.tracker_id == tracker.id
                )
            )
            or 0
        )
    shown = sum(count for _, _, count in page_weeks)
    matching_entries = sum(count for _, _, count in matching)
    return render_template(
        "entries/list.html",
        form=form,
        errors=errors or [],
        recorded=recorded,
        by_week=by_week,
        totals=totals,
        targets=targets,
        groups={grp.id: grp for grp in groups},
        group_list=groups,
        active_groups=[grp for grp in groups if not grp.retired],
        chip_counts=chip_counts,
        weeks=list(reversed(weeks)),
        selected_week=week,
        selected_group=group_id,
        current_week=current,
        today=today,
        format_date=format_date,
        state=paged,
        keep_args=state_args(state, DEFAULT_SORT, DEFAULT_DESCENDING, page=1),
        page_args=state_args(state, DEFAULT_SORT, DEFAULT_DESCENDING),
        link=link,
        page_url=lambda page: link(page=page),
        sort_urls={key: link(**sort_changes(state, key)) for key in SORT_KEYS},
        filtered=bool(state.q or group_id is not None or week is not None),
        clear_url=url_for(
            "entries.list_entries",
            tracker_id=tracker.id,
            **state_args(state, DEFAULT_SORT, DEFAULT_DESCENDING, q="", page=1),
        ),
        week_total=len(matching),
        # Weeks with entries, whatever the search and filters (the footer's "of N weeks" when one page holds them all).
        overall_weeks=overall_weeks,
        first_week_number=first + 1,
        last_week_number=first + len(page_weeks),
        matching_entries=matching_entries,
        shown_entries=shown,
        csv_url=url_for("entries.entries_csv", tracker_id=tracker.id, week=week_arg, group=group_id, q=state.q or None),
        **_page(tracker, "Entries"),
    ), status


def _csv_cell(value) -> str:
    """Text for one CSV cell; a leading formula character is quoted so a spreadsheet shows it as text."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@bp.get("/trackers/<int:tracker_id>/entries.csv")
@require_tracker_role("editor")
def entries_csv(tracker_id: int):
    tracker, db = g.tracker, get_session()
    week = parse_date(request.args.get("week"))
    group_id = parse_id(request.args.get("group"))
    q = read_state(request.args, SORT_KEYS, DEFAULT_SORT, DEFAULT_DESCENDING).q
    names = {grp.id: grp.name for grp in _ordered_groups(db, tracker)}
    entries = db.scalars(
        select(CompletionEntry)
        .where(*_entry_filters(tracker, week, group_id, q))
        .order_by(CompletionEntry.entry_date.desc(), CompletionEntry.id.desc())
    ).all()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Date", "Week ending", _csv_cell(tracker.group_label or "Group"), "Quantity", "Note"])
    for e in entries:
        writer.writerow(
            [
                e.entry_date.isoformat(),
                e.week_ending.isoformat(),
                _csv_cell(names.get(e.group_id, e.group_id)),
                e.quantity,
                _csv_cell(e.note),
            ]
        )
    return Response(
        "\ufeff" + out.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=entries.csv"},
    )


class EntryInput(NamedTuple):
    group: Group | None
    entry_date: date | None
    week_ending: date | None
    quantity: int | None


def _read_entry_form(db, tracker: Tracker, form, own_group_id: int | None = None) -> tuple[EntryInput, list[str]]:
    """The group, date and quantity of a submitted entry, and every problem found; shared by New entry and Edit entry.

    ``own_group_id`` is the edited entry's group, which may be kept although it has since been retired.
    """
    errors: list[str] = []
    group_id = parse_id(form.get("group_id"))
    group = db.get(Group, group_id) if group_id else None
    if group is None or group.tracker_id != tracker.id:
        errors.append("Choose a group.")
        group = None
    elif group.retired and group.id != own_group_id:
        errors.append(
            "Entries cannot be recorded against a retired group."
            if own_group_id is None
            else "Entries cannot be moved to a retired group."
        )
    entry_date = parse_date(form.get("entry_date"))
    week_ending, date_error = check_entry_date(
        entry_date,
        tracker.week_ending_weekday,
        tracker.first_week_ending,
        tracker.last_week_ending,
        today=date.today(),
    )
    if date_error:
        errors.append(date_error)
    quantity, quantity_error = parse_quantity(form.get("quantity"))
    if quantity_error:
        errors.append(quantity_error)
    return EntryInput(group, entry_date, week_ending, quantity), errors


@bp.route("/trackers/<int:tracker_id>/entries/new", methods=["GET", "POST"])
@require_tracker_role("editor")
def new_entry(tracker_id: int):
    """Records one completion from the Entries page's form. The address once had a page of its own; it now opens the
    Entries page, where the form is."""
    tracker, db = g.tracker, get_session()
    if request.method == "GET":
        return redirect(url_for("entries.list_entries", tracker_id=tracker.id))
    refused = _refuse_if_archived(tracker, "entries.list_entries")
    if refused:
        return refused
    submitted, errors = _read_entry_form(db, tracker, request.form)
    if errors:
        return _render_list(tracker, form=request.form, errors=errors, status=400)
    group, quantity = submitted.group, submitted.quantity
    entry = CompletionEntry(
        tracker_id=tracker.id,
        group_id=group.id,
        entry_date=submitted.entry_date,
        week_ending=submitted.week_ending,
        quantity=quantity,
        note=(request.form.get("note") or "").strip(),
        created_by=current_user().id,
    )
    db.add(entry)
    db.flush()
    _audit(
        db,
        tracker,
        "entry_created",
        "entry",
        entry.id,
        {"group_id": group.id, "entry_date": entry.entry_date.isoformat(), "quantity": quantity},
    )
    db.commit()
    session[QUICK_ADD_KEY] = {
        "tracker": tracker.id,
        "group_id": group.id,
        "entry_date": entry.entry_date.isoformat(),
        "entry": entry.id,
        "message": f"Recorded {quantity} for {group.name} on {format_date(entry.entry_date)}.",
    }
    # Back to the list as it was filtered, with the form ready for the next entry.
    filter_week = parse_date(request.form.get("filter_week"))
    filter_group = parse_id(request.form.get("filter_group"))
    kept = read_state(
        {key: request.form.get(f"filter_{key}") for key in ("q", "sort", "page")},
        SORT_KEYS,
        DEFAULT_SORT,
        DEFAULT_DESCENDING,
    )
    return redirect(
        url_for(
            "entries.list_entries",
            tracker_id=tracker.id,
            week=filter_week.isoformat() if filter_week else None,
            group=filter_group,
            # The new entry may fall on another page, so the list returns to page 1.
            **state_args(kept, DEFAULT_SORT, DEFAULT_DESCENDING, page=1),
        )
    )


def _render_edit(tracker: Tracker, entry: CompletionEntry, groups: list[Group], form, errors: list[str], status=200):
    return (
        render_template(
            "entries/edit.html",
            entry=entry,
            groups=groups,
            form=form,
            errors=errors,
            today=date.today(),
            **_page(tracker, "Edit entry"),
        ),
        status,
    )


@bp.route("/trackers/<int:tracker_id>/entries/<int:entry_id>/edit", methods=["GET", "POST"])
@require_tracker_role("editor")
def edit_entry(tracker_id: int, entry_id: int):
    tracker, db = g.tracker, get_session()
    refused = _refuse_if_archived(tracker, "entries.list_entries")
    if refused:
        return refused
    entry = db.get(CompletionEntry, entry_id)
    if entry is None or entry.tracker_id != tracker.id:
        abort(404)
    # Active groups, plus the entry's own group when it has since been retired (it may be kept, not chosen).
    groups = [grp for grp in _ordered_groups(db, tracker) if not grp.retired or grp.id == entry.group_id]
    if request.method == "GET":
        form = {
            "group_id": str(entry.group_id),
            "entry_date": entry.entry_date.isoformat(),
            "quantity": str(entry.quantity),
            "note": entry.note or "",
        }
        return _render_edit(tracker, entry, groups, form, [])
    submitted, errors = _read_entry_form(db, tracker, request.form, own_group_id=entry.group_id)
    if errors:
        return _render_edit(tracker, entry, groups, request.form, errors, status=400)
    group, new_date, week_ending, quantity = submitted
    note = (request.form.get("note") or "").strip()
    before: dict = {}
    after: dict = {}
    for field, old, new in (
        ("entry_date", entry.entry_date.isoformat(), new_date.isoformat()),
        ("group_id", entry.group_id, group.id),
        ("quantity", entry.quantity, quantity),
        ("note", entry.note or "", note),
    ):
        if old != new:
            before[field], after[field] = old, new
    if not before:
        flash(NO_CHANGES_MESSAGE, "info")
        return redirect(url_for("entries.list_entries", tracker_id=tracker.id))
    if "group_id" in before:
        old_group = db.get(Group, entry.group_id)
        before["group"], after["group"] = (old_group.name if old_group else None), group.name
    entry.group_id, entry.entry_date, entry.week_ending = group.id, new_date, week_ending
    entry.quantity, entry.note = quantity, note
    # The entry's date and group always name which entry it was, beside the fields that changed.
    context = {"entry_date": new_date.isoformat(), "group": group.name}
    _audit(db, tracker, "entry_updated", "entry", entry.id, {**context, **change(before, after)})
    db.commit()
    flash(f"Updated the entry for {group.name} on {format_date(new_date)}.", "success")
    return redirect(url_for("entries.list_entries", tracker_id=tracker.id))


@bp.post("/trackers/<int:tracker_id>/entries/<int:entry_id>/delete")
@require_tracker_role("editor")
def delete_entry(tracker_id: int, entry_id: int):
    tracker, db = g.tracker, get_session()
    refused = _refuse_if_archived(tracker, "entries.list_entries")
    if refused:
        return refused
    entry = db.get(CompletionEntry, entry_id)
    if entry is None or entry.tracker_id != tracker.id:
        abort(404)
    _audit(
        db,
        tracker,
        "entry_deleted",
        "entry",
        entry.id,
        {"group_id": entry.group_id, "entry_date": entry.entry_date.isoformat(), "quantity": entry.quantity},
    )
    db.delete(entry)
    db.commit()
    flash("Entry deleted.", "success")
    return redirect(url_for("entries.list_entries", tracker_id=tracker.id))


# --- Targets -------------------------------------------------------------------------------------------------


@bp.route("/trackers/<int:tracker_id>/targets", methods=["GET", "POST"])
@require_tracker_role("editor")
def targets(tracker_id: int):
    tracker, db = g.tracker, get_session()
    weeks = week_endings(tracker.first_week_ending, tracker.last_week_ending)
    rows = {w.week_ending: w for w in db.scalars(select(Week).where(Week.tracker_id == tracker.id))}
    if request.method == "POST":
        refused = _refuse_if_archived(tracker, "entries.targets")
        if refused:
            return refused
        new_targets, errors = parse_targets(request.form, weeks)
        new_notes, note_errors = parse_target_notes(request.form, weeks)
        errors += note_errors
        if errors:
            for message in errors:
                flash(message, "danger")
            return _render_targets(tracker, weeks, rows, request.form, 400)
        changed: dict[str, list] = {}
        for week, value in new_targets.items():
            note = new_notes[week]
            row = rows.get(week)
            old = row.target if row else None
            old_note = row.note if row else ""
            if row is None:
                if value is None and not note:
                    continue
                db.add(Week(tracker_id=tracker.id, week_ending=week, target=value, note=note))
            else:
                row.target = value  # imported_actual is left untouched
                row.note = note
            if old != value:
                changed[week.isoformat()] = [old, value]
            if old_note != note:
                changed[f"{week.isoformat()} note"] = [old_note, note]
        if changed:
            _audit(db, tracker, "targets_updated", "tracker", tracker.id, changed)
        db.commit()
        flash("Targets saved.", "success")
        return redirect(url_for("entries.targets", tracker_id=tracker.id))
    values = {f"target-{w.isoformat()}": "" if r.target is None else str(r.target) for w, r in rows.items()}
    values.update({f"note-{w.isoformat()}": r.note for w, r in rows.items() if r.note})
    return _render_targets(tracker, weeks, rows, values, 200)


# Trackers longer than this fold their finished months on the Targets page; shorter ones show every month as before.
FOLD_AFTER_WEEKS = 52


class TargetYear(NamedTuple):
    """One year of the Targets page: its months (each a list of week endings), finished ones apart."""

    year: int
    finished: list[list[date]]
    open: list[list[date]]


def target_years(weeks: list[date], today: date) -> list[TargetYear]:
    """The weeks by year and month. A month is finished when its last week ending is before ``today``."""
    months: list[list[date]] = []
    for week in weeks:
        if months and (months[-1][0].year, months[-1][0].month) == (week.year, week.month):
            months[-1].append(week)
        else:
            months.append([week])
    years: list[TargetYear] = []
    for month in months:
        if not years or years[-1].year != month[0].year:
            years.append(TargetYear(month[0].year, [], []))
        (years[-1].finished if month[-1] < today else years[-1].open).append(month)
    return years


def _render_targets(tracker: Tracker, weeks: list[date], rows: dict, form, status: int):
    today = date.today()
    position = compute_position(get_session(), tracker, None, today)
    actuals = {r.week_ending: r.actual for r in position.rows if r.state == COMPLETE}
    saved = {w: r.target for w, r in rows.items() if r.target is not None}
    planned = sum(saved.values())
    past = [w for w in weeks if w in actuals]
    return (
        render_template(
            "entries/targets.html",
            weeks=weeks,
            years=target_years(weeks, today),
            fold=len(weeks) > FOLD_AFTER_WEEKS,
            fold_open=status != 200,
            form=form,
            actuals=actuals,
            current_week=in_progress_week(today, tracker.week_ending_weekday),
            scope=position.headline.total_scope,
            planned=planned,
            unplanned=position.headline.total_scope - tracker.completed_before_first - planned,
            done_to_date=sum(actuals[w] or 0 for w in past),
            planned_to_date=sum(saved.get(w, 0) for w in past),
            last_planned=max(saved) if saved else None,
            format_date=format_date,
            note_max=TARGET_NOTE_MAX,
            **_page(tracker, "Weekly targets"),
        ),
        status,
    )


# --- Weekly inputs -------------------------------------------------------------------------------------------


@bp.route("/trackers/<int:tracker_id>/inputs", methods=["GET", "POST"])
@require_tracker_role("editor")
def inputs(tracker_id: int):
    tracker, db = g.tracker, get_session()
    weeks = week_endings(tracker.first_week_ending, tracker.last_week_ending)
    requested = request.args.get("week")
    week = parse_date(requested) if requested else default_report_week(tracker, date.today())
    if week not in weeks:
        abort(404)
    row = db.get(ReportInput, (tracker.id, week))
    if request.method == "POST":
        refused = _refuse_if_archived(tracker, "entries.inputs")
        if refused:
            return refused
        values, errors = validate_inputs_form(request.form)
        if errors:
            return _render_inputs(tracker, weeks, week, row, request.form, errors, 400)
        old = (
            {k: getattr(row, k) for k in values}
            if row is not None
            else {"status": None, "headline": "", "decisions": ""}
        )
        if row is None:
            row = ReportInput(tracker_id=tracker.id, week_ending=week)
            db.add(row)
        for key, value in values.items():
            setattr(row, key, value)
        row.prepared_by = current_user().id
        row.updated_at = datetime.now(timezone.utc)
        changed = {k: [old[k], v] for k, v in values.items() if old[k] != v}
        _audit(db, tracker, "inputs_saved", "report_input", week.isoformat(), changed)
        db.commit()
        flash("Weekly update saved.", "success")
        return redirect(url_for("entries.inputs", tracker_id=tracker.id, week=week.isoformat()))
    form = {"status": row.status or "", "headline": row.headline, "decisions": row.decisions} if row else {}
    return _render_inputs(tracker, weeks, week, row, form, [], 200)


# letters NFKD does not decompose
_FILE_NAME_LETTERS = str.maketrans(
    {"ß": "ss", "Æ": "AE", "æ": "ae", "Œ": "OE", "œ": "oe", "Ø": "O", "ø": "o", "Ł": "L", "ł": "l", "Đ": "D", "đ": "d"}
)
REMINDER_FAILED = "The calendar reminder could not be sent now. It will be tried again shortly."
REMINDER_NOT_SET_UP = "Email is not set up in this application yet. The reminder will be sent once it is."


def _back_to_inputs(tracker: Tracker):
    """Return to the Weekly update tab, on the week the form came from when it names one."""
    week = parse_date(request.form.get("week"))
    return redirect(url_for("entries.inputs", tracker_id=tracker.id, **({"week": week.isoformat()} if week else {})))


def _reminder_row(db, user_id: int, tracker_id: int) -> CalendarReminder:
    """The person's reminder row, created if absent. Of two first submits at once, the loser reads the winner's row."""
    key = (user_id, tracker_id)
    row = db.get(CalendarReminder, key)
    if row is None:
        row = CalendarReminder(user_id=user_id, tracker_id=tracker_id, sequence=0, sent_state="none")
        db.add(row)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            row = db.get(CalendarReminder, key)
    return row


@bp.post("/trackers/<int:tracker_id>/calendar-reminder")
@require_tracker_role("editor")
def calendar_reminder(tracker_id: int):
    """Switch the person's own calendar reminder on or off (the ``enabled`` field is ``on`` or absent)."""
    tracker, db, user = g.tracker, get_session(), current_user()
    refused = _refuse_if_archived(tracker, "entries.inputs")
    if refused:
        return refused
    enabled = request.form.get("enabled") == "on"
    row = _reminder_row(db, user.id, tracker.id)
    if bool(row.enabled) != enabled:
        record_event(db, user.id, tracker.id, "switched_on" if enabled else "switched_off", "By you")
    row.enabled = enabled
    row.last_error = None
    action = sync_reminder(db, row, datetime.now(timezone.utc))
    if action is None:
        failed = row.last_error is not None
        if not failed:
            db.commit()
        if failed:
            flash(REMINDER_FAILED, "danger")
        elif (enabled or row.sent_state == "sent") and not email_set_up(db):
            flash(REMINDER_NOT_SET_UP, "success")
        else:
            flash(f"Calendar reminder is {'on' if enabled else 'off'}.", "success")
    elif action == "cancel":
        flash(f"Calendar reminder switched off. A cancellation was sent to {user.email}.", "success")
    else:
        flash(f"Calendar reminder sent to {user.email}.", "success")
    return _back_to_inputs(tracker)


@bp.post("/trackers/<int:tracker_id>/calendar-reminder/resend")
@require_tracker_role("editor")
def calendar_reminder_resend(tracker_id: int):
    """Send the person's calendar reminder again as an update to the same series."""
    tracker, db, user = g.tracker, get_session(), current_user()
    refused = _refuse_if_archived(tracker, "entries.inputs")
    if refused:
        return refused
    row = db.get(CalendarReminder, (user.id, tracker.id))
    if row is None or not row.enabled:
        flash("Switch the calendar reminder on first.", "danger")
        return _back_to_inputs(tracker)
    row.last_error = None
    if sync_reminder(db, row, datetime.now(timezone.utc), force=True) is None:
        failed = row.last_error is not None
        db.commit()
        if failed or email_set_up(db):
            flash(REMINDER_FAILED, "danger")
        else:
            flash(REMINDER_NOT_SET_UP, "success")
    else:
        flash(f"Calendar reminder sent again to {user.email}.", "success")
    return _back_to_inputs(tracker)


@bp.get("/trackers/<int:tracker_id>/calendar-reminder.ics")
@require_tracker_role("editor")
def calendar_reminder_ics(tracker_id: int):
    """The person's reminder as a file to open in any calendar (no attendee, so nothing is emailed or updated)."""
    tracker, db, user = g.tracker, get_session(), current_user()
    refused = _refuse_if_archived(tracker, "entries.inputs")
    if refused:
        return refused
    row = db.get(CalendarReminder, (user.id, tracker.id))
    sequence = row.sequence if row is not None and row.sent_state == "sent" else 0
    organizer = smtp.get_smtp_config(db).get("from_") or user.email
    series = series_for(tracker, user, inputs_url(tracker.id))
    text = build_calendar(series, organizer, user.email, "PUBLISH", sequence, datetime.now(timezone.utc))
    plain = "".join(
        c
        for c in unicodedata.normalize("NFKD", tracker.name.translate(_FILE_NAME_LETTERS))
        if not unicodedata.combining(c)
    )
    filename = f"{re.sub(r'[^A-Za-z0-9 _-]', '', plain).strip()} reminder.ics".strip()
    record_event(db, user.id, tracker.id, "downloaded", filename)
    db.commit()
    return Response(
        text,
        mimetype="text/calendar",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _upcoming_week_ending(tracker: Tracker) -> date | None:
    """The week-ending day of the next reminder that has not gone yet; ``None`` after the last."""
    return next_reminder(tracker, datetime.now(timezone.utc))


def _history_context(tracker: Tracker, db, user: User) -> dict:
    """What the history shows: the reminder in a line and the person's own events, newest first."""
    week = parse_date(request.args.get("week"))
    zone = ZoneInfo(tracker.send_timezone)
    row = db.get(CalendarReminder, (user.id, tracker.id))
    series = series_for(tracker, user, inputs_url(tracker.id))
    enabled = bool(row and row.enabled)
    if not enabled:
        state = "Off"
    elif row.sent_state == "sent":
        up_to_date = row.sent_fingerprint == fingerprint(series)
        state = "On \u00b7 up to date" if up_to_date else "On \u00b7 update not sent yet"
    else:
        state = "On \u00b7 not sent yet"
    upcoming = _upcoming_week_ending(tracker)
    events = []
    for event in events_for(db, user.id, tracker.id):
        local = event.at.astimezone(zone)
        label = EVENT_LABELS[event.kind]
        events.append(
            {
                "when": f"{local.day} {local:%b %Y}, {local:%H:%M}",
                # Events of one request share a time (the transaction start), so the id breaks the tie.
                "iso": f"{event.at.astimezone(timezone.utc):%Y-%m-%dT%H:%M:%S}.{event.id:012d}",
                "label": label,
                "detail": event.detail,
                "group": EVENT_GROUPS[event.kind],
                "search": f"{label} {event.detail}".lower(),
            }
        )
    return {
        "tracker": tracker,
        "enabled": enabled,
        "state": state,
        "description": describe_series(series),
        "next_date": f"{upcoming:%a} {upcoming.day} {upcoming:%b %Y}" if enabled and upcoming else None,
        "events": events,
        "email": user.email,
        "sent": enabled and row.sent_state == "sent",
        "week": week,
    }


@bp.get("/trackers/<int:tracker_id>/calendar-reminder/history")
@require_tracker_role("editor")
def calendar_reminder_history(tracker_id: int):
    """The person's reminder history on a page of its own (the panel's content, for visitors without JavaScript)."""
    refused = _refuse_if_archived(g.tracker, "entries.inputs")
    if refused:
        return refused
    context = _history_context(g.tracker, get_session(), current_user())
    return render_template("entries/reminder_history.html", **{**context, **_page(g.tracker, "Weekly update")})


@bp.get("/trackers/<int:tracker_id>/calendar-reminder/history/panel")
@require_tracker_role("editor")
def calendar_reminder_history_panel(tracker_id: int):
    """The history as a fragment for the side panel."""
    refused = _refuse_if_archived(g.tracker, "entries.inputs")
    if refused:
        return refused
    context = _history_context(g.tracker, get_session(), current_user())
    return get_template_attribute("entries/_reminder_history.html", "history_panel")(**context)


def _past_updates(db, past_weeks, saved) -> list[dict]:
    """One row per week before the shown one, newest first, for the Past updates table."""
    ids = {saved[w].prepared_by for w in past_weeks if w in saved and saved[w].prepared_by}
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    rows = []
    for w in reversed(past_weeks):
        entry = saved.get(w)
        written = bool(entry and (entry.status or entry.headline))
        status = entry.status if written else None
        rows.append(
            {
                "week": w,
                "written": written,
                "status": status,
                "token": (status.lower() if status else "nostatus") if written else "unwritten",
                "headline": (entry.headline or "") if written else "",
                "decisions": (entry.decisions or "") if written else "",
                "prepared_by": names.get(entry.prepared_by, "a former user") if written and entry.prepared_by else "",
            }
        )
    return rows


def _past_counts(rows: list[dict]) -> dict:
    counts = {"all": len(rows)}
    for token in ("green", "amber", "red", "unwritten"):
        counts[token] = sum(1 for r in rows if r["token"] == token)
    return counts


def _render_inputs(tracker: Tracker, weeks, week: date, row, form, errors: list[str], status: int):
    db = get_session()
    today = date.today()
    preparer = db.get(User, row.prepared_by) if row and row.prepared_by else None
    reminder = db.get(CalendarReminder, (current_user().id, tracker.id))
    reminder_sent_on = None
    if reminder and reminder.sent_at:
        sent_day = reminder.sent_at.astimezone(ZoneInfo(tracker.send_timezone)).date()
        reminder_sent_on = f"{sent_day.day} {sent_day:%b %Y}"  # as the history writes dates
    saved = {r.week_ending: r for r in db.scalars(select(ReportInput).where(ReportInput.tracker_id == tracker.id))}
    index = weeks.index(week)
    previous = saved.get(weeks[index - 1]) if index else None
    current_week = in_progress_week(today, tracker.week_ending_weekday)
    # On the week-ending day itself no week is in progress (``None``): that day's week has started, so it counts.
    past = _past_updates(db, [w for w in weeks[:index] if w <= (current_week or today)], saved)
    risks = list(db.scalars(select(Risk).where(Risk.tracker_id == tracker.id, Risk.status != "Closed")))
    sent_at = db.scalar(
        select(func.max(ReportSend.sent_at)).where(
            ReportSend.tracker_id == tracker.id,
            ReportSend.week_ending == week,
            ReportSend.status == "sent",
            ReportSend.trigger == "scheduled",  # a manual send does not move the deadline
        )
    )
    deadline_text, deadline_tone = deadline(tracker, week, sent_at, datetime.now(timezone.utc))
    upcoming = _upcoming_week_ending(tracker)
    return (
        render_template(
            "entries/inputs.html",
            week_state_text=week_state(row),
            deadline_text=deadline_text,
            deadline_tone=deadline_tone,
            short_date=short_date,
            reminder_time=f"{START:%H:%M}",
            reminder_next=f"{upcoming:%a} {upcoming.day} {upcoming:%b}, {START:%H:%M}" if upcoming else None,
            email_ready=email_set_up(db),
            weeks=weeks,
            week=week,
            row=row,
            preparer=preparer,
            form=form,
            errors=errors,
            rag_values=RAG_VALUES,
            saved=saved,
            past=past,
            past_counts=_past_counts(past),
            previous=previous if previous and (previous.status or previous.headline or previous.decisions) else None,
            prev_week=weeks[index - 1] if index else None,
            next_week=weeks[index + 1] if index + 1 < len(weeks) else None,
            latest_week=default_report_week(tracker, today),
            current_week=current_week,
            today=today,
            headline=compute_position(db, tracker, week, today).headline,
            red_risks=sum(1 for r in risks if r.rag == "Red"),
            overdue_risks=sum(
                1 for r in risks if r.rag == "Red" and r.target_date and r.target_date < min(week, today)
            ),
            format_date=format_date,
            reminder=reminder,
            reminder_sent_on=reminder_sent_on,
            **_page(tracker, "Weekly update"),
        ),
        status,
    )


# --- Risks ---------------------------------------------------------------------------------------------------


def _risk_context(db, tracker: Tracker) -> dict:
    return {"groups": _ordered_groups(db, tracker), "rag_values": RAG_VALUES, "statuses": RISK_STATUSES}


@bp.route("/trackers/<int:tracker_id>/risks", methods=["GET", "POST"])
@require_tracker_role("editor")
def risks(tracker_id: int):
    tracker, db = g.tracker, get_session()
    context = _risk_context(db, tracker)
    if request.method == "POST":
        refused = _refuse_if_archived(tracker, "entries.risks")
        if refused:
            return refused
        values, errors = validate_risk_form(request.form, [grp.id for grp in context["groups"]])
        existing = list(db.scalars(select(Risk.ref).where(Risk.tracker_id == tracker.id)))
        if not errors and values["ref"] and values["ref"] in existing:
            errors.append("That reference is already used.")
        if errors:
            return _render_risk_form(tracker, None, context, request.form, errors, 400)
        values["ref"] = values["ref"] or next_risk_ref(existing)
        risk = Risk(tracker_id=tracker.id, **values)
        db.add(risk)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return _render_risk_form(tracker, None, context, request.form, ["That reference is already used."], 400)
        _audit(db, tracker, "risk_created", "risk", risk.id, {"ref": risk.ref})
        db.commit()
        flash(f"Risk {risk.ref} added.", "success")
        return redirect(url_for("entries.risks", tracker_id=tracker.id))
    items = db.scalars(select(Risk).where(Risk.tracker_id == tracker.id).order_by(Risk.id)).all()
    today = date.today()
    # Open risks in the report's Top risks order, so the register reads the same as the report.
    live = select_top_risks(items, limit=len(items))
    overdue = {r.id for r in live if r.target_date is not None and r.target_date < today}
    counts = {rag: sum(1 for r in live if r.rag == rag) for rag in RAG_VALUES}
    counts.update({"open": len(live), "none": sum(1 for r in live if not r.rag), "overdue": len(overdue)})
    return render_template(
        "entries/risks.html",
        risks=live,
        closed=[r for r in items if r.status == "Closed"],
        overdue=overdue,
        counts=counts,
        today=today,
        group_names={grp.id: grp.name for grp in context["groups"]},
        format_date=format_date,
        **_page(tracker, "Risks"),
    )


@bp.get("/trackers/<int:tracker_id>/risks/new")
@require_tracker_role("editor")
def new_risk(tracker_id: int):
    tracker, db = g.tracker, get_session()
    return _render_risk_form(tracker, None, _risk_context(db, tracker), {}, [], 200)


def _render_risk_form(tracker: Tracker, risk: Risk | None, context: dict, form, errors: list[str], status: int):
    title = f"Risk {risk.ref}" if risk else "New risk"
    next_ref = None
    if risk is None:
        next_ref = next_risk_ref(list(get_session().scalars(select(Risk.ref).where(Risk.tracker_id == tracker.id))))
    return (
        render_template("entries/risk_form.html", risk=risk, form=form, errors=errors, next_ref=next_ref,
                        today=date.today(), format_date=format_date, **context, **_page(tracker, title)),
        status,
    )  # fmt: skip


@bp.route("/trackers/<int:tracker_id>/risks/<int:risk_id>", methods=["GET", "POST"])
@require_tracker_role("editor")
def edit_risk(tracker_id: int, risk_id: int):
    tracker, db = g.tracker, get_session()
    item = db.get(Risk, risk_id)
    if item is None or item.tracker_id != tracker.id:
        abort(404)
    context = _risk_context(db, tracker)

    def render(form, errors, status):
        return _render_risk_form(tracker, item, context, form, errors, status)

    if request.method == "GET":
        form = {
            "ref": item.ref,
            "description": item.description,
            "impact": item.impact,
            "group_id": "" if item.group_id is None else str(item.group_id),
            "owner_role": item.owner_role,
            "raised_on": item.raised_on.isoformat() if item.raised_on else "",
            "target_date": item.target_date.isoformat() if item.target_date else "",
            "status": item.status,
            "rag": item.rag or "",
            "latest_update": item.latest_update,
        }
        return render(form, [], 200)
    refused = _refuse_if_archived(tracker, "entries.risks")
    if refused:
        return refused
    values, errors = validate_risk_form(request.form, [grp.id for grp in context["groups"]])
    values["ref"] = values["ref"] or item.ref
    if not errors and values["ref"] != item.ref:
        clash = db.scalar(select(Risk.id).where(Risk.tracker_id == tracker.id, Risk.ref == values["ref"]))
        if clash is not None:
            errors.append("That reference is already used.")
    if errors:
        return render(request.form, errors, 400)
    changed = {}
    for key, value in values.items():
        old = getattr(item, key)
        if old != value:
            changed[key] = [_jsonable(old), _jsonable(value)]
            setattr(item, key, value)
    if changed:
        _audit(db, tracker, "risk_updated", "risk", item.id, changed)
    db.commit()
    flash(f"Risk {item.ref} saved.", "success")
    return redirect(url_for("entries.risks", tracker_id=tracker.id))


@bp.post("/trackers/<int:tracker_id>/risks/<int:risk_id>/delete")
@require_tracker_role("editor")
def delete_risk(tracker_id: int, risk_id: int):
    tracker, db = g.tracker, get_session()
    refused = _refuse_if_archived(tracker, "entries.risks")
    if refused:
        return refused
    item = db.get(Risk, risk_id)
    if item is None or item.tracker_id != tracker.id:
        abort(404)
    _audit(db, tracker, "risk_deleted", "risk", item.id, {"ref": item.ref, "description": item.description})
    db.delete(item)
    db.commit()
    flash(f"Risk {item.ref} deleted.", "success")
    return redirect(url_for("entries.risks", tracker_id=tracker.id))
