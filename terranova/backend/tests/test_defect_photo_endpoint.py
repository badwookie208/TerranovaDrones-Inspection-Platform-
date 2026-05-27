"""Field-tech photo upload endpoint."""
from __future__ import annotations

import pytest_asyncio


@pytest_asyncio.fixture
async def defect_id(client, admin_headers, seeded_org, seeded_defect_types):
    """Create a minimal inspection + defect to attach photos to."""
    site = await client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={"name": "Photo Site", "vertical": "solar"},
    )
    insp = await client.post(
        "/api/v1/inspections",
        headers=admin_headers,
        json={
            "site_id": site.json()["id"],
            "inspection_date": "2026-05-25T10:00:00Z",
        },
    )
    dt = seeded_defect_types["hotspot_multi"]
    defect = await client.post(
        "/api/v1/defects",
        headers=admin_headers,
        json={
            "inspection_id": insp.json()["id"],
            "defect_type_id": str(dt.id),
            "severity": 4,
        },
    )
    return defect.json()["id"]


async def test_upload_photo_appends_correlation_note(
    client, admin_headers, defect_id
):
    photo_bytes = b"\xff\xd8\xff\xe0" + b"x" * 64  # fake JPEG header + padding
    r = await client.post(
        f"/api/v1/defects/{defect_id}/photos",
        headers=admin_headers,
        files={"file": ("field.jpg", photo_bytes, "image/jpeg")},
    )
    assert r.status_code == 200
    body = r.json()
    photo_notes = [
        n for n in body["correlation_notes"] if n.get("kind") == "field_photo"
    ]
    assert len(photo_notes) == 1
    assert photo_notes[0]["url"]
    assert photo_notes[0]["uploaded_at"]
    assert photo_notes[0]["uploaded_by"]


async def test_upload_multiple_photos_increments_index(
    client, admin_headers, defect_id
):
    photo_bytes = b"\xff\xd8\xff\xe0" + b"x" * 64
    for i in range(3):
        r = await client.post(
            f"/api/v1/defects/{defect_id}/photos",
            headers=admin_headers,
            files={"file": (f"p{i}.jpg", photo_bytes, "image/jpeg")},
        )
        assert r.status_code == 200

    final = await client.get(
        f"/api/v1/defects/{defect_id}", headers=admin_headers
    )
    photo_notes = [
        n for n in final.json()["correlation_notes"] if n.get("kind") == "field_photo"
    ]
    assert len(photo_notes) == 3
    # URLs should be distinct (different index suffix)
    assert len({n["url"] for n in photo_notes}) == 3


async def test_upload_rejects_disallowed_content_type(
    client, admin_headers, defect_id
):
    r = await client.post(
        f"/api/v1/defects/{defect_id}/photos",
        headers=admin_headers,
        files={"file": ("evil.exe", b"MZ\x90", "application/octet-stream")},
    )
    assert r.status_code == 415


async def test_upload_to_other_org_defect_returns_404(
    client, other_headers, defect_id, seeded_other_org
):
    photo_bytes = b"\xff\xd8\xff\xe0" + b"x" * 64
    r = await client.post(
        f"/api/v1/defects/{defect_id}/photos",
        headers=other_headers,
        files={"file": ("p.jpg", photo_bytes, "image/jpeg")},
    )
    assert r.status_code == 404
