"""Feedback endpoint tests."""
from __future__ import annotations

from sqlalchemy import select

from app.db.models import FeedbackSubmission


async def test_post_feedback_persists_row(
    client, admin_headers, seeded_org, db
):
    org, admin, _ = seeded_org
    r = await client.post(
        "/api/v1/feedback",
        headers=admin_headers,
        json={
            "message": "Map zoom feels sluggish on large sites.",
            "context": {"page": "/sites/abc", "browser": "Chrome 130"},
        },
    )
    assert r.status_code == 201
    body = r.json()
    assert body["message"].startswith("Map zoom")
    assert body["user_id"] == str(admin.id)
    assert body["organization_id"] == str(org.id)
    assert body["context"]["browser"] == "Chrome 130"

    rows = (await db.execute(select(FeedbackSubmission))).scalars().all()
    assert len(rows) == 1
    assert rows[0].message.startswith("Map zoom")


async def test_post_feedback_requires_message(client, admin_headers, seeded_org):
    r = await client.post(
        "/api/v1/feedback",
        headers=admin_headers,
        json={"message": "", "context": {}},
    )
    assert r.status_code == 422


async def test_post_feedback_without_auth_returns_401(client):
    r = await client.post(
        "/api/v1/feedback", json={"message": "hi", "context": {}}
    )
    assert r.status_code == 401
