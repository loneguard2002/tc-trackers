"""What's new: change notes from changes/*.md, approved in Admin › What's new and shown to the people they concern."""

from __future__ import annotations

import re

from flask import Blueprint

bp = Blueprint("whatsnew", __name__)

from . import views  # noqa: E402,F401  (registers the routes on ``bp``)

__all__ = ["bp"]


@bp.app_template_filter("paragraphs")
def paragraphs(text: str) -> list[str]:
    """A note's plain text as paragraphs: split on blank lines (spaces or tabs on them too); the template escapes each
    one."""
    return [part.strip() for part in re.split(r"\n[ \t]*\n", text.replace("\r\n", "\n")) if part.strip()]
