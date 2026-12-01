"""Loading change note files as drafts. A key already in the table is never touched again, whatever its status, so an
administrator's edits, hides and deletions stick. Runs when Admin › What's new opens, once per scheduler cycle and
through ``flask load-changes``."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models import ChangeNote
from .notes import CHANGES_DIR, NoteError, note_paths, parse_note

logger = logging.getLogger(__name__)


@dataclass
class LoadResult:
    added: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)  # (file name, the problem)


def load_changes(session: Session, folder: Path | None = None) -> LoadResult:
    """Insert a draft for every change note file whose key is not in the table yet, and commit."""
    result = LoadResult()
    for path in note_paths(CHANGES_DIR if folder is None else folder):
        try:
            note = parse_note(path)
        except (NoteError, OSError, UnicodeDecodeError) as error:
            logger.warning("Change note %s could not be read: %s", path.name, error)
            result.failed.append((path.name, str(error)))
            continue
        statement = (
            insert(ChangeNote)
            .values(
                key=note.key,
                title=note.title,
                body=note.body,
                area=note.area,
                audience=note.audience,
                help_topic=note.help_topic,
                pr=note.pr,
                suggest=note.suggest,
                announce=note.suggest == "suggested",
            )
            .on_conflict_do_nothing(index_elements=["key"])
            .returning(ChangeNote.key)
        )
        if session.execute(statement).scalar() is not None:
            result.added.append(note.key)
    session.commit()
    return result
