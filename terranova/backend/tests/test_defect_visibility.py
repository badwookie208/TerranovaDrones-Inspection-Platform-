"""Customer-visibility gate for defects — POST /defects/{id}/visibility (PR 5).

Findings are visible to the customer by default; Terranova staff can
unpublish a specific defect. Non-staff reads filter to visible defects;
staff see all and toggle the flag.

See docs/scoping/customer-org-hierarchy-staff-portal-2026-07-09.md.
"""
from __future__ import annotations


async def _make_defect(client, headers, dt_id: str) -> str:
    site = await client.post(
        "/api/v1/sites", headers=headers,
        json={"name": "S", "vertical": "solar"},
    )
    sid = site.json()["id"]
    insp = await client.post(
        "/api/v1/inspections", headers=headers,
        json={"site_id": sid, "inspection_date": "2026-07-01T10:00:00Z"},
    )
    iid = insp.json()["id"]
    d = await client.post(
        "/api/v1/defects", headers=headers,
        json={
            "inspection_id": iid,
            "defect_type_id": dt_id,
            "severity": 4,
            "affected_module_count": 1,
        },
    )
    assert d.status_code == 201, d.text
    return d.json()["id"]


async def test_defect_visible_to_customer_by_default(
    client, seeded_org, seeded_defect_types, admin_headers
):
    dt = str(seeded_defect_types["hotspot_multi"].id)
    did = await _make_defect(client, admin_headers, dt)
    r = await client.get(f"/api/v1/defects/{did}", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["visible_to_customer"] is True


async def test_staff_hides_defect_from_customer(
    client, seeded_org, seeded_defect_types, admin_headers, viewer_headers, staff_headers
):
    dt = str(seeded_defect_types["hotspot_multi"].id)
    did = await _make_defect(client, admin_headers, dt)

    hide = await client.post(
        f"/api/v1/defects/{did}/visibility",
        headers=staff_headers,
        json={"visible": False},
    )
    assert hide.status_code == 200, hide.text
    assert hide.json()["visible_to_customer"] is False

    # Non-staff (the customer's own admin AND a viewer) can no longer see it.
    assert (
        await client.get(f"/api/v1/defects/{did}", headers=admin_headers)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/defects/{did}", headers=viewer_headers)
    ).status_code == 404
    admin_list = await client.get("/api/v1/defects", headers=admin_headers)
    assert did not in {x["id"] for x in admin_list.json()["items"]}

    # Staff still see it (list + get).
    assert (
        await client.get(f"/api/v1/defects/{did}", headers=staff_headers)
    ).status_code == 200
    staff_list = await client.get("/api/v1/defects", headers=staff_headers)
    assert did in {x["id"] for x in staff_list.json()["items"]}


async def test_staff_can_republish(
    client, seeded_org, seeded_defect_types, admin_headers, staff_headers
):
    dt = str(seeded_defect_types["hotspot_multi"].id)
    did = await _make_defect(client, admin_headers, dt)
    await client.post(
        f"/api/v1/defects/{did}/visibility",
        headers=staff_headers, json={"visible": False},
    )
    # Hidden → customer 404.
    assert (
        await client.get(f"/api/v1/defects/{did}", headers=admin_headers)
    ).status_code == 404
    # Re-publish.
    show = await client.post(
        f"/api/v1/defects/{did}/visibility",
        headers=staff_headers, json={"visible": True},
    )
    assert show.status_code == 200
    assert show.json()["visible_to_customer"] is True
    assert (
        await client.get(f"/api/v1/defects/{did}", headers=admin_headers)
    ).status_code == 200


async def test_hidden_defect_excluded_from_aggregates(
    client, seeded_org, seeded_defect_types, admin_headers, staff_headers
):
    """A hidden defect must not leak via counts/aggregates either — the
    inspection defect_count and the dashboard open-critical KPI drop when
    staff hide a defect (regression guard for the PR-5 review finding that
    the gate was applied only in defect_service, not the aggregate paths)."""
    dt = str(seeded_defect_types["hotspot_multi"].id)
    site = await client.post(
        "/api/v1/sites", headers=admin_headers,
        json={"name": "Agg", "vertical": "solar"},
    )
    sid = site.json()["id"]
    insp = await client.post(
        "/api/v1/inspections", headers=admin_headers,
        json={"site_id": sid, "inspection_date": "2026-07-01T10:00:00Z"},
    )
    iid = insp.json()["id"]

    async def _crit_defect():
        d = await client.post(
            "/api/v1/defects", headers=admin_headers,
            json={"inspection_id": iid, "defect_type_id": dt,
                  "severity": 5, "affected_module_count": 1},
        )
        assert d.status_code == 201, d.text
        return d.json()["id"]

    d1 = await _crit_defect()
    await _crit_defect()

    def _defect_count(body):
        return next(x["defect_count"] for x in body["items"] if x["id"] == iid)

    # Baseline: the customer sees both.
    il = await client.get("/api/v1/inspections", headers=admin_headers)
    assert _defect_count(il.json()) == 2
    dash = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    assert dash.json()["open_critical_defects"] == 2

    # Staff hide one → the customer's count + KPI drop to 1.
    await client.post(
        f"/api/v1/defects/{d1}/visibility",
        headers=staff_headers, json={"visible": False},
    )
    il2 = await client.get("/api/v1/inspections", headers=admin_headers)
    assert _defect_count(il2.json()) == 1
    dash2 = await client.get("/api/v1/dashboard/portfolio", headers=admin_headers)
    assert dash2.json()["open_critical_defects"] == 1


async def test_non_staff_cannot_toggle_visibility(
    client, seeded_org, seeded_defect_types, admin_headers, viewer_headers
):
    dt = str(seeded_defect_types["hotspot_multi"].id)
    did = await _make_defect(client, admin_headers, dt)
    # A customer-org admin is NOT platform staff → 403.
    r_admin = await client.post(
        f"/api/v1/defects/{did}/visibility",
        headers=admin_headers, json={"visible": False},
    )
    assert r_admin.status_code == 403
    r_viewer = await client.post(
        f"/api/v1/defects/{did}/visibility",
        headers=viewer_headers, json={"visible": False},
    )
    assert r_viewer.status_code == 403
