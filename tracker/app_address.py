"""The app's address, which every link in an email starts with.

An administrator sets it on Admin › Email settings (``KEY`` in ``app_settings``). Until then, or when it is cleared,
the server's ``APP_URL`` setting is used. Signing in with Microsoft always uses ``APP_URL``: its return address must
match the one registered with Microsoft, so changing it here could lock everyone out. Links are never built from the
request's own address, which a caller can choose.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from flask import current_app
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import AppSetting

KEY = "app_url"
MAX_LENGTH = 200
LOCAL_HOSTS = frozenset(("localhost", "127.0.0.1", "::1", "0.0.0.0"))
ERROR = (
    "Enter the full address people open the app at, starting with https://, for example https://trackers.example.com."
)


def server_url() -> str:
    """The server's ``APP_URL`` setting, without a closing slash."""
    return current_app.config["APP_URL"].rstrip("/")


def saved_url(session: Session) -> str:
    """The address saved on Admin › Email settings, or ``""``."""
    return session.scalar(select(AppSetting.value).where(AppSetting.key == KEY)) or ""


def app_url(session: Session | None = None) -> str:
    """The address links in emails start with: the saved one, or else the server's."""
    if session is None:
        from .db import get_session

        session = get_session()
    return saved_url(session) or server_url()


def parse(raw: str | None) -> tuple[str | None, str | None]:
    """``(address, error)`` for the text of the box; an empty box gives ``""`` (use the server's setting)."""
    text = (raw or "").strip()
    if not text:
        return "", None
    if len(text) > MAX_LENGTH or not text.isascii() or any(c.isspace() for c in text):
        return None, ERROR
    parts = urlsplit(text)
    try:
        parts.port  # noqa: B018 - raises on a port that is not a number or out of range
    except ValueError:
        return None, ERROR
    if (
        parts.scheme not in ("https", "http")
        or not parts.hostname
        or "@" in parts.netloc
        or parts.query
        or parts.fragment
    ):
        return None, ERROR
    if text.endswith("?") or text.endswith("#"):
        return None, ERROR
    return text.rstrip("/"), None


def is_local(url: str) -> bool:
    """Whether ``url`` points at the computer it is opened on, so a link in an email would not work for anyone."""
    host = (urlsplit(url).hostname or "").lower()
    return host in LOCAL_HOSTS or host.endswith(".localhost")
