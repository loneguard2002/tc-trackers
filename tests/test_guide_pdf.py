"""The one-page quick-start PDF for each role (database; the page count test needs Chromium)."""

from __future__ import annotations

import re

import pytest

from tracker.guide import views as guide_views
from tracker.guide.content import ADMIN_SECTIONS
from tracker.report import limits
from tracker.report.render import BUSY_MESSAGE, RenderBusy


def test_quick_start_needs_sign_in(client):
    response = client.get("/help/quick-start/owner.pdf")
    assert response.status_code == 302 and "/login" in response.headers["Location"]


def test_unknown_section_is_404(client, logged_in_user):
    assert client.get("/help/quick-start/admin.pdf").status_code == 404


def test_quick_start_busy_goes_back_to_help(client, logged_in_user, monkeypatch):
    def busy(html, wait=None):
        raise RenderBusy()

    monkeypatch.setattr(guide_views, "html_to_pdf", busy)
    response = client.get("/help/quick-start/editor.pdf")
    assert response.status_code == 302 and response.headers["Location"].endswith("/help?section=editor")
    with client.session_transaction() as session:
        assert ("warning", BUSY_MESSAGE) in session["_flashes"]


def test_quick_start_over_the_limit_goes_back_to_help(client, logged_in_user, monkeypatch):
    drawn = []
    monkeypatch.setattr(guide_views.limits, "allow", lambda db, user_id, per_minute: False)
    monkeypatch.setattr(guide_views, "html_to_pdf", lambda html, wait=None: drawn.append(html) or b"%PDF-fake")
    response = client.get("/help/quick-start/owner.pdf")
    assert response.status_code == 302 and response.headers["Location"].endswith("/help?section=owner")
    assert not drawn
    with client.session_transaction() as session:
        assert ("warning", limits.limit_message(limits.DEFAULT_PER_MINUTE, "file")) in session["_flashes"]
    assert "You have downloaded 10 files in the last minute." in limits.limit_message(10, "file")


def test_quick_start_sends_the_pdf(client, logged_in_user, monkeypatch):
    monkeypatch.setattr(guide_views, "html_to_pdf", lambda html, wait=None: b"%PDF-fake")
    response = client.get("/help/quick-start/viewer.pdf")
    assert response.status_code == 200 and response.mimetype == "application/pdf"
    assert "tracker-quick-start-viewer.pdf" in response.headers["Content-Disposition"]


def test_getting_started_sends_the_pdf(client, logged_in_user, monkeypatch):
    monkeypatch.setattr(guide_views, "html_to_pdf", lambda html, wait=None: b"%PDF-fake")
    response = client.get("/help/quick-start/start.pdf")
    assert response.status_code == 200 and response.mimetype == "application/pdf"
    assert "tracker-quick-start-start.pdf" in response.headers["Content-Disposition"]


def test_help_links_to_the_open_sections_pdf(client, logged_in_user):
    html = client.get("/help?section=viewer").get_data(as_text=True)
    assert re.search(r'href="/help/quick-start/viewer\.pdf"[^>]*>\s*Download as a one-page PDF', html)


def test_print_html_is_self_contained(client, logged_in_user, monkeypatch):
    seen = []
    monkeypatch.setattr(guide_views, "html_to_pdf", lambda html, wait=None: seen.append(html) or b"%PDF-fake")
    assert client.get("/help/quick-start/owner.pdf").status_code == 200
    html = seen[0]
    assert "<script" not in html and 'src="/static' not in html
    assert "data:image/png;base64," in html
    body = html.split("</style>", 1)[1]
    assert "Add the groups" in body
    assert "Needs the" in body
    assert "<strong>Who sees it</strong>" in body
    assert "Open Help in the tracker for more: http://localhost/help" in body
    for section in ADMIN_SECTIONS:
        assert section.title not in body


@pytest.mark.browser
@pytest.mark.parametrize("role", ["start", "owner", "editor", "viewer"])
def test_each_quick_start_is_one_a4_page(client, logged_in_user, role):
    response = client.get(f"/help/quick-start/{role}.pdf")
    assert response.status_code == 200
    assert len(re.findall(rb"/Type\s*/Page[^s]", response.data)) == 1
