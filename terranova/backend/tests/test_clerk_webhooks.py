"""Clerk webhook handlers — user / organization / membership events."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.db.models import Organization, User, UserRole
from app.services import clerk_webhook_service as svc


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


# ---------- user.created idempotency across Clerk environments ----------


def _user_created_payload(
    clerk_user_id: str,
    email: str,
    email_id: str = "idn_1",
    verified: bool = True,
):
    return {
        "type": "user.created",
        "data": {
            "id": clerk_user_id,
            "primary_email_address_id": email_id,
            "email_addresses": [
                {
                    "id": email_id,
                    "email_address": email,
                    "verification": {
                        "status": "verified" if verified else "unverified"
                    },
                }
            ],
            "first_name": "Test",
            "last_name": "User",
        },
    }


async def test_user_created_adopts_existing_row_when_email_matches(client, db):
    """A dev-tier User row with the same email but a different clerk_user_id
    must be adopted (clerk_user_id rebound) instead of triggering a
    users.email unique-constraint violation. This is the Phase-5 cutover
    bug: pk_test_ signup created a row, pk_live_ re-signup with the same
    email used to 409 on the bare INSERT.
    """
    org = Organization(name="Acme", slug="acme-solar")
    db.add(org)
    await db.commit()
    db.add(
        User(
            organization_id=org.id,
            clerk_user_id="user_clerk_dev_tier",
            email="founder@example.com",
            full_name="Old Name",
            role=UserRole.VIEWER,
        )
    )
    await db.commit()

    r = await _post_event(
        client,
        _user_created_payload("user_clerk_prod_tier", "founder@example.com"),
    )
    assert r.status_code == 200

    rows = (
        await db.execute(select(User).where(User.email == "founder@example.com"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].clerk_user_id == "user_clerk_prod_tier"
    assert rows[0].full_name == "Test User"


async def test_user_created_unverified_email_does_not_adopt_row(client, db):
    """An UNVERIFIED primary email must NOT adopt a pre-provisioned row. The
    email-fallback rebinds clerk_user_id onto an existing (possibly ADMIN /
    platform-staff) row — safe only when Clerk has verified the address.
    Guards against a flow that surfaces an unverified email becoming account
    takeover.
    """
    org = Organization(name="Acme", slug="acme-solar")
    db.add(org)
    await db.commit()
    db.add(
        User(
            organization_id=org.id,
            clerk_user_id="user_clerk_seeded_admin",
            email="admin@acme.com",
            full_name="Seeded Admin",
            role=UserRole.ADMIN,
        )
    )
    await db.commit()

    r = await _post_event(
        client,
        _user_created_payload(
            "user_clerk_attacker", "admin@acme.com", verified=False
        ),
    )
    assert r.status_code == 200
    assert r.json()["user_id"] is None

    # The seeded row is untouched — clerk_user_id NOT rebound to the attacker.
    row = (
        await db.execute(select(User).where(User.email == "admin@acme.com"))
    ).scalar_one()
    assert row.clerk_user_id == "user_clerk_seeded_admin"
    assert row.role == UserRole.ADMIN
    # And no new row was created for the attacker identity.
    attacker = (
        await db.execute(
            select(User).where(User.clerk_user_id == "user_clerk_attacker")
        )
    ).scalar_one_or_none()
    assert attacker is None


async def test_user_updated_by_clerk_user_id_still_updates_same_row(client, db):
    org = Organization(name="Acme", slug="acme-solar")
    db.add(org)
    await db.commit()
    db.add(
        User(
            organization_id=org.id,
            clerk_user_id="user_clerk_alice",
            email="alice@example.com",
            full_name="Alice Old",
            role=UserRole.ANALYST,
        )
    )
    await db.commit()

    r = await _post_event(
        client,
        {
            "type": "user.updated",
            "data": {
                "id": "user_clerk_alice",
                "primary_email_address_id": "idn_a",
                "email_addresses": [
                    {"id": "idn_a", "email_address": "alice@example.com"}
                ],
                "first_name": "Alice",
                "last_name": "New",
            },
        },
    )
    assert r.status_code == 200

    rows = (
        await db.execute(
            select(User).where(User.clerk_user_id == "user_clerk_alice")
        )
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].full_name == "Alice New"
    assert rows[0].role == UserRole.ANALYST  # role untouched by user.* events


async def test_user_created_with_fresh_identity_does_not_provision(client, db):
    """A ``user.created`` for an identity we've never provisioned must NOT
    create a User row. Terranova is a proprietary managed service — access is
    granted explicitly (membership event / admin), never by the mere existence
    of a Clerk account. This is the fix for the self-provisioning hole where a
    stranger's signup was auto-attached to the oldest org as VIEWER.
    """
    db.add(Organization(name="Acme", slug="acme-solar"))
    await db.commit()

    r = await _post_event(
        client,
        _user_created_payload("user_clerk_new", "newcomer@example.com"),
    )
    assert r.status_code == 200
    assert r.json()["user_id"] is None

    row = (
        await db.execute(
            select(User).where(User.clerk_user_id == "user_clerk_new")
        )
    ).scalar_one_or_none()
    assert row is None


# --------------------------------------------------------------------------- #
# verify_signature environment behavior (defense in depth, #439 follow-up)      #
#                                                                              #
# The boot guard (Settings) already stops prod/staging from booting with a     #
# blank secret. verify_signature must ALSO be safe on its own: a blank secret  #
# hard-raises in prod/staging (never process a webhook unverified), and stays  #
# a warn-and-skip convenience in local/dev/test (what the suite above relies   #
# on — those tests post with a blank secret and expect acceptance).            #
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("env", ["prod", "staging"])
def test_verify_signature_hard_raises_on_blank_secret_in_prod(monkeypatch, env):
    monkeypatch.setattr(
        svc, "get_settings",
        lambda: SimpleNamespace(clerk_webhook_signing_secret="", env=env),
    )
    with pytest.raises(svc.WebhookSignatureError):
        svc.verify_signature({}, b"{}")


@pytest.mark.parametrize("env", ["local", "dev", "test"])
def test_verify_signature_skips_on_blank_secret_in_non_prod(monkeypatch, env):
    monkeypatch.setattr(
        svc, "get_settings",
        lambda: SimpleNamespace(clerk_webhook_signing_secret="", env=env),
    )
    # No raise, returns None — the dev/test convenience the suite above depends on.
    assert svc.verify_signature({}, b"{}") is None
