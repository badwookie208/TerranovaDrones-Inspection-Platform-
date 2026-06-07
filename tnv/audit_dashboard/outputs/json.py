"""JSON output writer.

Emits a stable top-level shape so downstream consumers (the AI
assistant tool surface from PR γ''.3, scripted compliance pipelines)
can parse without conditional handling. The shape is:

    {
        "query": {<filter args used>},
        "result_count": <int>,
        "events": [<event dict>, ...],
        "metadata": {
            "sites_walked": <int>,
            "sites_with_audit_log": <int>,
            "tenant_mismatch_skipped": <int>,
            "site_toml_missing": <int>,
            "site_toml_unreadable": <int>,
            "cross_tenant": <bool>,
            "tenant": <str | null>
        }
    }

The ``query`` block records what the operator asked for; ``metadata``
records what the walker saw. Both are present even when
``result_count == 0`` so a "no matches" query still produces a
machine-parseable result.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import TextIO

from tnv.audit_dashboard.walker import WalkMetadata


def write_json(
    *,
    events: list[dict],
    query: dict,
    metadata: WalkMetadata,
    cross_tenant: bool,
    tenant: str | None,
    out: Path | None = None,
) -> None:
    """Serialise the query result to JSON.

    Parameters
    ----------
    events:
        Filtered events from :func:`tnv.audit_dashboard.query.run_query`.
    query:
        Dict of the filter args (post-coercion to JSON-serialisable
        types — ``since`` should already be an ISO string).
    metadata:
        Walker counters.
    cross_tenant, tenant:
        Echoed into the ``metadata`` block so the output is
        self-describing.
    out:
        File path; ``None`` writes to ``sys.stdout``.
    """
    payload = {
        "query": dict(query),
        "result_count": len(events),
        "events": list(events),
        "metadata": {
            "sites_walked": metadata.sites_walked,
            "sites_with_audit_log": metadata.sites_with_audit_log,
            "tenant_mismatch_skipped": metadata.tenant_mismatch_skipped,
            "site_toml_missing": metadata.site_toml_missing,
            "site_toml_unreadable": metadata.site_toml_unreadable,
            "cross_tenant": cross_tenant,
            "tenant": tenant,
        },
    }

    if out is None:
        _dump(payload, sys.stdout)
        return

    out_path = Path(out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        _dump(payload, f)


def _dump(payload: dict, stream: TextIO) -> None:
    json.dump(payload, stream, indent=2, default=str)
    stream.write("\n")
