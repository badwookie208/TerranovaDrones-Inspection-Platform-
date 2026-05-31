from __future__ import annotations

from terranova_operator.screens._placeholder import build_placeholder


def WizardScreen():
    return build_placeholder(
        "New Inspection",
        "Linear wizard: pick site -> vertical -> ingest -> validate -> process "
        "-> review punchlist -> deliver. Runs tnv/ orchestrators on QThread "
        "workers. Lands in PR #4 (feat(hmi): inspection wizard).",
    )
