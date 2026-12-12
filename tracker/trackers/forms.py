"""Validation of tracker settings and group forms. Pure functions; no database or Flask access."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, time
from zoneinfo import ZoneInfo

from ..engine.weeks import first_week_ending, week_endings

RAG_VALUES = ("Green", "Amber", "Red")
WEEKDAY_ERROR = "The week-ending day cannot change once entries exist."

# Limits from the 2026-12-01 security review (findings 7, 8, 12 and 15): text the charts draw is bounded, a name that
# goes into an email subject holds no line break, dates stay well inside the calendar the code can count in, and a
# figure fits the database's integer column.
NAME_MAX, LABEL_MAX, DESCRIPTION_MAX = 150, 40, 2000
EARLIEST_DATE, LATEST_DATE = date(2000, 1, 1), date(2100, 12, 31)
MAX_FIGURE = 2**31 - 1
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def text_errors(name: str, unit_label: str, group_label: str, description: str = "") -> list[str]:
    """The length and control-character errors of a tracker's texts (also used by Import workbook)."""
    errors: list[str] = []
    for label, value, most in (
        ("The name", name, NAME_MAX),
        ("The unit being counted", unit_label, LABEL_MAX),
        ("The grouping label", group_label, LABEL_MAX),
    ):
        if len(value) > most:
            errors.append(f"{label} must be at most {most} characters.")
        if _CONTROL_RE.search(value):
            errors.append(f"{label} cannot contain line breaks or other control characters.")
    if len(description) > DESCRIPTION_MAX:
        errors.append(f"The description must be at most {DESCRIPTION_MAX} characters.")
    return errors


def date_error(label: str, value: date | None) -> str | None:
    """An error when ``value`` lies outside the years the app accepts (also used by Import workbook)."""
    if value is not None and not EARLIEST_DATE <= value <= LATEST_DATE:
        return f"{label} must be between {EARLIEST_DATE.year} and {LATEST_DATE.year}."
    return None


def figure_error(label: str, value: int | None) -> str | None:
    """An error when ``value`` is negative or too large for the database."""
    if value is None or value < 0:
        return f"{label} must be a whole number, zero or more."
    if value > MAX_FIGURE:
        return f"{label} must be at most {MAX_FIGURE:,}."
    return None


def parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def parse_int(value: str | None) -> int | None:
    try:
        return int((value or "").strip())
    except ValueError:
        return None


def _text(form: Mapping[str, str], key: str) -> str:
    return (form.get(key) or "").strip()


def validate_tracker_form(form: Mapping[str, str], *, locked_weekday: int | None = None) -> tuple[dict, list[str]]:
    """Validate tracker settings.

    ``locked_weekday`` is the current week-ending day when entries exist (so it cannot change), otherwise ``None``.
    The "start date" may be any date; it is stored as the first week-ending on or after it.
    """
    errors: list[str] = []
    values: dict = {
        "name": _text(form, "name"),
        "unit_label": _text(form, "unit_label"),
        "group_label": _text(form, "group_label"),
        "description": _text(form, "description"),
    }
    if not values["name"]:
        errors.append("A name is required.")
    errors.extend(text_errors(values["name"], values["unit_label"], values["group_label"], values["description"]))

    weekday = parse_int(form.get("week_ending_weekday"))
    if weekday is None or not 0 <= weekday <= 6:
        errors.append("Choose the week-ending day.")
        weekday = None
    elif locked_weekday is not None and weekday != locked_weekday:
        errors.append(WEEKDAY_ERROR)
    values["week_ending_weekday"] = weekday

    start = parse_date(form.get("start_date"))
    last = parse_date(form.get("last_week_ending"))
    if start is None:
        errors.append("Enter a valid first week-ending date.")
    if last is None:
        errors.append("Enter a valid last week-ending date.")
    for label, value in (("The first week-ending", start), ("The last week-ending", last)):
        error = date_error(label, value)
        if error:
            errors.append(error)
    if any(date_error("", value) for value in (start, last)):
        start = last = None  # outside the calendar the week arithmetic can count in
    if weekday is not None and start is not None:
        first = first_week_ending(start, weekday)
        values["first_week_ending"] = first
        if last is not None:
            if last.weekday() != weekday:
                errors.append("The last week-ending must fall on the week-ending day.")
            else:
                try:
                    week_endings(first, last)
                except ValueError:
                    if last < first:
                        errors.append("The last week-ending cannot be before the first.")
                    else:
                        errors.append("The last week-ending must be at most 104 weeks (2 years) after the first.")
            values["last_week_ending"] = last

    target = _text(form, "target_completion")
    values["target_completion"] = parse_date(target)
    if target and values["target_completion"] is None:
        errors.append("Enter a valid target completion date.")
    error = date_error("The target completion date", values["target_completion"])
    if error:
        errors.append(error)

    before = parse_int(form.get("completed_before_first") or "0")
    if before is None or before < 0:
        errors.append("The quantity completed before the first week must be zero or more.")
    elif before > MAX_FIGURE:
        errors.append(f"The quantity completed before the first week must be at most {MAX_FIGURE:,}.")
    values["completed_before_first"] = before

    average = parse_int(form.get("moving_average_weeks") or "3")
    if average is None or not 1 <= average <= 12:
        errors.append("The moving-average period must be between 1 and 12 weeks.")
    values["moving_average_weeks"] = average
    return values, errors


