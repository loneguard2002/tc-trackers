"""The guide's words: what each role and each administrator permission does, step by step.

Each step names the routes it describes, and ``tests/test_guide_content.py`` checks that every one of them requires
what the step says, so the guide cannot drift from what the app enforces.
"""

from __future__ import annotations

from dataclasses import dataclass

from tracker.formatting import fmt_plural

# A route whose decorator names one permission but which checks another inside.
INNER_PERMISSION_CHECKS: dict[str, str] = {"teams.create": "create_teams"}


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    where: str
    endpoints: tuple[str, ...]
    permission: str | None = None
    also_needs: str | None = None  # a second permission the step needs
    admin_only: bool = False
    owner_only: bool = False  # the route also needs the Owner role on the tracker
    must: str | None = None  # a warning shown beside the step
    shot: str | None = None  # the screenshot name, if any


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    intro: str
    steps: tuple[Step, ...]
    role: str | None = None
    reads: tuple[tuple[str, str], ...] = ()  # (what the report shows, what it tells you)


def words(label: str | None) -> dict[str, str]:
    """The tracker's own name for its groups, in the four forms the texts use."""
    if not label:
        return {"group": "group", "groups": "groups", "Group": "Group", "Groups": "Groups"}
    plural = fmt_plural(label)
    return {"group": label.lower(), "groups": plural.lower(), "Group": label, "Groups": plural}


def fill(text: str, label: str | None) -> str:
    return text.format(**words(label))


ROLE_SECTIONS: tuple[Section, Section, Section] = (
    Section(
        key="owner",
        role="owner",
        title="Owner: setting up a tracker",
        intro=(
            "You set the tracker up once, then keep it in order. Do the steps in this order: "
            "people cannot record anything until step 2 is done."
        ),
        steps=(
            Step(
                title="Create the tracker",
                where="Home › New tracker",
                endpoints=("trackers.new",),
                permission="create_trackers",
                text=(
                    "Five short steps: Details (its name and what it counts), Who sees it (the regions decide who "
                    "can see it), Weeks (the weeks it covers), Forecast (optional), then Review. Nothing is saved "
                    "until you press Create tracker. If you do not see New tracker, ask an administrator."
                ),
                shot="owner-new-tracker",
            ),
            Step(
                title="Add the {groups}",
                where="{Groups} tab",
                endpoints=("trackers.new_group",),
                text="Add each {group} the work is counted by, with its baseline and starting figure.",
                must="Add at least one {group}. Until you do, nobody can record entries.",
                shot="owner-groups",
            ),
            Step(
                title="Set the weekly targets",
                where="Targets tab",
                endpoints=("entries.targets",),
                text=(
                    "How many you plan to complete each week. The report compares what was completed with these "
                    "targets."
                ),
                shot="owner-targets",
            ),
            Step(
                title="Give people a role",
                where="Access tab",
                endpoints=("trackers.roles",),
                permission="manage_teams",
                text=(
                    "Editors fill the tracker in; Viewers read the report. If you do not see the Access tab, ask "
                    "whoever manages teams."
                ),
                shot="owner-access",
            ),
            Step(
                title="Set up the report email",
                where="Email tab",
                endpoints=("mail.settings",),
                text="Choose who receives the weekly report, preview it and send a test.",
                shot="owner-email",
            ),
        ),
    ),
    Section(
        key="editor",
        role="editor",
        title="Editor: the weekly routine",
        intro=(
            "Each week, record what was completed and say how it is going. The report is built from what you "
            "enter here."
        ),
        steps=(
            Step(
                title="Record what was completed",
                where="Entries tab",
                endpoints=("entries.new_entry",),
                text=(
                    "Choose the {group}, the date and the quantity, then record it. The {group} and date stay "
                    "filled in, so the next entry is quick. The note is optional and does not appear on the report."
                ),
                must="No form on the Entries tab? The tracker has no {groups} yet. Ask the tracker Owner to add them.",
                shot="editor-entry",
            ),
            Step(
                title="Update each {group}",
                where="{Groups} tab",
                endpoints=("trackers.edit_group", "trackers.set_group_status"),
                text=(
                    "Set each {group}'s status, planned date, ready figure and comment. "
                    "You can also do this from the {groups} list on the report."
                ),
                shot="editor-group-status",
            ),
            Step(
                title="Write the weekly update",
                where="Weekly update tab",
                endpoints=("entries.inputs",),
                text="A short commentary for the report. You can set a calendar reminder here so you do not forget.",
                shot="editor-update",
            ),
            Step(
                title="Keep the risks current",
                where="Risks tab",
                endpoints=("entries.risks",),
                text="Add anything that could stop the work finishing on time. Closed risks drop off the report.",
                shot="editor-risks",
            ),
        ),
    ),
    Section(
        key="viewer",
        role="viewer",
        title="Viewer: reading the report",
        intro="Open a tracker and you land on its Report, showing the latest week. Here is what each part tells you.",
        reads=(
            ("Needed from you", "Anything waiting on the person reading the report."),
            (
                "Completed, This week, Rate, Forecast",
                (
                    "The total so far, this week's figure, the recent weekly rate, and when the work is forecast "
                    "to finish."
                ),
            ),
            ("Remaining", "What is left, against the plan."),
            ("Status, last 12 weeks", "Whether each week was on track."),
            ("Top risks", "What could cause a delay."),
            ("{Groups}, furthest behind first", "Which {groups} need attention."),
        ),
        steps=(
            Step(
                title="Switch the view if you prefer",
                where="Report › New or Classic",
                endpoints=("report.view",),
                text="New is the Status at a glance layout; Classic is the original report.",
                shot="viewer-glance",
            ),
            Step(
                title="Download or receive the report",
                where="Report › PDF or PNG",
                endpoints=("report.export_pdf", "report.export_png"),
                text="Download the report to share it, or wait for the weekly email if the Owner has added you.",
                shot="viewer-downloads",
            ),
        ),
    ),
)

