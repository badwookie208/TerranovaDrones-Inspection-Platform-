"""Org hierarchy (parent -> sub-org) — data model + accessible_org_ids helper.

PR 1 of the customer-org-hierarchy arc: verifies the parent_org_id column,
the self-referential ORM relationships, the read-scope helper, and the
depth/cycle validation. No endpoint consumes the helper yet (that's PR 2),
so these are pure model/service unit tests.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations

import pytest
import pytest_asyncio
from fastapi import HTTPException

from app.db.models import Organization, User, UserRole
from app.services.org_access import (
    accessible_org_ids,
    child_org_ids,
    ensure_valid_parent,
)


async def _org(db, name, slug, parent_org_id=None):
    org = Organization(name=name, slug=slug, parent_org_id=parent_org_id)
    db.add(org)
    await db.flush()
    return org


async def _user(db, org_id, email, role=UserRole.VIEWER):
    u = User(
        organization_id=org_id,
        clerk_user_id=f"user_{email}",
        email=email,
        full_name=email,
        role=role,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def hierarchy(db):
    """Orsted (parent) -> {Permian, Sparta, Mockingbird}; plus one
    unrelated standalone org. Returns a dict of the created rows."""
    orsted = await _org(db, "Orsted", "orsted")
    permian = await _org(db, "Permian", "permian", parent_org_id=orsted.id)
    sparta = await _org(db, "Sparta", "sparta", parent_org_id=orsted.id)
    mockingbird = await _org(
        db, "Mockingbird", "mockingbird", parent_org_id=orsted.id
    )
    standalone = await _org(db, "Standalone", "standalone")
    await db.commit()
    return {
        "orsted": orsted,
        "permian": permian,
        "sparta": sparta,
        "mockingbird": mockingbird,
        "standalone": standalone,
    }


# ---- ORM relationships ----------------------------------------------------


async def test_parent_and_sub_orgs_relationships(db, hierarchy):
    orsted = hierarchy["orsted"]
    permian = hierarchy["permian"]
    await db.refresh(orsted, ["sub_orgs"])
    await db.refresh(permian, ["parent"])
    sub_ids = {o.id for o in orsted.sub_orgs}
    assert sub_ids == {
        hierarchy["permian"].id,
        hierarchy["sparta"].id,
        hierarchy["mockingbird"].id,
    }
    assert permian.parent.id == orsted.id
    assert orsted.parent_org_id is None


async def test_child_org_ids(db, hierarchy):
    kids = await child_org_ids(db, hierarchy["orsted"].id)
    assert kids == {
        hierarchy["permian"].id,
        hierarchy["sparta"].id,
        hierarchy["mockingbird"].id,
    }
    # A sub-org (leaf) has no children.
    assert await child_org_ids(db, hierarchy["permian"].id) == set()


# ---- accessible_org_ids ---------------------------------------------------


async def test_parent_user_sees_self_plus_children(db, hierarchy):
    admin = await _user(db, hierarchy["orsted"].id, "orsted-admin@t.dev",
                        role=UserRole.ADMIN)
    ids = await accessible_org_ids(db, admin)
    assert ids == {
        hierarchy["orsted"].id,
        hierarchy["permian"].id,
        hierarchy["sparta"].id,
        hierarchy["mockingbird"].id,
    }


async def test_sub_org_user_sees_only_own_org_not_siblings(db, hierarchy):
    permian_user = await _user(db, hierarchy["permian"].id, "permian@t.dev")
    ids = await accessible_org_ids(db, permian_user)
    # Sees only Permian — NOT its siblings, NOT the Orsted parent.
    assert ids == {hierarchy["permian"].id}
    assert hierarchy["sparta"].id not in ids
    assert hierarchy["mockingbird"].id not in ids
    assert hierarchy["orsted"].id not in ids


async def test_standalone_org_user_sees_only_own_org(db, hierarchy):
    user = await _user(db, hierarchy["standalone"].id, "standalone@t.dev")
    assert await accessible_org_ids(db, user) == {hierarchy["standalone"].id}


# ---- ensure_valid_parent (depth <= 2, no cycles) --------------------------


async def test_valid_parent_passes(db, hierarchy):
    # Assigning the standalone org under the top-level Orsted is fine.
    await ensure_valid_parent(
        db,
        parent_org_id=hierarchy["orsted"].id,
        org_id=hierarchy["standalone"].id,
    )


async def test_none_parent_is_noop(db, hierarchy):
    await ensure_valid_parent(db, parent_org_id=None, org_id=hierarchy["permian"].id)


async def test_self_parent_rejected(db, hierarchy):
    with pytest.raises(HTTPException) as exc:
        await ensure_valid_parent(
            db,
            parent_org_id=hierarchy["orsted"].id,
            org_id=hierarchy["orsted"].id,
        )
    assert exc.value.status_code == 400


async def test_missing_parent_rejected(db, hierarchy):
    from uuid import uuid4

    with pytest.raises(HTTPException) as exc:
        await ensure_valid_parent(db, parent_org_id=uuid4())
    assert exc.value.status_code == 404


async def test_parent_that_is_already_a_sub_org_rejected(db, hierarchy):
    # Permian is already a sub-org; nothing may nest under it (depth 3).
    with pytest.raises(HTTPException) as exc:
        await ensure_valid_parent(
            db,
            parent_org_id=hierarchy["permian"].id,
            org_id=hierarchy["standalone"].id,
        )
    assert exc.value.status_code == 409


async def test_org_with_children_cannot_become_sub_org(db, hierarchy):
    # Orsted has sub-orgs; it can't be re-parented under the standalone org.
    with pytest.raises(HTTPException) as exc:
        await ensure_valid_parent(
            db,
            parent_org_id=hierarchy["standalone"].id,
            org_id=hierarchy["orsted"].id,
        )
    assert exc.value.status_code == 409
