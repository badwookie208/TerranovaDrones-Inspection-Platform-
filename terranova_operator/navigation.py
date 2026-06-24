from __future__ import annotations

"""Navigation model for the operator main window.

A single source of truth for the five top-level screens, so the sidebar,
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
    NavEntry("sites", "Sites && Inspections"),
    NavEntry("wizard", "New Inspection"),
    NavEntry("dashboard", "Dashboard"),
    # Label matches the customer SaaS frontend's sidebar entry
    # (terranova/frontend/src/components/sidebar.tsx) so a drone tech
    # moving between products sees the same name for the same concept.
    NavEntry("audit", "Audit log"),
)
