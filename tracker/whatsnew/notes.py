"""Change note files: ``changes/YYYY-MM-DD-<slug>.md``, one per change people will notice (docs/change-notes.md).

A file is a front matter block between two ``---`` lines (``name: value`` per line) followed by plain text. The text
is shown exactly as written: no Markdown, no HTML; a blank line starts a new paragraph.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..auth.permissions import PERMISSIONS
from ..guide.content import ADMIN_SECTIONS, TAB_SECTIONS, fill, step_slug

CHANGES_DIR = Path(__file__).resolve().parents[2] / "changes"

MAX_TITLE = 80
MAX_BODY = 1000

# Area key to its name, in the order the pickers list them.
AREAS: dict[str, str] = {
    "trackers": "Trackers",
    "entries": "Entries",
    "reports": "Reports",
    "teams": "Teams",
    "access": "Access",
    "lists": "Regions and lists",
    "feedback": "Feedback",
    "help": "Help",
    "email": "Email",
    "admin": "Administration",
    "general": "General",
}

AUDIENCE_NAMES: dict[str, str] = {
    "everyone": "Everyone",
    "admin": "Administrators",
    "owners": "Tracker owners",
    "editors": "Tracker editors and owners",
}

SUGGESTIONS = ("suggested", "no", "internal")
FIELDS = {"title", "area", "audience", "help", "announce", "pr"}
REQUIRED = ("title", "area", "audience")
NAME_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}-[a-z0-9]+(?:-[a-z0-9]+)*")


WHOLE_SECTION = "Whole section"  # the picker's choice for a section rather than one of its steps


def help_topic_groups() -> list[tuple[str, list[tuple[str, str]]]]:
    """Each Help section's title with its choices for the picker: the whole section, then each step by its bookmark.
    Each choice names its section ("Getting started › Send feedback"), so the closed picker still says where it is."""
    return [
        (
            section.title,
            [
                (section.key, f"{section.title} › {WHOLE_SECTION}"),
                *((step_slug(step), f"{section.title} › {fill(step.title, None)}") for step in section.steps),
            ],
        )
        for section in (*TAB_SECTIONS, *ADMIN_SECTIONS)
    ]


def help_topics() -> dict[str, str]:
    """Help topic to its label, for the check and the closed card: a section by its key (its title), a step by its
    bookmark ("Section › Step")."""
    topics: dict[str, str] = {}
    for section in (*TAB_SECTIONS, *ADMIN_SECTIONS):
        topics[section.key] = section.title
        for step in section.steps:
            topics[step_slug(step)] = f"{section.title} › {fill(step.title, None)}"
    return topics


def audiences() -> list[str]:
    """Every audience a note may name: the fixed ones, then each permission."""
    return [*AUDIENCE_NAMES, *PERMISSIONS]


def audience_name(audience: str) -> str:
    """``Everyone``, ``Tracker owners`` or, for a permission, ``People who can manage teams``."""
    if audience in AUDIENCE_NAMES:
        return AUDIENCE_NAMES[audience]
    label = PERMISSIONS.get(audience, (audience.replace("_", " "), ""))[0]
    return "People who can " + label[:1].lower() + label[1:]


class NoteError(ValueError):
    """A change note file that cannot be used; the message names the problem."""


@dataclass(frozen=True)
class NoteFile:
    key: str
    title: str
    body: str
    area: str
    audience: str
    help_topic: str | None
    pr: int | None
    suggest: str


def problem(title: str, body: str, area: str, audience: str, help_topic: str | None) -> str | None:
    """What is wrong with these values, in a sentence; ``None`` when they are fine. Shared with the admin page."""
    if not title:
        return "Give it a title."
    if len(title) > MAX_TITLE:
        return f"Keep the title to {MAX_TITLE} characters at most."
    if not body:
        return "Say what changed."
    if len(body) > MAX_BODY:
        return f"Keep the text to {MAX_BODY:,} characters at most."
    if area not in AREAS:
        return f"Unknown area: {area}."
    if audience not in audiences():
        return f"Unknown audience: {audience}."
    if help_topic is not None and help_topic not in help_topics():
        return f"Unknown Help topic: {help_topic}."
    return None


def parse_note(path: Path) -> NoteFile:
    """Read one change note file; ``NoteError`` names what is wrong with it."""
    if not NAME_PATTERN.fullmatch(path.stem) or path.suffix != ".md":
        raise NoteError("The file name must look like 2026-12-01-what-changed.md.")
    text = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise NoteError("The file must start with a --- line.")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise NoteError("The front matter needs a closing --- line.") from None
    fields: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        name, sep, value = line.partition(":")
        name = name.strip()
        if not sep or name not in FIELDS:
            raise NoteError(f"Unknown field: {name or line.strip()}.")
        fields[name] = value.strip()
    for name in REQUIRED:
        if not fields.get(name):
            raise NoteError(f"The {name} field is missing.")
    suggest = fields.get("announce") or "no"
    if suggest not in SUGGESTIONS:
        raise NoteError("announce must be suggested, no or internal.")
    pr_text = fields.get("pr") or ""
    if pr_text and not pr_text.isdigit():
        raise NoteError("pr must be a number.")
    body = "\n".join(lines[end + 1 :]).strip()
    help_topic = fields.get("help") or None
    wrong = problem(fields["title"], body, fields["area"], fields["audience"], help_topic)
    if wrong:
        raise NoteError(wrong)
    return NoteFile(
        key=path.stem,
        title=fields["title"],
        body=body,
        area=fields["area"],
        audience=fields["audience"],
        help_topic=help_topic,
        pr=int(pr_text) if pr_text else None,
        suggest=suggest,
    )


def note_paths(folder: Path = CHANGES_DIR) -> list[Path]:
    """Every ``.md`` file in the changes folder, by name (so by date)."""
    if not folder.is_dir():
        return []
    return sorted(folder.glob("*.md"))