TARGET_REASON_ERROR = "Keep the reason under 500 characters."


def validate_target_reason(form: Mapping[str, str]) -> tuple[str, str | None]:
    """The optional reason for moving the target posted on Settings, with its error."""
    reason = _text(form, "target_reason")
    return reason, (TARGET_REASON_ERROR if len(reason) > 500 else None)


_SEND_TIME_RE = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")


def validate_schedule_form(
    form: Mapping[str, str], *, current_time: time, current_timezone: str
) -> tuple[dict, list[str]]:
    """Validate the scheduled-sending fields. An absent send time or zone keeps its current value."""
    errors: list[str] = []
    values: dict = {"schedule_enabled": form.get("schedule_enabled") is not None}

    raw_time = _text(form, "send_time")
    send_time = current_time
    if raw_time:
        match = _SEND_TIME_RE.fullmatch(raw_time)
        if match is None:
            errors.append("Enter the send time as HH:MM, for example 17:00.")
        else:
            send_time = time(int(match.group(1)), int(match.group(2)))
    values["send_time"] = send_time

    zone = _text(form, "send_timezone") or current_timezone
    try:
        ZoneInfo(zone)
    except (ValueError, OSError, KeyError):  # ZoneInfoNotFoundError is a KeyError; bad keys raise ValueError
        errors.append(f"The time zone {zone!r} is not recognised. Use a name such as Europe/London.")
    values["send_timezone"] = zone
    return values, errors


def validate_group_form(form: Mapping[str, str]) -> tuple[dict, list[str]]:
    errors: list[str] = []
    name = _text(form, "name")
    if not name:
        errors.append("A name is required.")
    elif len(name) > NAME_MAX:
        errors.append(f"The name must be at most {NAME_MAX} characters.")
    elif _CONTROL_RE.search(name):
        errors.append("The name cannot contain line breaks or other control characters.")
    baseline = parse_int(form.get("baseline"))
    error = figure_error("The baseline", baseline)
    if error:
        errors.append(error)
    starting = parse_int(form.get("starting_completed") or "0")
    error = figure_error("The starting completed figure", starting)
    if error:
        errors.append(error)
    return {"name": name, "baseline": baseline, "starting_completed": starting}, errors


def validate_snapshot_form(form: Mapping[str, str]) -> tuple[dict, list[str]]:
    errors: list[str] = []
    ready = parse_int(form.get("ready_not_complete") or "0")
    if ready is None or ready < 0:
        errors.append("The ready-not-complete figure must be a whole number, zero or more.")
    planned_text = _text(form, "planned_completion")
    planned = parse_date(planned_text)
    if planned_text and planned is None:
        errors.append("Enter a valid planned completion date.")
    rag = _text(form, "rag") or None
    if rag is not None and rag not in RAG_VALUES:
        errors.append("The status must be Green, Amber or Red.")
    return {
        "ready_not_complete": ready,
        "planned_completion": planned,
        "rag": rag,
        "comment": _text(form, "comment"),
    }, errors
