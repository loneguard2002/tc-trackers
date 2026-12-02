"""What's new pages: Admin › What's new, where holders of Manage what's new approve change notes, and the What's new
page people read (with the banner's close button)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from flask import abort, flash, redirect, render_template, request, url_for
from sqlalchemy import func, select

from ..audit import record
from ..auth import current_user, login_required, permission_required
from ..db import get_session
from ..models import ChangeNote
from . import bp, loader, service
from .notes import AREAS, audience_name, audiences, help_topic_groups, help_topics, problem

ANNOUNCE_DAYS = 14
# Tab key, its label, the status it lists.
TABS = (("drafts", "Drafts", "draft"), ("published", "Published", "published"), ("hidden", "Hidden", "hidden"))
TAB_OF_STATUS = {status: key for key, _, status in TABS}
STATUS_NAMES = {"draft": "Draft", "published": "Published", "hidden": "Hidden"}
EMPTY_TAB = {
    "drafts": "No drafts. New change notes arrive here with each release.",
    "published": "Nothing published yet.",
    "hidden": "Nothing hidden.",
}


@dataclass
class NoteForm:
    """The open card's values: as saved, or as typed when they could not be saved or are being previewed."""

    title: str
    body: str
    area: str
    audience: str
    help_topic: str | None
    announce: bool

    @classmethod
    def of(cls, note: ChangeNote) -> NoteForm:
        return cls(note.title, note.body, note.area, note.audience, note.help_topic, note.announce)

    @classmethod
    def posted(cls) -> NoteForm:
        form = request.form
        return cls(
            title=form.get("title", "").strip(),
            body=form.get("body", "").replace("\r\n", "\n").strip(),
            area=form.get("area", ""),
            audience=form.get("audience", ""),
            help_topic=form.get("help_topic") or None,
            announce=form.get("announce") == "1",
        )

    def problem(self) -> str | None:
        return problem(self.title, self.body, self.area, self.audience, self.help_topic)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _note_or_404(note_id: int) -> ChangeNote:
    note = get_session().get(ChangeNote, note_id)
    if note is None or note.status == "deleted":
        abort(404)
    return note


def _log(note: ChangeNote, action: str, **detail) -> None:
    record(
        get_session(),
        user_id=current_user().id,
        tracker_id=None,
        action=action,
        entity="change_note",
        entity_id=note.id,
        detail={"title": note.title, **detail},
    )


def _back(note: ChangeNote, message: str):
    get_session().commit()
    flash(message, "success")
    return redirect(url_for("whatsnew.admin", tab=TAB_OF_STATUS.get(note.status, "drafts")) + f"#note-{note.id}")


def _apply(note: ChangeNote, form: NoteForm) -> tuple[dict, dict]:
    """Copy the form onto the note; the fields that changed, as (before, after), both empty when nothing did."""
    before: dict = {}
    after: dict = {}
    for name in ("title", "body", "area", "audience", "help_topic", "announce"):
        value = getattr(form, name)
        if getattr(note, name) != value:
            before[name] = getattr(note, name)
            after[name] = value
            setattr(note, name, value)
    if after:
        note.updated_at = _now()
    return before, after


def _render_admin(
    tab: str,
    *,
    failed: list[tuple[str, str]] = (),
    open_id: int | None = None,
    form: NoteForm | None = None,
    error: str | None = None,
    preview: NoteForm | None = None,
    confirm_id: int | None = None,
):
    db = get_session()
    status = dict((key, s) for key, _, s in TABS)[tab]
    order = (
        (ChangeNote.created_at, ChangeNote.id)
        if status == "draft"
        else (ChangeNote.published_at.desc().nulls_last(), ChangeNote.updated_at.desc(), ChangeNote.id.desc())
    )
    notes = db.scalars(select(ChangeNote).where(ChangeNote.status == status).order_by(*order)).all()
    counts = dict(db.execute(select(ChangeNote.status, func.count()).group_by(ChangeNote.status)).all())
    return render_template(
        "whatsnew/admin.html",
        page_title="What's new",
        current_page="whats_new_admin",
        tabs=[(key, label, counts.get(s, 0)) for key, label, s in TABS],
        tab=tab,
        notes=notes,
        empty=EMPTY_TAB[tab],
        failed=list(failed),
        open_id=open_id,
        form=form,
        error=error,
        preview=preview,
        confirm_id=confirm_id,
        now=_now(),
        status_names=STATUS_NAMES,
        areas=AREAS,
        audience_choices=[(a, audience_name(a)) for a in audiences()],
        audience_name=audience_name,
        help_topics=help_topics(),
        help_topic_groups=help_topic_groups(),
        announce_days=ANNOUNCE_DAYS,
    )


def _render_open(note: ChangeNote, form: NoteForm, *, error: str | None = None, preview: NoteForm | None = None):
    tab = TAB_OF_STATUS[note.status]
    return _render_admin(tab, open_id=note.id, form=form, error=error, preview=preview)


@bp.get("/admin/whats-new")
@permission_required("manage_whats_new")
def admin():
    result = loader.load_changes(get_session())
    tab = request.args.get("tab", "drafts")
    if tab not in TAB_OF_STATUS.values():
        tab = "drafts"
    open_id = request.args.get("edit", type=int)
    confirm_id = request.args.get("confirm", type=int)
    form = None
    for wanted in (open_id, confirm_id):
        if wanted is not None:
            note = _note_or_404(wanted)
            tab = TAB_OF_STATUS[note.status]
            if wanted == open_id:
                form = NoteForm.of(note)
    return _render_admin(tab, failed=result.failed, open_id=open_id, form=form, confirm_id=confirm_id)


