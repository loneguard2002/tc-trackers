"""Fictional sample data for the guide's screenshots, and the screenshots taken of it.

Every name here is made up: a cabling tracker counted by site, and five sample people at example.com. Nothing real
ever appears in a picture.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from conftest import hashed_test_password
from sqlalchemy.orm import Session

from tracker.models import (
    BusinessLine,
    CompletionEntry,
    Group,
    Recipient,
    Region,
    ReportInput,
    Risk,
    Tracker,
    TrackerRegion,
    TrackerRole,
    User,
    Week,
)

# A Wednesday mid-tracker: six weeks are complete and the seventh has begun.
FROZEN_AT = datetime(2026, 10, 14, 9, 0, tzinfo=timezone.utc)

FIRST_WEEK = date(2026, 9, 4)
LAST_WEEK = date(2026, 12, 18)
WEEKLY_TARGET = 40

# (name, baseline, status, planned completion, ready, comment)
SITES = (
    ("North building", 260, "Green", date(2026, 11, 27), 6, "Floors 1 and 2 done; floor 3 next."),
    ("South building", 220, "Amber", date(2026, 12, 11), 4, "Waiting for ceiling tiles."),
    ("Warehouse", 160, "Green", date(2026, 12, 4), 0, ""),
)
# Completions per finished week, one figure per site in the order above; each is recorded on the Wednesday.
WEEKLY_COMPLETIONS = {
    date(2026, 9, 4): (14, 12, 6),
    date(2026, 9, 11): (16, 13, 9),
    date(2026, 9, 18): (17, 14, 10),
    date(2026, 9, 25): (15, 12, 9),
    date(2026, 10, 2): (18, 15, 11),
    date(2026, 10, 9): (16, 14, 9),
}
# The week in progress: (day, site, quantity).
THIS_WEEK = ((date(2026, 10, 12), 0, 8), (date(2026, 10, 13), 1, 7))


@dataclass(frozen=True)
class Sample:
    owner: User
    editor: User
    viewer: User
    admin: User
    tracker: Tracker
    empty_tracker: Tracker
    site: Group  # the North building, for screens about one site


@dataclass(frozen=True)
class Shot:
    user: str  # the Sample person who opens the screen
    path: str  # may contain {tracker}, {empty} and {site}
    selector: str  # the part of the screen the picture shows


SHOTS: dict[str, Shot] = {
    "owner-new-tracker": Shot("admin", "/trackers/new", "form.tracker-wizard"),
    "owner-groups": Shot("owner", "/trackers/{tracker}/groups", "section[aria-labelledby=section-groups]"),
    "owner-targets": Shot("owner", "/trackers/{tracker}/targets", "section[aria-labelledby=section-targets]"),
    "owner-access": Shot("admin", "/trackers/{tracker}/roles", "#section-give"),
    "owner-email": Shot("owner", "/trackers/{tracker}/mail", "#recipients"),
    "editor-entry": Shot("editor", "/trackers/{tracker}/entries", "form.quick-add"),
    "editor-group-status": Shot(
        "editor", "/trackers/{tracker}/groups/{site}", "section[aria-labelledby=section-status]"
    ),
    "editor-update": Shot("editor", "/trackers/{tracker}/inputs", "section[aria-labelledby=section-inputs]"),
    "editor-risks": Shot("editor", "/trackers/{tracker}/risks", "section[aria-labelledby=section-register]"),
    "viewer-glance": Shot("viewer", "/trackers/{tracker}/report?view=new", ".report-glance"),
    "viewer-downloads": Shot("viewer", "/trackers/{tracker}/report?view=new", "form.report-week"),
}


def _person(db: Session, name: str, is_admin: bool = False) -> User:
    user = User(
        email=f"{name.lower().replace(' ', '.')}@example.com",
        full_name=name,
        password_hash=hashed_test_password(),
        auth_source="local",
        status="active",
        is_admin=is_admin,
    )
    db.add(user)
    return user


def _tracker(db: Session, name: str, lead: User, line: BusinessLine, region: Region, description: str = "") -> Tracker:
    tracker = Tracker(
        name=name,
        unit_label="outlets",
        group_label="Site",
        description=description,
        week_ending_weekday=4,  # Friday
        first_week_ending=FIRST_WEEK,
        last_week_ending=LAST_WEEK,
        target_completion=LAST_WEEK,
        lead_user_id=lead.id,
        business_line_id=line.id,
    )
    db.add(tracker)
    db.flush()
    db.add(TrackerRegion(tracker_id=tracker.id, region_id=region.id))
    return tracker


def build_sample(db: Session) -> Sample:
    owner = _person(db, "Sample Owner")
    editor = _person(db, "Sample Editor")
    viewer = _person(db, "Sample Viewer")
    admin = _person(db, "Sample Administrator", is_admin=True)
    _person(db, "Sample Newcomer")  # no role yet, so the Access tab has someone to give one to
    line = BusinessLine(name="Facilities")
    region = Region(code="EMEA", name="Europe, Middle East and Africa")
    db.add_all([line, region])
    db.flush()

    tracker = _tracker(
        db, "Office cabling refresh", owner, line, region, "Replacing the network outlets in three buildings."
    )
    empty = _tracker(db, "New fit-out", owner, line, region)
    for user, role in ((owner, "owner"), (editor, "editor"), (viewer, "viewer")):
        db.add(TrackerRole(user_id=user.id, tracker_id=tracker.id, role=role))
    for user, role in ((owner, "owner"), (editor, "editor")):
        db.add(TrackerRole(user_id=user.id, tracker_id=empty.id, role=role))

    sites = []
    for order, (name, baseline, rag, planned, ready, comment) in enumerate(SITES, start=1):
        site = Group(
            tracker_id=tracker.id,
            name=name,
            baseline=baseline,
            rag=rag,
            planned_completion=planned,
            ready_not_complete=ready,
            comment=comment,
            sort_order=order,
        )
        db.add(site)
        sites.append(site)
    db.flush()

    week = FIRST_WEEK
    while week <= LAST_WEEK:
        db.add(Week(tracker_id=tracker.id, week_ending=week, target=WEEKLY_TARGET))
        week += timedelta(days=7)
    entries = [
        (ending - timedelta(days=2), index, quantity)
        for ending, quantities in WEEKLY_COMPLETIONS.items()
        for index, quantity in enumerate(quantities)
    ] + list(THIS_WEEK)
    for day, index, quantity in entries:
        db.add(
            CompletionEntry(
                tracker_id=tracker.id,
                group_id=sites[index].id,
                entry_date=day,
                week_ending=day + timedelta(days=(4 - day.weekday()) % 7),
                quantity=quantity,
                created_by=editor.id,
            )
        )

    db.add(
        Risk(
            tracker_id=tracker.id,
            ref="R1",
            description="Ceiling tiles arrive late",
            impact="Up to two weeks' delay on the South building.",
            group_id=sites[1].id,
            owner_role="Site lead",
            raised_on=date(2026, 10, 5),
            target_date=date(2026, 10, 30),
            status="Open",
            rag="Amber",
            latest_update="The supplier has confirmed delivery on 23 October.",
        )
    )
    updates = (  # (week, status, headline, decisions, written on)
        (date(2026, 9, 4), "Green", "", "", date(2026, 9, 4)),
        (date(2026, 9, 11), "Green", "", "", date(2026, 9, 11)),
        (date(2026, 9, 18), "Green", "", "", date(2026, 9, 18)),
        (date(2026, 9, 25), "Amber", "", "", date(2026, 9, 25)),
        (date(2026, 10, 2), "Green", "", "", date(2026, 10, 2)),
        (date(2026, 10, 9), "Green", "North building and Warehouse on plan.", "None this week.", date(2026, 10, 9)),
        (
            date(2026, 10, 16),
            "Amber",
            "South building waits for ceiling tiles; the others are on plan.",
            "Agree overtime on the South building once the tiles arrive.",
            date(2026, 10, 13),
        ),
    )
    for ending, status, headline, decisions, written in updates:
        db.add(
            ReportInput(
                tracker_id=tracker.id,
                week_ending=ending,
                status=status,
                headline=headline,
                decisions=decisions,
                prepared_by=editor.id,
                updated_at=datetime(written.year, written.month, written.day, 15, tzinfo=timezone.utc),
            )
        )
    db.add(Recipient(tracker_id=tracker.id, email=viewer.email, name=viewer.full_name))
    db.commit()
    return Sample(owner, editor, viewer, admin, tracker, empty, sites[0])
