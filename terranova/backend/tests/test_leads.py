"""Lead intake endpoints — free-first-flight funnel (Move #2 PR β).

Public POST creates leads. Admin-only GET lists them.

Pre-customer surface: POST has no auth (anyone with the URL can
submit); GET is global-across-all-orgs because the founder reviewing
leads sees everyone's submission. Both are documented exemptions in
`KNOWN_ISOLATION_COVERED` of test_multi_tenant_isolation.
"""
from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import select

from app.db.models import Lead
from app.middleware.rate_limit import limiter


_VALID_PAYLOAD = {
    "name": "Asset Manager",
    "email": "am@example-utility.com",
    "vertical": "solar",
    "capacity_mw": 45.0,
    "location": "Midland, TX",
    "description": "We have 4 sites, want to evaluate.",
}


async def test_post_creates_a_lead_anonymously(client, db):
    r = await client.post("/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD)
    assert r.status_code == 201, r.text
    assert r.json() == {"ok": True}

    rows = (await db.execute(select(Lead))).scalars().all()
    assert len(rows) == 1
    assert rows[0].name == "Asset Manager"
    assert rows[0].email == "am@example-utility.com"
    assert rows[0].vertical == "solar"
    assert rows[0].capacity_mw == 45.0
    assert rows[0].status == "new"
    assert rows[0].source == "pricing_page"


async def test_post_normalizes_email_to_lowercase(client, db):
    payload = {**_VALID_PAYLOAD, "email": "MixedCase@Example.COM"}
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 201
    row = (await db.execute(select(Lead))).scalar_one()
    assert row.email == "mixedcase@example.com"


async def test_post_accepts_substation_with_no_capacity_mw(client, db):
    payload = {
        **_VALID_PAYLOAD,
        "vertical": "substation",
        "capacity_mw": None,
        "description": "3 substations, NERC CIP scope TBD.",
    }
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 201
    row = (await db.execute(select(Lead))).scalar_one()
    assert row.vertical == "substation"
    assert row.capacity_mw is None


async def test_post_rejects_invalid_email(client):
    payload = {**_VALID_PAYLOAD, "email": "not-an-email"}
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 422


async def test_post_rejects_invalid_vertical(client):
    payload = {**_VALID_PAYLOAD, "vertical": "wind"}
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 422


async def test_post_rejects_negative_capacity(client):
    payload = {**_VALID_PAYLOAD, "capacity_mw": -5.0}
    r = await client.post("/api/v1/leads/free-flight-request", json=payload)
    assert r.status_code == 422


async def test_post_is_rate_limited_after_burst(client):
    """The 11th submission from the same IP within 60s gets a 429.

    Prod limit is 10/min/IP per `config.rate_limit_lead_create`. This
    proves the @limiter.limit decoration is wired correctly.
    """
    limiter.reset()
    limiter.enabled = True
    try:
        for i in range(11):
            r = await client.post(
                "/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD
            )
            if r.status_code == 429:
                assert "Rate limit" in r.json()["detail"]
                return
        assert False, "expected a 429 within 11 requests, got none"
    finally:
        limiter.reset()


async def test_get_requires_staff(
    client, seeded_org, admin_headers, viewer_headers, staff_headers
):
    # Seed a lead via the public endpoint first.
    await client.post("/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD)

    # Anonymous → 401
    r_anon = await client.get("/api/v1/leads")
    assert r_anon.status_code == 401

    # Viewer → 403
    r_viewer = await client.get("/api/v1/leads", headers=viewer_headers)
    assert r_viewer.status_code == 403

    # Plain customer-org admin → 403. Leads are cross-org; only Terranova
    # staff may read the pipeline (regression guard for the admin->staff
    # migration — a customer admin must not see other tenants' leads).
    r_admin = await client.get("/api/v1/leads", headers=admin_headers)
    assert r_admin.status_code == 403

    # Terranova staff → 200
    r_staff = await client.get("/api/v1/leads", headers=staff_headers)
    assert r_staff.status_code == 200
    body = r_staff.json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "Asset Manager"


async def test_get_returns_newest_first(client, seeded_org, staff_headers):
    for i in range(3):
        payload = {**_VALID_PAYLOAD, "name": f"Lead {i}"}
        await client.post("/api/v1/leads/free-flight-request", json=payload)

    r = await client.get("/api/v1/leads", headers=staff_headers)
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 3
    # Newest first.
    assert items[0]["name"] == "Lead 2"
    assert items[2]["name"] == "Lead 0"


async def test_get_filters_by_status(client, seeded_org, staff_headers, db):
    await client.post("/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD)
    payload2 = {**_VALID_PAYLOAD, "name": "Different Status"}
    await client.post("/api/v1/leads/free-flight-request", json=payload2)

    # Manually flip one lead's status to 'contacted' so the filter has
    # something to distinguish.
    rows = (await db.execute(select(Lead))).scalars().all()
    rows[0].status = "contacted"
    await db.commit()

    r_new = await client.get("/api/v1/leads?status=new", headers=staff_headers)
    assert r_new.status_code == 200
    assert r_new.json()["total"] == 1

    r_contacted = await client.get(
        "/api/v1/leads?status=contacted", headers=staff_headers
    )
    assert r_contacted.status_code == 200
    assert r_contacted.json()["total"] == 1


# ---------- PATCH /leads/{id} triage ----------


async def _seed_one_lead(client, db) -> int:
    await client.post("/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD)
    row = (await db.execute(select(Lead))).scalar_one()
    return row.id


async def test_patch_updates_status_and_note(client, seeded_org, staff_headers, db):
    lead_id = await _seed_one_lead(client, db)

    r = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"status": "contacted", "reviewer_note": "Called, sending a quote."},
        headers=staff_headers,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "contacted"
    assert body["reviewer_note"] == "Called, sending a quote."
    # Reviewer stamp is set.
    assert body["reviewed_by"] is not None
    assert body["reviewed_at"] is not None

    # Persisted.
    row = (await db.execute(select(Lead))).scalar_one()
    assert row.status == "contacted"
    assert row.reviewer_note == "Called, sending a quote."
    assert row.reviewed_by is not None


async def test_patch_status_only_leaves_note_untouched(
    client, seeded_org, staff_headers, db
):
    lead_id = await _seed_one_lead(client, db)
    await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"reviewer_note": "first note"},
        headers=staff_headers,
    )
    r = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"status": "qualified"},
        headers=staff_headers,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "qualified"
    assert body["reviewer_note"] == "first note"  # untouched


