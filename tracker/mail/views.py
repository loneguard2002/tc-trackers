"""Owner routes for the recipient list, the email template, the preview, the test send and the manual send."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from types import SimpleNamespace

from flask import flash, g, redirect, render_template, request, url_for
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from ..app_address import app_url
from ..audit import record
from ..auth import current_user, require_tracker_role
from ..auth.roles import lead_in_charge
from ..db import get_session
from ..engine.weeks import week_endings
from ..ids import parse_id
from ..models import EmailTemplate, Recipient, ReportSend, User
from ..report import views as report_views
from ..report.build import build_report, default_report_week
from ..report.render import RenderBusy
from ..trackers.views import _refuse_if_archived
from . import bp, domains, sending, smtp
from .compose import (
    BLOCK_PLACEHOLDERS,
    DEFAULT_BODY,
    DEFAULT_SUBJECT,
    PLACEHOLDERS,
    attachment_name,
    clean_body,
    normalise_recipient,
    placeholder_context,
    preview_chart_src,
    removed_parts,
    render_email_html,
    report_subject,
    unknown_placeholders,
)
from .compose import report_link as make_link

MAX_BODY = 50_000
EMPTY_AFTER_CLEANING = "Nothing would be left of the body once it is made safe to email. Write the message as text."
REMOVED_NOTE = "Removed because an email cannot carry them safely:"


def _week(tracker):
    return report_views._requested_week(tracker) or default_report_week(tracker, report_views.today())


def _audit(tracker, action: str, entity_id, detail: dict) -> None:
    record(
        get_session(), user_id=current_user().id, tracker_id=tracker.id, action=action, entity="email_settings",
        entity_id=entity_id, detail=detail,
    )  # fmt: skip


# Stands in for the message body in the preview shell, which the page fills as the template is edited.
BODY_MARK = "<!--tracker-email-body-->"
_STYLE_ATTR = re.compile(r"""\sstyle=("[^"]*"|'[^']*')""")


def _for_preview(page: str) -> str:
    """The email as the preview frame shows it: the frame follows the page's Content Security Policy, which blocks
    inline styles, so they are dropped and the same rules come from a stylesheet instead."""
    sheet = f'<link rel="stylesheet" href="{url_for("static", filename="email-preview.css")}">'
    return _STYLE_ATTR.sub("", page).replace('<html lang="en-GB">', '<html lang="en-GB">' + sheet, 1)


def _preview(tracker, week, values: dict) -> dict:
    """The preview for ``week`` with the template as shown on the page, plus what the page needs to redraw it as the
    template changes: the placeholder values and the email around the body."""
    db = get_session()
    report = build_report(db, tracker, week, report_views.today(), with_charts=False)  # the email has its own chart
    link = make_link(app_url(db), tracker.id, week)
    chart = preview_chart_src(report)
    shown = SimpleNamespace(subject=values["subject"], body_html=values["body_html"])
    subject, page = render_email_html(report, shown, link, chart)
    # The frame around the body: the marker is this module's own, so it is not cleaned away (compose.clean_body).
    _, shell = render_email_html(report, SimpleNamespace(subject="", body_html=BODY_MARK), link, chart, clean=False)
    return {
        "subject": subject,
        "html": _for_preview(page),
        "shell": _for_preview(shell),
        "mark": BODY_MARK,
        "context": placeholder_context(report, link),
        "attachment": attachment_name(report),
    }


def _recent_sends(db, tracker) -> list[SimpleNamespace]:
    """Every send of the tracker, newest first, with who it went to: a person's name where the address is a user's
    (matched without regard to case), else the address. The stored PDFs are not loaded."""
    sends = db.scalars(
        select(ReportSend)
        .options(defer(ReportSend.pdf))
        .where(ReportSend.tracker_id == tracker.id)
        .order_by(ReportSend.id.desc())
    ).all()
    addresses = {address.lower() for send in sends for address in send.recipients}
    names = (
        {
            email.lower(): name
            for email, name in db.execute(
                select(User.email, User.full_name).where(func.lower(User.email).in_(addresses))
            )
        }
        if addresses
        else {}
    )
    rows = []
    for send in sends:
        people = [SimpleNamespace(email=a, name=names.get(a.lower(), a)) for a in send.recipients]
        search = " ".join(
            [send.week_ending.isoformat(), send.trigger, send.status, send.error or ""]
            + [f"{p.name} {p.email}" for p in people]
        )
        rows.append(SimpleNamespace(send=send, people=people, search=search.lower()))
    return rows


def _page(tracker, week, form=None, status: int = 200):
    from ..sched.runner import next_send

    db = get_session()
    template = db.get(EmailTemplate, tracker.id)
    values = {  # the subject is the tool's, set by an administrator; only the body is the tracker's own
        "subject": report_subject(db),
        "body_html": form["body_html"] if form else template.body_html if template else DEFAULT_BODY,
    }
    recent = _recent_sends(db, tracker)
    allowed = domains.allowed_domains(db)
    recipients = db.scalars(select(Recipient).where(Recipient.tracker_id == tracker.id).order_by(Recipient.id)).all()
    return (
        render_template(
            "mail/settings.html",
            tracker=tracker,
            recipients=recipients,
            blocked={r.id for r in recipients if not domains.is_allowed(r.email, allowed)},
            allowed_domains=domains.listed(allowed),
            values=values,
            placeholders=PLACEHOLDERS,
            blocks=BLOCK_PLACEHOLDERS,
            lead_missing=lead_in_charge(db, tracker) is None,
            unknown=unknown_placeholders(values["subject"], values["body_html"]),
            custom=template is not None,
            weeks=week_endings(tracker.first_week_ending, tracker.last_week_ending),
            week=week,
            preview=_preview(tracker, week, values),
            recent=recent,
            next_send=next_send(tracker, datetime.now(timezone.utc)) if tracker.schedule_enabled else None,
            page_title=f"{tracker.name} email",
            current_page="trackers",
        ),
        status,
    )


