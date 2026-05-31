from __future__ import annotations

from terranova_operator.screens._placeholder import build_placeholder


def DashboardScreen():
    return build_placeholder(
        "Dashboard",
        "Portfolio and per-customer view backed by tnv.dashboard's pure data "
        "functions, rendered as a sortable QTableView with HelioSight P0-P3 "
        "severity pills. Lands in PR #3 (feat(hmi): dashboard screen).",
    )