async def test_patch_requires_staff(
    client, seeded_org, admin_headers, viewer_headers, staff_headers, db
):
    lead_id = await _seed_one_lead(client, db)
    patch = {"status": "contacted"}

    assert (await client.patch(f"/api/v1/leads/{lead_id}", json=patch)).status_code == 401
    assert (
        await client.patch(
            f"/api/v1/leads/{lead_id}", json=patch, headers=viewer_headers
        )
    ).status_code == 403
    # A plain customer-org admin must not triage the cross-tenant pipeline.
    assert (
        await client.patch(
            f"/api/v1/leads/{lead_id}", json=patch, headers=admin_headers
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/leads/{lead_id}", json=patch, headers=staff_headers
        )
    ).status_code == 200


async def test_patch_unknown_lead_404(client, seeded_org, staff_headers):
    r = await client.patch(
        "/api/v1/leads/999999", json={"status": "contacted"}, headers=staff_headers
    )
    assert r.status_code == 404


async def test_patch_invalid_status_422(client, seeded_org, staff_headers, db):
    lead_id = await _seed_one_lead(client, db)
    r = await client.patch(
        f"/api/v1/leads/{lead_id}",
        json={"status": "bogus"},
        headers=staff_headers,
    )
    assert r.status_code == 422


# ---------- new-lead notification (best-effort) ----------


