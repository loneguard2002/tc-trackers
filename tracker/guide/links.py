"""The "Help with this page" link in the top bar: the Help page step that explains the current screen."""

from __future__ import annotations

from flask import url_for

from ..auth.roles import ROLE_ORDER, tracker_roles
from ..db import get_session
from ..models import Tracker, User
from .content import ROLE_SECTIONS, START_SECTION, step_slug
from .views import open_section, visible_admin_sections


def help_link(endpoint: str | None, user: User | None, tracker: Tracker | None, role: str | None) -> str | None:
    """The URL of the Help page step for this screen, or None where no link belongs.

    The step is chosen in order: one in the section for the person's role on this tracker; a Getting started step;
    the first role section that names the screen; the first administrator step the person can see.
    """
    if user is None or endpoint is None or endpoint == "guide.index":
        return None
    extra = {"tracker": tracker.id} if tracker is not None else {}

    def link(section: str, step) -> str:
        return url_for("guide.index", section=section, _anchor=step_slug(step), **extra)

    if tracker is not None and role in ROLE_ORDER:
        own = next(item for item in ROLE_SECTIONS if item.key == role)
        for step in own.steps:
            if endpoint in step.endpoints:
                return link(own.key, step)
    for section in (START_SECTION, *ROLE_SECTIONS):
        for step in section.steps:
            if endpoint in step.endpoints:
                return link(section.key, step)
    for _section, steps in visible_admin_sections(user):
        for step in steps:
            if endpoint in step.endpoints:
                tab = open_section(tracker_roles(get_session(), user), role if tracker is not None else None, None)
                return link(tab, step)
    # No step names the screen: the top of the Help page, on the tab it would open anyway.
    tab = open_section(tracker_roles(get_session(), user), role if tracker is not None else None, None)
    return url_for("guide.index", section=tab, **extra)
