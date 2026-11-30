"""The Help page: the guide for the reader's role, the parts for their administrator permissions, and what to try
when stuck."""

from __future__ import annotations

from flask import render_template, request

from ..auth import current_user, login_required
from ..auth.permissions import PERMISSIONS, has_permission
from ..auth.roles import ROLE_ORDER, tracker_roles
from ..db import get_session
from ..ids import parse_id
from ..models import Tracker, User
from . import bp
from .content import ADMIN_SECTIONS, ROLE_SECTIONS, STUCK, Section, Step, fill

ROLE_BLURBS = {"owner": "Sets the tracker up", "editor": "Fills it in each week", "viewer": "Reads the report"}


def open_section(roles: dict[int, str], tracker_role: str | None, requested: str | None) -> str:
    """The section to open: the one asked for, else the role on the tracker, else the highest role held (``roles``)."""
    if requested in ROLE_ORDER:
        return requested
    if tracker_role in ROLE_ORDER:
        return tracker_role
    return max(roles.values(), key=ROLE_ORDER.__getitem__, default="viewer")


def visible_admin_sections(user: User) -> list[tuple[Section, list[Step]]]:
    """Each administrator section with the steps this user may do; a section with none is left out."""
    shown = []
    for section in ADMIN_SECTIONS:
        steps = [
            step
            for step in section.steps
            if (
                step.permission
                and has_permission(user, step.permission)
                and (not step.also_needs or has_permission(user, step.also_needs))
            )
            or (step.admin_only and user.is_admin)
        ]
        if steps:
            shown.append((section, steps))
    return shown


@bp.get("/help")
@login_required
def index():
    user = current_user()
    db = get_session()
    tracker = None
    tracker_role = None
    roles = tracker_roles(db, user)
    tracker_id = parse_id(request.args.get("tracker"))
    if tracker_id is not None:
        role = roles.get(tracker_id)
        if role is not None:
            tracker, tracker_role = db.get(Tracker, tracker_id), role
    return render_template(
        "guide/index.html",
        page_title="How to use the tracker",
        current_page="help",
        sections=ROLE_SECTIONS,
        blurbs=ROLE_BLURBS,
        open_key=open_section(roles, tracker_role, request.args.get("section")),
        label=tracker.group_label if tracker else None,
        tracker=tracker,
        admin_sections=visible_admin_sections(user),
        stuck=STUCK,
        permission_names={key: value[0] for key, value in PERMISSIONS.items()},
        guide_fill=fill,
    )