@bp.post("/admin/whats-new/<int:note_id>/save")
@permission_required("manage_whats_new")
def save(note_id: int):
    note = _note_or_404(note_id)
    form = NoteForm.posted()
    if wrong := form.problem():
        return _render_open(note, form, error=wrong)
    before, after = _apply(note, form)
    if after:
        if note.status == "published":
            if note.announce and (note.announce_until is None or note.announce_until <= _now()):
                note.announce_until = _now() + timedelta(days=ANNOUNCE_DAYS)
            elif not note.announce:
                note.announce_until = None
        _log(note, "whats_new_edited", before=before, after=after)
    return _back(note, "Saved.")


@bp.post("/admin/whats-new/<int:note_id>/preview")
@permission_required("manage_whats_new")
def preview(note_id: int):
    note = _note_or_404(note_id)
    form = NoteForm.posted()
    wrong = form.problem()
    return _render_open(note, form, error=wrong, preview=None if wrong else form)


@bp.post("/admin/whats-new/<int:note_id>/publish")
@permission_required("manage_whats_new")
def publish(note_id: int):
    note = _note_or_404(note_id)
    if note.status != "draft":
        abort(409, description="Only a draft can be published.")
    if "title" in request.form:  # the open card: its fields are saved with the publish
        form = NoteForm.posted()
        if wrong := form.problem():
            return _render_open(note, form, error=wrong)
        _apply(note, form)
    now = _now()
    note.status = "published"
    note.published_at = now
    note.published_by = current_user().id
    note.announce_until = now + timedelta(days=ANNOUNCE_DAYS) if note.announce else None
    _log(note, "whats_new_published", announced=note.announce)
    return _back(note, "Published and announced on Home." if note.announce else "Published.")


def _change_status(note_id: int, allowed: tuple[str, ...], new_status: str, action: str, message: str):
    note = _note_or_404(note_id)
    if note.status not in allowed:
        abort(409, description="This note cannot be changed that way now.")
    note.status = new_status
    note.announce_until = None
    note.updated_at = _now()
    _log(note, action)
    return _back(note, message)


@bp.post("/admin/whats-new/<int:note_id>/unpublish")
@permission_required("manage_whats_new")
def unpublish(note_id: int):
    return _change_status(
        note_id, ("published",), "draft", "whats_new_unpublished", "Unpublished. It is back in Drafts."
    )


@bp.post("/admin/whats-new/<int:note_id>/hide")
@permission_required("manage_whats_new")
def hide(note_id: int):
    return _change_status(note_id, ("draft", "published"), "hidden", "whats_new_hidden", "Hidden.")


@bp.post("/admin/whats-new/<int:note_id>/to-drafts")
@permission_required("manage_whats_new")
def to_drafts(note_id: int):
    return _change_status(note_id, ("hidden",), "draft", "whats_new_unhidden", "Moved to drafts.")


@bp.post("/admin/whats-new/<int:note_id>/delete")
@permission_required("manage_whats_new")
def delete(note_id: int):
    return _change_status(note_id, ("draft", "hidden"), "deleted", "whats_new_deleted", "Deleted.")


@bp.post("/admin/whats-new/<int:note_id>/stop-announcing")
@permission_required("manage_whats_new")
def stop_announcing(note_id: int):
    note = _note_or_404(note_id)
    if note.status != "published":
        abort(409, description="Only a published note is announced.")
    note.announce = False
    note.announce_until = None
    note.updated_at = _now()
    _log(note, "whats_new_announce_stopped")
    return _back(note, "No longer announced on Home.")


RECENT_MONTHS = 20  # the page shows this many months unless asked for everything


def _months_back(now: datetime, months: int) -> datetime:
    """The first moment of the month ``months`` before ``now``'s."""
    index = now.year * 12 + now.month - 1 - months
    return datetime(index // 12, index % 12 + 1, 1, tzinfo=timezone.utc)


def _visit_start(value: str | None, now: datetime) -> datetime | None:
    """The ``since`` the page carried from its first load in this visit (filters and Show older keep the New
    section); ``None`` when missing, garbled or in the future."""
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return None if moment > now else moment


@bp.get("/whats-new")
@login_required
def index():
    db = get_session()
    person = current_user()
    now = _now()
    area = request.args.get("area") or None
    if area not in AREAS:
        area = None
    show_all = request.args.get("all") == "1"
    since = _visit_start(request.args.get("since"), now) or service.seen_since(person)
    notes = service.visible_published(db, person, area=area)
    cutoff = _months_back(now, RECENT_MONTHS)
    older_hidden = not show_all and any(note.published_at < cutoff for note in notes)
    if not show_all:
        notes = [note for note in notes if note.published_at >= cutoff]
    fresh = [note for note in notes if note.published_at > since]
    months: list[tuple[str, list[ChangeNote]]] = []
    for note in notes:
        if note.published_at > since:
            continue
        heading = note.published_at.strftime("%B %Y")
        if not months or months[-1][0] != heading:
            months.append((heading, []))
        months[-1][1].append(note)
    service.mark_seen(db, person, now)
    db.commit()
    return render_template(
        "whatsnew/index.html",
        page_title="What's new",
        current_page="whats_new",
        fresh=fresh,
        months=months,
        older_hidden=older_hidden,
        show_all=show_all,
        area=area,
        areas=AREAS,
        since=since.isoformat(),
    )


@bp.post("/whats-new/banner/close")
@login_required
def close_banner():
    service.close_banner(get_session(), current_user(), _now())
    get_session().commit()
    return redirect(url_for("index"))
