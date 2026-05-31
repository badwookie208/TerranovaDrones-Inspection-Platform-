from __future__ import annotations

from terranova_operator.screens._placeholder import build_placeholder


def SitesScreen():
    return build_placeholder(
        "Sites && Inspections",
        "Per-customer site list and per-site inspection history. "
        "Lands in PR #2 (feat(hmi): customers and sites screens).",
    )
