"""Clerk webhook handlers — user / organization / membership events."""
from __future__ import annotations

import json

import pytest_asyncio
from sqlalchemy import select

from app.db.models import Organization, User, UserRole


# Helper to post the webhook payload without signature verification (the
# signing secret is blank in tests; the service logs a warning and accepts).
async def _post_event(client, payload: dict):
    return await client.post(
        "/api/v1/clerk/webhook",
        content=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )


async def test_organization_created_creates_org_row(client, db):
    r = await _post_event(
        client,
        {
            "type": "organization.created",
            "data": {
                "id": "org_clerk_acme",
                "slug": "acme-solar",
                "name": "Acme Solar",
            },
        },
    )
    assert r.status_code == 200
    rows = (
        await db.execute(select(Organization).where(Organization.slug == "acme-solar"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].name == "Acme Solar"


async def test_organization_updated_updates_name_and_logo(client, db):
    db.add(Organization(name="Old Name", slug="acme-solar"))
    await db.commit()

    r = await _post_event(
        client,
        {
            "type": "organization.updated",
            "data": {
                "slug": "acme-solar",
                "name": "Acme Solar Renewables",
                "image_url": "https://cdn.example.com/logo.png",
            },
        },
    )
    assert r.status_code == 200
    row = (
        await db.execute(select(Organization).where(Organization.slug == "acme-solar"))
    ).scalar_one()
    assert row.name == "Acme Solar Renewables"
    assert row.logo_url == "https://cdn.example.com/logo.png"


async def test_membership_created_creates_user_with_correct_org_and_role(client, db):
    db.add(Organization(name="Acme", slug="acme-solar"))
    await db.commit()

    r = await _post_event(
        client,
        {
            "type": "organizationMembership.created",
            "data": {
                "organization": {"id": "org_clerk_acme", "slug": "acme-solar"},
                "public_user_data": {
                    "user_id": "user_clerk_alice",
                    "identifier": "alice@acme.com",
                    "first_name": "Alice",
                    "last_name": "Adams",
                },
                "role": "admin",
            },
        },
    )
    assert r.status_code == 200
    user = (
        await db.execute(select(User).where(User.clerk_user_id == "user_clerk_alice"))
    ).scalar_one()
    assert user.email == "alice@acme.com"
    assert user.full_name == "Alice Adams"
    assert user.role == UserRole.ADMIN
    org = (
        await db.execute(select(Organization).where(Organization.id == user.organization_id))
    ).scalar_one()
    assert org.slug == "acme-solar"


async def test_membership_created_with_unknown_org_creates_org_on_the_fly(client, db):
    """Membership fires before organization.created in Clerk sometimes."""
    r = await _post_event(
        client,
        {
            "type": "organizationMembership.created",
            "data": {
                "organization": {
                    "id": "org_clerk_lazy",
                    "slug": "lazy-corp",
                    "name": "Lazy Corp",
                },
                "public_user_data": {
                    "user_id": "user_clerk_bob",
                    "identifier": "bob@lazycorp.com",
                },
                "role": "basic_member",
            },
        },
    )
    assert r.status_code == 200
    user = (
        await db.execute(select(User).where(User.clerk_user_id == "user_clerk_bob"))
    ).scalar_one()
    assert user.role == UserRole.ANALYST  # basic_member → analyst
    org = (
        await db.execute(select(Organization).where(Organization.id == user.organization_id))
    ).scalar_one()
    assert org.slug == "lazy-corp"


async def test_membership_unknown_role_defaults_to_viewer(client, db):
    db.add(Organization(name="X", slug="x-corp"))
    await db.commit()
    r = await _post_event(
        client,
        {
            "type": "organizationMembership.created",
            "data": {
                "organization": {"slug": "x-corp"},
                "public_user_data": {
                    "user_id": "user_clerk_carol",
                    "identifier": "carol@x-corp.com",
                },
                "role": "some_custom_role",
            },
        },
    )
    assert r.status_code == 200
    user = (
        await db.execute(select(User).where(User.clerk_user_id == "user_clerk_carol"))
    ).scalar_one()
    assert user.role == UserRole.VIEWER


async def test_membership_deleted_removes_user(client, db):
    db.add(Organization(name="X", slug="x-corp"))
    await db.commit()
    # First create the user via membership
    await _post_event(
        client,
        {
            "type": "organizationMembership.created",
            "data": {
                "organization": {"slug": "x-corp"},
                "public_user_data": {
                    "user_id": "user_clerk_dan",
                    "identifier": "dan@x-corp.com",
                },
                "role": "admin",
            },
        },
    )
    # Then drop the membership
    r = await _post_event(
        client,
        {
            "type": "organizationMembership.deleted",
            "data": {
                "public_user_data": {"user_id": "user_clerk_dan"},
            },
        },
    )
    assert r.status_code == 200
    assert r.json()["deleted"] is True
    remaining = (
        await db.execute(select(User).where(User.clerk_user_id == "user_clerk_dan"))
    ).scalar_one_or_none()
    assert remaining is None


async def test_unknown_event_type_returns_200_noop(client):
    r = await _post_event(client, {"type": "session.created", "data": {}})
    assert r.status_code == 200
    assert r.json()["handled"] == "noop"
