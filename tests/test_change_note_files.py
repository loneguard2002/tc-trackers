"""Change note files in changes/: their format, and that every file in the repository is valid (no database)."""

from __future__ import annotations

import pytest

from tracker.whatsnew.notes import NoteError, NoteFile, audience_name, note_paths, parse_note

EXAMPLE = """---
title: Teams: the Org chart
area: teams
audience: manage_teams
help: people
announce: suggested
pr: 147
---
"Whole structure" is now called Org chart.

You can fold any branch.
"""


def _write(tmp_path, text: str, name: str = "2026-11-28-teams-org-chart.md", encoding: str = "utf-8"):
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return path


def test_parse_reads_every_field(tmp_path):
    note = parse_note(_write(tmp_path, EXAMPLE))
    assert note == NoteFile(
        key="2026-11-28-teams-org-chart",
        title="Teams: the Org chart",
        body='"Whole structure" is now called Org chart.\n\nYou can fold any branch.',
        area="teams",
        audience="manage_teams",
        help_topic="people",
        pr=147,
        suggest="suggested",
    )


def test_optional_fields_default(tmp_path):
    text = "---\ntitle: A title\narea: general\naudience: everyone\n---\nWords.\n"
    note = parse_note(_write(tmp_path, text))
    assert (note.help_topic, note.pr, note.suggest) == (None, None, "no")


def test_parse_accepts_crlf_and_bom(tmp_path):
    plain = parse_note(_write(tmp_path, EXAMPLE))
    folder = tmp_path / "windows"
    folder.mkdir()
    windows = parse_note(_write(folder, "﻿" + EXAMPLE.replace("\n", "\r\n")))
    assert windows == plain


def _without(field: str) -> str:
    return "\n".join(line for line in EXAMPLE.splitlines() if not line.startswith(field + ":")) + "\n"


@pytest.mark.parametrize(
    ("text", "name"),
    [
        (_without("title"), None),
        (EXAMPLE.replace("Teams: the Org chart", "x" * 81), None),
        (EXAMPLE.split("---\n", 2)[0] + "---\n" + EXAMPLE.split("---\n", 2)[1] + "---\n" + "y" * 1001, None),
        (EXAMPLE.split("---\n", 2)[0] + "---\n" + EXAMPLE.split("---\n", 2)[1] + "---\n\n", None),
        (EXAMPLE.replace("area: teams", "area: weather"), None),
        (EXAMPLE.replace("audience: manage_teams", "audience: manage_weather"), None),
        (EXAMPLE.replace("announce: suggested", "announce: maybe"), None),
        (EXAMPLE.replace("help: people", "help: nowhere"), None),
        (EXAMPLE.replace("pr: 147", "pr: one"), None),
        (EXAMPLE.replace("pr: 147", "colour: red"), None),
        ("No front matter at all.\n", None),
        (EXAMPLE, "notes.md"),
        (EXAMPLE, "2026-11-28-Teams_Chart.md"),
    ],
    ids=[
        "no-title",
        "long-title",
        "long-body",
        "empty-body",
        "unknown-area",
        "unknown-audience",
        "unknown-announce",
        "unknown-help",
        "pr-not-a-number",
        "unknown-field",
        "no-front-matter",
        "no-date",
        "bad-slug",
    ],
)
def test_parse_rejects(tmp_path, text, name):
    path = _write(tmp_path, text, name) if name else _write(tmp_path, text)
    with pytest.raises(NoteError):
        parse_note(path)


def test_audience_names():
    assert audience_name("everyone") == "Everyone"
    assert audience_name("owners") == "Tracker owners"
    assert audience_name("manage_teams") == "People who can manage teams"
    assert audience_name("manage_whats_new") == "People who can manage what's new"


def test_every_change_note_in_the_repository_is_valid():
    paths = note_paths()
    assert paths, "the changes/ folder holds at least the What's new note"
    keys = [parse_note(path).key for path in paths]
    assert len(keys) == len(set(keys))
