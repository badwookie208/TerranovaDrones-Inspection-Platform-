from __future__ import annotations

"""Navigation model for the operator main window.

A single source of truth for the top-level screens, so the sidebar,
the QStackedWidget, and the smoke test agree on the order and identity
of screens. Each entry pairs a stable string id (used in tests, audit
events, and future deep links) with the human-readable label that
appears in the sidebar.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class NavEntry:
    screen_id: str
    label: str


NAV_ENTRIES: tuple[NavEntry, ...] = (
    NavEntry("customers", "Customers"),
    # G7 D2 (locked 2026-06-27): Aircraft sits between Customers and
    # Sites — both Customers and Aircraft are operator-org-owned
    # setup resources (you set them up once and reuse across many
    # inspections), so they group at the top of the nav above the
    # inspection-flow entries (Sites + New Inspection).
    NavEntry("aircraft", "Aircraft"),
    # G8 β2b: Base stations sits beside Aircraft for the same reason D2 put
    # Aircraft here — both are operator-org-owned setup resources you configure
    # once and reuse across many inspections, so they group above the
    # inspection-flow entries (Sites + New Inspection).
    NavEntry("basestations", "Base stations"),
    NavEntry("sites", "Sites && Inspections"),
    NavEntry("wizard", "New Inspection"),
    NavEntry("dashboard", "Dashboard"),
    # Label matches the customer SaaS frontend's sidebar entry
    # (terranova/frontend/src/components/sidebar.tsx) so a drone tech
    # moving between products sees the same name for the same concept.
    NavEntry("audit", "Audit log"),
    # Last, and deliberately so: it is the only entry a new hire needs on
    # their first morning, and the only one an experienced operator never
    # needs again. Nothing in the running app pointed at the operator
    # documentation before this, so finding it required already knowing it
    # was there.
    NavEntry("learn", "Learn"),
)
