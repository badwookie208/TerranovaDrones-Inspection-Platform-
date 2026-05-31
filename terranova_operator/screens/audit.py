from __future__ import annotations

from terranova_operator.screens._placeholder import build_placeholder


def AuditScreen():
    return build_placeholder(
        "Audit",
        "Tail <site>/analysis/audit_log.jsonl with filters over event_type, "
        "domain, and severity (matching tnv.audit_log.read_events). "
        "Lands in PR #5 (chore(hmi): demote ps1 wizards, add audit screen).",
    )
