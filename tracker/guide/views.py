"""The Help page: the guide for the reader's role, the parts for their administrator permissions, and what to try
when stuck."""

from __future__ import annotations

import base64
import struct
from functools import cache
from pathlib import Path

from flask import Response, abort, current_app, flash, redirect, render_template, request, url_for

from ..auth import current_user, login_required
from ..auth.permissions import PERMISSIONS, has_permission
from ..auth.roles import ROLE_ORDER, tracker_roles
from ..db import get_session
from ..ids import parse_id
from ..models import Tracker, User
from ..report import limits
from ..report.render import RenderBusy, html_to_pdf
from . import bp
from .content import ADMIN_SECTIONS, STUCK, TAB_BLURBS, TAB_SECTIONS, Section, Step, fill, step_slug

EXPORT_WAIT_SECONDS = 3  # as for the report downloads: a short wait for a conversion slot


def open_section(roles: dict[int, str], tracker_role: str | None, requested: str | None) -> str:
    """The tab to open: the one asked for, else the role on the tracker, else the highest role held (``roles``), else
    Getting started."""
    if requested == "start" or requested in ROLE_ORDER:
        return requested
    if tracker_role in ROLE_ORDER:
        return tracker_role
    return max(roles.values(), key=ROLE_ORDER.__getitem__, default="start")


@cache
def shot_size(name: str) -> tuple[int, int]:
    """Width and height in pixels of a guide picture, read from its PNG header."""
    header = (Path(current_app.static_folder) / "guide" / f"{name}.png").read_bytes()[:24]
    width, height = struct.unpack(">II", header[16:24])
    return width, height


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
        sections=TAB_SECTIONS,
        blurbs=TAB_BLURBS,
        open_key=open_section(roles, tracker_role, request.args.get("section")),
        label=tracker.group_label if tracker else None,
        tracker=tracker,
        admin_sections=visible_admin_sections(user),
        stuck=STUCK,
        permission_names={key: value[0] for key, value in PERMISSIONS.items()},
        guide_fill=fill,
        step_slug=step_slug,
        guide_shot_size=shot_size,
    )


@cache
def _shot_uri(path: str) -> str:
    return "data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode("ascii")


@bp.get("/help/quick-start/<section>.pdf")
@login_required
def quick_start(section: str):
    """The one-page A4 quick start for a role, in the generic words (no tracker is open here)."""
    chosen = next((item for item in TAB_SECTIONS if item.key == section), None)
    if chosen is None:
        abort(404)
    back = redirect(url_for("guide.index", section=section))
    db = get_session()
    per_minute = limits.load_per_minute(db)
    if not limits.allow(db, current_user().id, per_minute):
        flash(limits.limit_message(per_minute, "file"), "warning")
        return back
    folder = Path(current_app.static_folder) / "guide"
    html = render_template(
        "guide/print.html",
        section=chosen,
        css=(Path(current_app.static_folder) / "tracker.css").read_text(encoding="utf-8"),
        shot_uri=lambda name: _shot_uri(str(folder / f"{name}.png")),
        permission_names={key: value[0] for key, value in PERMISSIONS.items()},
        guide_fill=fill,
        step_slug=step_slug,
    )
    try:
        data = html_to_pdf(html, wait=EXPORT_WAIT_SECONDS)
    except RenderBusy as busy:
        flash(str(busy), "warning")
        return back
    response = Response(data, mimetype="application/pdf")
    response.headers["Content-Disposition"] = f'attachment; filename="tracker-quick-start-{section}.pdf"'
    return response
