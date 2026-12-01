"""What's new: change notes from changes/*.md, approved in Admin › What's new and shown to the people they concern."""

from __future__ import annotations

from flask import Blueprint

bp = Blueprint("whatsnew", __name__)

from . import views  # noqa: E402,F401  (registers the routes on ``bp``)

__all__ = ["bp"]
