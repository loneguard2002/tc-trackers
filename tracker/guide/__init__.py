"""The in-app user guide."""

from flask import Blueprint

bp = Blueprint("guide", __name__)

from . import views  # noqa: E402,F401  (registers the routes on ``bp``)