async def test_new_lead_emails_notification_when_configured(client, monkeypatch):
    """When LEAD_NOTIFICATION_EMAIL is set, submitting a lead best-effort emails
    the recipient. The public POST still succeeds regardless."""
    from app.services import lead_service as ls

    sent: list = []

    class _Recorder:
        def send(self, payload):
            sent.append(payload)

    monkeypatch.setattr(
        ls,
        "get_settings",
        lambda: SimpleNamespace(lead_notification_email="ops@terranova.test"),
    )
    monkeypatch.setattr(ls, "make_mailer_from_settings", lambda *a, **k: _Recorder())

    r = await client.post("/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD)
    assert r.status_code == 201
    assert len(sent) == 1
    assert sent[0].to == "ops@terranova.test"
    assert "Asset Manager" in sent[0].subject


async def test_notification_escapes_every_prospect_typed_field(monkeypatch):
    """The lead form is public and the notification is HTML in the owner's
    inbox: markup typed by a prospect must arrive as text, not as markup.
    Driven on the service function with a bare row, so no field is left to a
    schema's goodwill."""
    from app.db.models import Lead
    from app.services import lead_service as ls

    sent: list = []

    class _Recorder:
        def send(self, payload):
            sent.append(payload)

    monkeypatch.setattr(
        ls, "get_settings",
        lambda: SimpleNamespace(lead_notification_email="ops@terranova.test"),
    )
    monkeypatch.setattr(ls, "make_mailer_from_settings", lambda *a, **k: _Recorder())

    row = Lead(
        name='Eve <b onmouseover="x()">Adams</b>',
        email='eve@example.com"><img src=x onerror=alert(1)>',
        vertical="solar<script>",
        capacity_mw=12.5,
        location="<a href='https://evil.example'>Midland, TX</a>",
        description="<script>alert('owner inbox')</script> & more",
        source="pricing_page</li><li>injected",
    )
    await ls._notify_new_lead(row)

    assert len(sent) == 1
    body = sent[0].html_body
    for raw in ("<script", "<img", "<a href", "<b onmouseover", "</li><li>injected"):
        assert raw not in body, raw
    for escaped in ("&lt;script&gt;alert(&#x27;owner inbox&#x27;)&lt;/script&gt; &amp; more",
                    "&lt;b onmouseover=&quot;x()&quot;&gt;Adams&lt;/b&gt;",
                    "&lt;a href=&#x27;https://evil.example&#x27;&gt;Midland, TX&lt;/a&gt;",
                    "&lt;img src=x onerror=alert(1)&gt;",
                    "Capacity: 12.5 MW"):
        assert escaped in body, escaped
    # The markup the TEMPLATE owns is still markup.
    assert "<h2>New inspection request</h2>" in body and "<ul>" in body


async def test_notification_subject_cannot_carry_a_header_break(monkeypatch):
    """A newline in the name or location would end the Subject header and
    start one of the prospect's choosing; the subject is one line."""
    from app.db.models import Lead
    from app.services import lead_service as ls

    sent: list = []

    class _Recorder:
        def send(self, payload):
            sent.append(payload)

    monkeypatch.setattr(
        ls, "get_settings",
        lambda: SimpleNamespace(lead_notification_email="ops@terranova.test"),
    )
    monkeypatch.setattr(ls, "make_mailer_from_settings", lambda *a, **k: _Recorder())

    row = Lead(name="Eve\r\nBcc: everyone@example.com", email="eve@example.com",
               vertical="solar", capacity_mw=None, location="Midland,\rTX",
               description="hi", source="pricing_page")
    await ls._notify_new_lead(row)

    subject = sent[0].subject
    assert "\r" not in subject and "\n" not in subject
    assert subject == "New inspection request — Eve Bcc: everyone@example.com (Midland, TX)"
    assert ls._one_line("a\rb\n\nc  \t d") == "a b c d"


async def test_the_subject_and_the_plain_text_part_carry_the_characters_not_entities(monkeypatch):
    """Escaping belongs to the HTML body only. The Subject is a header, not
    HTML, and the text/plain alternative the mailer derives from the body must
    read O'Brien & R&D, not O&#x27;Brien &amp; R&amp;D."""
    from app.db.models import Lead
    from app.services import lead_service as ls
    from app.services.mailer import _strip_tags

    sent: list = []

    class _Recorder:
        def send(self, payload):
            sent.append(payload)

    monkeypatch.setattr(
        ls, "get_settings",
        lambda: SimpleNamespace(lead_notification_email="ops@terranova.test"),
    )
    monkeypatch.setattr(ls, "make_mailer_from_settings", lambda *a, **k: _Recorder())

    row = Lead(name="O'Brien & Co", email="ob@example.com", vertical="solar",
               capacity_mw=3.0, location="R&D \"campus\"", description="<script>x</script> & done",
               source="pricing_page")
    await ls._notify_new_lead(row)

    assert sent[0].subject == "New inspection request — O'Brien & Co (R&D \"campus\")"
    assert "O&#x27;Brien" not in sent[0].subject
    text = _strip_tags(sent[0].html_body)
    assert "O'Brien & Co" in text and 'R&D "campus"' in text
    # The entity that spells a tag becomes TEXT in the plain part, never markup
    # the stripper would have removed: the prospect's words are kept, inert.
    assert "<script>x</script> & done" in text
    assert "&lt;" not in text and "&amp;" not in text


async def test_new_lead_no_email_when_recipient_blank(client, monkeypatch, db):
    """Default (blank recipient) → no mail attempted, submission still succeeds."""
    from app.services import lead_service as ls

    called = {"n": 0}

    def _boom(*a, **k):
        called["n"] += 1
        raise AssertionError("mailer must not be built when recipient is blank")

    # get_settings default has lead_notification_email="" in the test env.
    monkeypatch.setattr(ls, "make_mailer_from_settings", _boom)

    r = await client.post("/api/v1/leads/free-flight-request", json=_VALID_PAYLOAD)
    assert r.status_code == 201
    assert called["n"] == 0
    assert (await db.execute(select(Lead))).scalar_one() is not None