@bp.route("/trackers/<int:tracker_id>/mail", methods=["GET", "POST"])
@require_tracker_role("owner")
def settings(tracker_id: int):
    tracker, db = g.tracker, get_session()
    if request.method == "GET":
        return _page(tracker, _week(tracker))
    refused = _refuse_if_archived(tracker, "mail.settings")
    if refused:
        return refused
    action = request.form.get("action", "")
    back = redirect(url_for("mail.settings", tracker_id=tracker.id))
    if action == "add_recipient":
        email, error = normalise_recipient(request.form.get("email", ""))
        allowed = domains.allowed_domains(db)
        if not error and not domains.is_allowed(email, allowed):
            error = domains.not_allowed_message(email, allowed)
        if error:
            flash(error, "danger")
            return back
        if db.scalar(select(Recipient.id).where(Recipient.tracker_id == tracker.id, Recipient.email == email)):
            flash(f"{email} is already a recipient.", "danger")
            return back
        db.add(Recipient(tracker_id=tracker.id, email=email, name=request.form.get("name", "").strip()[:200]))
        _audit(tracker, "recipient_added", email, {"email": email})
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            flash(f"{email} is already a recipient.", "danger")
            return back
        flash(f"Added {email}.", "success")
    elif action == "remove_recipient":
        recipient = db.get(Recipient, parse_id(request.form.get("recipient_id")) or 0)
        if recipient is None or recipient.tracker_id != tracker.id:
            flash("That recipient was not found.", "danger")
            return back
        db.delete(recipient)
        _audit(tracker, "recipient_removed", recipient.email, {"email": recipient.email})
        db.commit()
        flash(f"Removed {recipient.email}.", "success")
    elif action == "reset_template":
        db.execute(delete(EmailTemplate).where(EmailTemplate.tracker_id == tracker.id))
        _audit(tracker, "email_template_reset", tracker.id, {})
        db.commit()
        flash("The email template has been reset to the default.", "success")
    elif action == "save_template":
        posted = request.form.get("body_html", "").strip()
        if not posted or len(posted) > MAX_BODY:
            flash(f"The body is required and must be at most {MAX_BODY} characters.", "danger")
            return _page(tracker, _week(tracker), form={"body_html": posted}, status=400)
        # Saved cleaned (compose.clean_body): only formatting, lists, tables and https or mailto links are kept.
        removed, body = removed_parts(posted), clean_body(posted).strip()
        if not body:
            flash(EMPTY_AFTER_CLEANING, "danger")
            return _page(tracker, _week(tracker), form={"body_html": posted}, status=400)
        template = db.get(EmailTemplate, tracker.id)
        if template is None:  # the subject column is no longer used: a new row holds the default
            db.add(EmailTemplate(tracker_id=tracker.id, subject=DEFAULT_SUBJECT, body_html=body))
        else:
            template.body_html = body
        detail = {"unknown_placeholders": unknown_placeholders(body)}
        if removed:
            detail["removed"] = removed
        _audit(tracker, "email_template_saved", tracker.id, detail)
        db.commit()
        if removed:
            flash(f"Email template saved. {REMOVED_NOTE} {', '.join(removed)}.", "warning")
        else:
            flash("Email template saved.", "success")
    else:
        flash("Unknown action.", "danger")
    return back


@bp.get("/trackers/<int:tracker_id>/mail/preview")
@require_tracker_role("owner")
def preview(tracker_id: int):
    return _page(g.tracker, _week(g.tracker))


@bp.post("/trackers/<int:tracker_id>/mail/test")
@require_tracker_role("owner")
def test_send(tracker_id: int):
    tracker = g.tracker
    refused = _refuse_if_archived(tracker, "mail.settings")
    if refused:
        return refused
    week = _week(tracker)
    user = current_user()
    try:
        sending.send_test(get_session(), tracker, week, user, datetime.now(timezone.utc))
    except (smtp.MailError, RenderBusy) as exc:
        flash(f"The test email could not be sent: {exc}", "danger")
    else:
        flash(f"A test email was sent to {user.email}.", "success")
    return redirect(url_for("mail.settings", tracker_id=tracker.id, week=week.isoformat()))


@bp.post("/trackers/<int:tracker_id>/mail/send")
@require_tracker_role("owner")
def send_now(tracker_id: int):
    tracker = g.tracker
    refused = _refuse_if_archived(tracker, "mail.settings")
    if refused:
        return refused
    week = _week(tracker)
    try:
        send = sending.send_report(
            get_session(), tracker, week, "manual", current_user().id, datetime.now(timezone.utc)
        )
    except ValueError as exc:
        flash(str(exc), "danger")
    else:
        if send.status == "sent":
            flash(f"The report for the week ending {week.isoformat()} was sent.", "success")
        elif send.status == "queued":
            flash("The report could not be sent now. It is queued and will be retried.", "danger")
        else:
            flash("The report could not be sent.", "danger")
    return redirect(url_for("mail.settings", tracker_id=tracker.id, week=week.isoformat()))
