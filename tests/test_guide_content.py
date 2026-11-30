"""The guide's content: the label words, and that every step matches what its route requires (database-free)."""

from __future__ import annotations

from tracker.auth.permissions import PERMISSIONS
from tracker.auth.roles import ROLE_ORDER
from tracker.guide.content import (
    ADMIN_SECTIONS,
    INNER_PERMISSION_CHECKS,
    ROLE_SECTIONS,
    STUCK,
    fill,
    words,
)


def _steps(sections):
    return [(sec, step) for sec in sections for step in sec.steps]


def test_words_follow_the_trackers_label():
    assert words(None) == {"group": "group", "groups": "groups", "Group": "Group", "Groups": "Groups"}
    assert words("Site") == {"group": "site", "groups": "sites", "Group": "Site", "Groups": "Sites"}
    assert fill("Add the {groups} on the {Groups} tab", "Country") == "Add the countries on the Countries tab"


def test_every_named_route_exists(app):
    for _sec, step in _steps(ROLE_SECTIONS + ADMIN_SECTIONS):
        for endpoint in step.endpoints:
            assert endpoint in app.view_functions, f"{endpoint} is not a route"


def test_role_steps_need_no_more_than_their_section(app):
    for sec, step in _steps(ROLE_SECTIONS):
        if step.permission:
            continue
        for endpoint in step.endpoints:
            role = app.view_functions[endpoint].required_role
            assert ROLE_ORDER[role] <= ROLE_ORDER[sec.role], f"{endpoint} needs {role}, more than {sec.role}"


def test_permission_steps_name_what_the_route_requires(app):
    for _sec, step in _steps(ROLE_SECTIONS + ADMIN_SECTIONS):
        for endpoint in step.endpoints:
            view = app.view_functions[endpoint]
            if step.permission:
                assert (
                    getattr(view, "required_permission", None) == step.permission
                    or INNER_PERMISSION_CHECKS.get(endpoint) == step.permission
                ), f"{endpoint} does not require {step.permission}"
            if step.admin_only:
                assert getattr(view, "admin_only", False) is True, f"{endpoint} is not administrator-only"


def test_every_admin_step_needs_a_permission_or_administrator():
    for _sec, step in _steps(ADMIN_SECTIONS):
        assert step.permission or step.admin_only, step.title


def test_every_permission_is_in_the_guide():
    assert {s.permission for sec in ADMIN_SECTIONS for s in sec.steps} - {None} == set(PERMISSIONS)


def test_section_order_and_keys():
    assert [s.key for s in ROLE_SECTIONS] == ["owner", "editor", "viewer"]
    assert [s.role for s in ROLE_SECTIONS] == ["owner", "editor", "viewer"]
    assert [s.key for s in ADMIN_SECTIONS] == ["people", "lists", "trackers", "application", "admins"]


def test_every_text_fills_without_error():
    texts = []
    for sec in ROLE_SECTIONS + ADMIN_SECTIONS:
        texts += [sec.title, sec.intro]
        for question, answer in sec.reads:
            texts += [question, answer]
        for step in sec.steps:
            texts += [step.title, step.text, step.where]
            if step.must:
                texts.append(step.must)
    for question, answer in STUCK:
        texts += [question, answer]
    for label in (None, "Site"):
        for text in texts:
            assert "{" not in fill(text, label), text