ADMIN_SECTIONS: tuple[Section, ...] = (
    Section(
        key="people",
        title="People and teams",
        intro="",
        steps=(
            Step(
                title="Approve and manage people",
                where="Administration › Users",
                endpoints=("admin.users",),
                permission="manage_users",
                text="Approve people who asked for access, add accounts, reset passwords and switch accounts off.",
                shot="admin-users",
            ),
            Step(
                title="Arrange teams",
                where="Administration › Teams",
                endpoints=("teams.index",),
                permission="manage_teams",
                text=(
                    "Put people in teams and choose where each team sits. A team's trackers and roles decide what "
                    "its members can open."
                ),
                shot="admin-teams",
            ),
            Step(
                title="Create teams",
                where="Administration › Teams",
                endpoints=("teams.create",),
                permission="create_teams",
                also_needs="manage_teams",
                text=(
                    "Add a new team. Creating teams is a separate permission, and opening the Teams pages needs "
                    "Manage teams as well."
                ),
                shot="admin-new-team",
            ),
            Step(
                title="Unblock sign-ins",
                where="Administration › Sign-in protection",
                endpoints=("admin.sign_in_protection",),
                permission="manage_sign_in_protection",
                text="See accounts and addresses blocked after repeated failed sign-ins, and unblock them.",
                shot="admin-sign-in",
            ),
        ),
    ),
    Section(
        key="lists",
        title="Lists",
        intro="",
        steps=(
            Step(
                title="Keep the lists current",
                where="Administration › Regions & business lines",
                endpoints=("lists.regions",),
                permission="manage_lists",
                text=("Keep the regions, locations and business lines that trackers are labelled with up to date."),
                shot="admin-lists",
            ),
        ),
    ),
    Section(
        key="trackers",
        title="Trackers",
        intro="",
        steps=(
            Step(
                title="Create trackers",
                where="Home › New tracker",
                endpoints=("trackers.new",),
                permission="create_trackers",
                text="Start a tracker in any team or in none. The Owner section above takes you through it.",
                shot="owner-new-tracker",
            ),
            Step(
                title="Import a workbook",
                where="Import workbook",
                endpoints=("importer.upload",),
                permission="import_workbooks",
                text=(
                    "Create a tracker from the Excel workbook. A reconciliation check shows whether the figures match."
                ),
                shot="admin-import",
            ),
            Step(
                title="Archive a tracker",
                where="Settings tab",
                endpoints=("trackers.archive",),
                permission="archive_trackers",
                owner_only=True,
                text=(
                    "Archive a finished tracker you are Owner of, from its Settings tab. "
                    "Nobody can change it afterwards."
                ),
                shot="admin-archive",
            ),
            Step(
                title="See every tracker",
                where="Home",
                endpoints=(),
                permission="view_all_trackers",
                text="You are a Viewer on every tracker, so all of them appear on Home.",
                shot="admin-all-trackers",
            ),
        ),
    ),
    Section(
        key="application",
        title="Application",
        intro="",
        steps=(
            Step(
                title="Email settings",
                where="Administration › Email settings",
                endpoints=("admin.smtp",),
                permission="manage_email_settings",
                text="The server the app sends email through. Send a test after any change.",
                shot="admin-smtp",
            ),
            Step(
                title="Activity",
                where="Administration › Activity",
                endpoints=("activity.overview", "activity.index"),
                permission="view_activity",
                text="Who did what, and when: an overview by day, and the full log.",
                shot="admin-activity",
            ),
            Step(
                title="Feedback",
                where="Administration › Feedback",
                endpoints=("feedback.admin_index",),
                permission="manage_feedback",
                text="Read what people send through Feedback on this page, set its status and reply.",
                shot="admin-feedback",
            ),
            Step(
                title="What's new",
                where="Administration › What's new",
                endpoints=("whatsnew.admin",),
                permission="manage_whats_new",
                text=(
                    "Change notes from each release arrive here as drafts. Edit each one, then publish it, hide it or "
                    "delete it. Tick Announce it on Home for big changes."
                ),
                shot="admin-whats-new",
            ),
        ),
    ),
    Section(
        key="admins",
        title="Administrators only",
        intro="",
        steps=(
            Step(
                title="Permission sets",
                where="Administration › Permission sets",
                endpoints=("permsets.index",),
                admin_only=True,
                text="Group permissions into sets and give them to people or teams.",
                shot="admin-permsets",
            ),
            Step(
                title="Region access",
                where="Regions & business lines › a region's Access",
                endpoints=("lists.region_access",),
                admin_only=True,
                text="Give people access to every tracker in a region.",
                shot="admin-region-access",
            ),
            Step(
                title="Make someone an administrator",
                where="Administration › Users",
                endpoints=("admin.set_admin",),
                admin_only=True,
                text="Administrators can do everything, so give this sparingly.",
                shot="admin-make-admin",
            ),
        ),
    ),
)

STUCK: tuple[tuple[str, str], ...] = (
    (
        "I cannot see the Entries tab.",
        "You are a Viewer on this tracker. Ask the tracker Owner or whoever manages teams for the Editor role.",
    ),
    ("The Entries tab has no form.", "The tracker has no {groups} yet. The Owner adds them on the {Groups} tab."),
    (
        "A tracker is missing from Home.",
        (
            "You do not have access to it yet. Access comes from a region, a team or a direct role; "
            "ask the tracker Owner or an administrator."
        ),
    ),
    ("I do not know what my role allows.", "Click the ⓘ next to Your role at the top of the tracker."),
    (
        "Something in the app looks different.",
        "Open What's new in the menu: it lists the changes that affect you, newest first.",
    ),
)
