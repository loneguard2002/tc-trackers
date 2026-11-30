"""The in-app user guide."""

from flask import Blueprint

bp = Blueprint("guide", __name__)


@bp.app_context_processor
def hint_context():
    """The hint texts and their filler, for the notes shown on the Entries, Report and Targets pages."""
    from . import hints

    return {"hints": hints}


from . import views  # noqa: E402,F401  (registers the routes on ``bp``)
