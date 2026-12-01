"""Fictional sample data for the guide's screenshots, and the screenshots taken of it.

Every name here is made up: a cabling tracker counted by site, sample people at example.com (one of them waiting for
approval), two teams, a permission set, a region grant, two feedback requests, some activity and example email
server settings. Nothing real ever appears in a picture.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from conftest import hashed_test_password
from sqlalchemy.orm import Session

from tracker.models import (
    AppSetting,
    AuditLog,
    BusinessLine,
    ChangeNote,
    CompletionEntry,
    FeedbackMessage,
    FeedbackRequest,
    Group,
    PermissionSet,
    PermissionSetHolder,
    PermissionSetPermission,
    Recipient,
    Region,
    RegionGrant,
    ReportInput,
    Risk,
    Team,
    TeamMember,
    TeamParent,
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
# Two more trackers for Home: (name, baseline, status, planned completion, completions per finished week, headline).
EXTRA_TRACKERS = (
    ("Meeting room screens", 60, "Green", date(2026, 11, 20), 9, "All rooms on plan; two to fit."),
    ("Printer replacement", 80, "Red", date(2026, 11, 6), 3, "Delivery of the new printers is late."),
)
CREATED_AT = datetime(2026, 9, 1, 9, 0, tzinfo=timezone.utc)  # when the sample trackers were set up
# Example email server settings for the Email settings picture: made-up values only, never a real server.
SMTP_SETTINGS = {
    "smtp_host": "smtp.example.com",
    "smtp_port": "587",
    "smtp_auth": "plain",
    "smtp_user": "tracker@example.com",
    "smtp_from": "tracker@example.com",
}


@dataclass(frozen=True)
class Sample:
    owner: User
    editor: User
    viewer: User
    admin: User
    tracker: Tracker
    empty_tracker: Tracker
    site: Group  # the North building, for screens about one site
    region: Region  # EMEA, for the region's Access page

    def path_values(self) -> dict[str, int]:
        """The values a ``Shot.path`` may name."""
        return {
            "tracker": self.tracker.id,
            "empty": self.empty_tracker.id,
            "site": self.site.id,
            "region": self.region.id,
            "editor": self.editor.id,
        }


@dataclass(frozen=True)
class Shot:
    user: str  # the Sample person who opens the screen
    path: str  # may contain the names in Sample.path_values: {tracker}, {empty}, {site}, {region} and {editor}
    selector: str  # the part of the screen the picture shows
    until: str | None = None  # when set, the picture runs from the top of ``selector`` to the bottom of this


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
    "admin-users": Shot("admin", "/admin/users", "#main-content > .settings"),
    "admin-teams": Shot("admin", "/admin/teams?view=new", ".teams-simple-layout"),
    "admin-new-team": Shot("admin", "/admin/teams?view=new&new=1", ".structure-card"),
    # Sign-in blocks are timed by the database clock, which the frozen time cannot hold still, so the picture shows
    # the page with nobody blocked.
    "admin-sign-in": Shot(
        "admin", "/admin/sign-in-protection", ".sign-in-summary", "section[aria-labelledby=section-recent]"
    ),
    "admin-lists": Shot("admin", "/admin/regions", ".list-page"),
    "admin-import": Shot("admin", "/import", "#main-content > .settings"),
    "admin-archive": Shot("admin", "/trackers/{tracker}/settings", "#archive"),
    # The Viewer reaches every sample tracker (through the region), so Home shows all four.
    "start-home-cards": Shot("viewer", "/", ".home-head", ".tracker-cards"),
    "start-home-list": Shot("viewer", "/?layout=list", "[data-home-list]"),
    "start-home-tools": Shot("viewer", "/", "[data-home-tools]"),
    "start-feedback": Shot("viewer", "/feedback/new", ".feedback-page"),
    "start-whats-new": Shot("viewer", "/whats-new?all=1", ".whatsnew-page"),
    # Shown as the administrator, who holds Archive trackers, so the Archive part appears under the other two.
    "owner-settings": Shot("admin", "/trackers/{tracker}/settings", "#schedule", "#archive"),
    # The mail server part only: the rest of the page holds addresses the sample does not set.
    "admin-smtp": Shot(
        "admin", "/admin/smtp", "section[aria-labelledby=section-server]", "section[aria-labelledby=section-auth]"
    ),
    "admin-activity": Shot("admin", "/admin/activity/overview", ".act-overview", "#heatmap"),
    "admin-feedback": Shot("admin", "/admin/feedback", "#main-content > .settings"),
    "admin-whats-new": Shot("admin", "/admin/whats-new", ".whatsnew-panel"),
    "admin-permsets": Shot("admin", "/admin/permission-sets", ".perm-cards"),
    "admin-region-access": Shot("admin", "/admin/regions/{region}/access", ".list-page"),
    "admin-make-admin": Shot("admin", "/admin/users/{editor}/access", ".access-person"),
}


def _person(db: Session, name: str, is_admin: bool = False, status: str = "active") -> User:
    user = User(
        email=f"{name.lower().replace(' ', '.')}@example.com",
        full_name=name,
        password_hash=hashed_test_password(),
        auth_source="local",
        status=status,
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
        created_at=CREATED_AT,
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
                created_at=datetime(day.year, day.month, day.day, 10, tzinfo=timezone.utc),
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
    _extra_trackers(db, owner, editor, line, region)
    db.add(Recipient(tracker_id=tracker.id, email=viewer.email, name=viewer.full_name))
    _administration(db, owner, editor, viewer, admin, tracker, region, entries)
    db.commit()
    return Sample(owner, editor, viewer, admin, tracker, empty, sites[0], region)


def _extra_trackers(db: Session, owner: User, editor: User, line: BusinessLine, region: Region) -> None:
    """Two small trackers, one Green and ahead and one Red and late, so Home shows colours, a forecast and a sort."""
    for name, baseline, rag, planned, weekly, headline in EXTRA_TRACKERS:
        tracker = _tracker(db, name, owner, line, region)
        db.add(TrackerRole(user_id=owner.id, tracker_id=tracker.id, role="owner"))
        site = Group(
            tracker_id=tracker.id,
            name="All sites",
            baseline=baseline,
            rag=rag,
            planned_completion=planned,
            sort_order=1,
        )
        db.add(site)
        db.flush()
        week = FIRST_WEEK
        while week <= LAST_WEEK:
            db.add(Week(tracker_id=tracker.id, week_ending=week, target=WEEKLY_TARGET // 4))
            week += timedelta(days=7)
        for ending in WEEKLY_COMPLETIONS:
            day = ending - timedelta(days=2)
            db.add(
                CompletionEntry(
                    tracker_id=tracker.id,
                    group_id=site.id,
                    entry_date=day,
                    week_ending=ending,
                    quantity=weekly,
                    created_by=editor.id,
                    created_at=_at(day, 10),
                )
            )
        for ending in WEEKLY_COMPLETIONS:
            db.add(
                ReportInput(
                    tracker_id=tracker.id,
                    week_ending=ending,
                    status=rag,
                    headline=headline if ending == date(2026, 10, 9) else "",
                    decisions="",
                    prepared_by=editor.id,
                    updated_at=_at(ending, 15),
                )
            )


def _at(day: date, hour: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)


def _administration(
    db: Session,
    owner: User,
    editor: User,
    viewer: User,
    admin: User,
    tracker: Tracker,
    region: Region,
    entries: list[tuple[date, int, int]],
) -> None:
    """What the administrator pictures need: a person waiting for approval, more regions, teams, permission sets, a
    region grant, feedback, activity and example email settings."""
    applicant = _person(db, "Sample Applicant", status="pending")
    applicant.auth_source, applicant.password_hash, applicant.sso_subject = "sso", None, "sample-applicant"
    db.add_all([Region(code="AMER", name="Americas", colour=2), Region(code="APAC", name="Asia Pacific", colour=3)])
    services = Team(name="Building services", description="Runs the office buildings.", region_id=region.id)
    crew = Team(name="Cabling crew", description="Fits the network outlets.", region_id=region.id)
    db.add_all([services, crew])
    db.flush()
    db.add(TeamParent(team_id=crew.id, parent_id=services.id, is_main=True))
    db.add_all(
        [
            TeamMember(team_id=services.id, user_id=owner.id, role="owner"),
            TeamMember(team_id=crew.id, user_id=editor.id, role="editor"),
        ]
    )
    tracker.team_id = services.id
    db.add(RegionGrant(region_id=region.id, user_id=viewer.id, role="viewer"))

    managers = PermissionSet(name="Team managers", description="Arrange teams and create new ones.")
    db.add(managers)
    db.flush()
    db.add_all(PermissionSetPermission(set_id=managers.id, permission=p) for p in ("manage_teams", "create_teams"))
    db.add(PermissionSetHolder(set_id=managers.id, user_id=owner.id))

    for kind, summary, details, sender, status, sent in (
        (
            "idea",
            "Show the forecast on the Entries tab",
            "It would help to see the forecast while recording.",
            editor,
            "new",
            datetime(2026, 10, 13, 11, 20, tzinfo=timezone.utc),
        ),
        (
            "problem",
            "The weekly email arrived twice",
            "Two copies came on Friday evening.",
            viewer,
            "under_review",
            datetime(2026, 10, 9, 18, 5, tzinfo=timezone.utc),
        ),
    ):
        request = FeedbackRequest(
            kind=kind,
            summary=summary,
            details=details,
            status=status,
            sender_id=sender.id,
            page_title="Office cabling refresh",
            created_at=sent,
            last_activity_at=sent,
        )
        db.add(request)
        db.flush()
        db.add(
            FeedbackMessage(
                request_id=request.id, author_id=sender.id, role="sender", kind="message", body=details, created_at=sent
            )
        )

    db.add_all(AppSetting(key=key, value=value) for key, value in SMTP_SETTINGS.items())

    # What's new: two notes everyone can read, then two drafts waiting for approval, one of them behind the scenes.
    db.add_all(
        [
            ChangeNote(
                key="2026-10-12-help-with-this-page",
                title="Help with this page",
                body="Every screen now has a Help with this page link at the top, next to your name. It opens the Help "
                "page at the step that explains that screen.",
                area="help",
                audience="everyone",
                help_topic="start",
                suggest="suggested",
                status="published",
                published_at=FROZEN_AT - timedelta(days=2),
                created_at=FROZEN_AT - timedelta(days=3),
            ),
            ChangeNote(
                key="2026-10-05-pictures-in-help",
                title="Pictures in Help open full size",
                body="Click a picture in Help to see it full size, and click again to shrink it.",
                area="help",
                audience="everyone",
                status="published",
                published_at=FROZEN_AT - timedelta(days=9),
                created_at=FROZEN_AT - timedelta(days=10),
            ),
            ChangeNote(
                key="2026-10-13-weekly-update-reminder",
                title="Reminders before the weekly update",
                body="Editors now get a reminder the day before the weekly update is due, if nothing has been entered.",
                area="entries",
                audience="editors",
                help_topic="editor",
                suggest="suggested",
                announce=True,
                created_at=FROZEN_AT - timedelta(days=1),
            ),
            ChangeNote(
                key="2026-10-13-faster-report",
                title="The report opens faster",
                body="The report page now loads its figures in one step.",
                area="reports",
                audience="everyone",
                suggest="internal",
                created_at=FROZEN_AT - timedelta(days=1),
            ),
        ]
    )

    # Activity: sign-ins on working days, the Editor's entries and weekly updates, and the setting up.
    log = [
        (admin, "tracker_created", "tracker", CREATED_AT),
        (owner, "group_created", "group", CREATED_AT + timedelta(hours=1)),
        (owner, "targets_updated", "week", CREATED_AT + timedelta(hours=2)),
        (owner, "role_set", "tracker_role", CREATED_AT + timedelta(hours=3)),
        (editor, "risk_created", "risk", _at(date(2026, 10, 5), 14)),
    ]
    log += [(editor, "entry_created", "completion_entry", _at(day, 10)) for day, _index, _quantity in entries]
    log += [(editor, "inputs_saved", "report_input", _at(ending, 15)) for ending in WEEKLY_COMPLETIONS]
    day = CREATED_AT.date()
    while day < FROZEN_AT.date():
        if day.weekday() < 5:
            log += [(person, "login", "user", _at(day, 8 + n)) for n, person in enumerate((editor, owner, viewer))]
            if day.weekday() == 0:
                log.append((admin, "login", "user", _at(day, 7)))
        day += timedelta(days=1)
    for person, action, entity, at in log:
        db.add(
            AuditLog(
                at=at,
                user_id=person.id,
                tracker_id=None if action == "login" else tracker.id,
                action=action,
                entity=entity,
                entity_id=at.date().isoformat() if action == "inputs_saved" else None,
                target_user_id=person.id if action == "login" else None,
            )
        )
