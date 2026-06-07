"""Saved-query TOML loader (PR β of the audit-log dashboard arc).

Queries persist as TOML tables in two locations:

* ``<repo_root>/config/audit_queries.toml`` — platform-level
  baseline (the compliance queries every customer benefits from:
  IEC validity sweeps, pre-flight gate fires, recent warnings).
* ``<repo_root>/customers/<slug>/audit_queries.toml`` — customer-
  specific queries layered on top.

**Collision policy** (resolved 2026-06-07 via AskUserQuestion):
customer-level shadows platform-level (most-specific wins) +
``logger.warning`` records the shadow. Matches
``tnv.detect._resolve_calibration_sources``'s precedence pattern +
the platform's general "site overrides global" convention.

The ``details`` field is forward-compat for PR γ's nested-field
filters; PR β's ``run`` subcommand passes it through but the engine
ignores it until PR γ wires it through ``query.run_query``.
"""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SavedQuery:
    """One named query loaded from a TOML config file.

    Field semantics mirror the ``run_query`` engine's keyword args
    plus a ``name`` / ``description`` pair for the ``list-queries``
    catalog display.
    """

    name: str
    description: str = ""
    event_type: str | None = None
    domain: str | None = None
    severity_min: str | None = None
    since: str | None = None
    details: dict[str, str] = field(default_factory=dict)
    source: str = ""  # "platform" or "customer:<slug>"; populated by the loader


def load_queries(
    repo_root: Path,
    *,
    customer_slug: str | None = None,
) -> dict[str, SavedQuery]:
    """Load the saved-query catalog.

    Walks platform-level first, then the customer-level overlay (when
    ``customer_slug`` is set). On name collision the customer entry
    wins + a warning is logged.

    Returns ``{}`` when neither file exists. Malformed TOML logs a
    warning + the file is skipped (the other location still loads).
    """
    catalog: dict[str, SavedQuery] = {}

    platform_path = Path(repo_root) / "config" / "audit_queries.toml"
    for name, query in _load_toml(platform_path, source="platform").items():
        catalog[name] = query

    if customer_slug:
        customer_path = (
            Path(repo_root) / "customers" / customer_slug
            / "audit_queries.toml"
        )
        for name, query in _load_toml(
            customer_path, source=f"customer:{customer_slug}",
        ).items():
            if name in catalog:
                logger.warning(
                    "audit_dashboard.saved_queries: %r shadowed by "
                    "%s (was %s)",
                    name, query.source, catalog[name].source,
                )
            catalog[name] = query

    return catalog


def _load_toml(path: Path, *, source: str) -> dict[str, SavedQuery]:
    """Read one TOML file into ``{name: SavedQuery}``.

    Missing file → ``{}``. Malformed TOML → log + return ``{}``.
    Schema layout:

    .. code-block:: toml

        [queries.iec-validity-sweep]
        description = "..."
        event_type = "calibration.iec_validity_warning"
        domain = "solar"
        severity_min = "warning"
        since = "2026-01-01"

        [queries.iec-validity-sweep.details]
        # PR γ — ignored in PR β
        field = "emissivity"

    The top-level ``[queries]`` table is required; entries outside
    it (e.g. a stray top-level key) are ignored with a warning.
    """
    if not path.is_file():
        return {}

    try:
        with open(path, "rb") as f:
            doc = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.warning(
            "audit_dashboard.saved_queries: could not read %s: %s",
            path, exc,
        )
        return {}

    queries_block = doc.get("queries")
    if not isinstance(queries_block, dict):
        return {}

    out: dict[str, SavedQuery] = {}
    for name, raw in queries_block.items():
        if not isinstance(raw, dict):
            logger.warning(
                "audit_dashboard.saved_queries: %r in %s is not a "
                "table; skipping", name, path,
            )
            continue
        out[name] = _build_saved_query(name, raw, source=source)
    return out


def _build_saved_query(
    name: str, raw: dict[str, Any], *, source: str,
) -> SavedQuery:
    """Project a TOML sub-table into a :class:`SavedQuery`.

    Unknown / extra keys are ignored (forward-compat for any future
    field additions). Type-mismatched values are coerced via
    ``str(...)`` so a hand-edited config with ``severity_min = 42``
    doesn't crash the loader; the engine's filter logic will reject
    the bogus value at run time with a clearer error.
    """
    details_raw = raw.get("details")
    details: dict[str, str] = {}
    if isinstance(details_raw, dict):
        for k, v in details_raw.items():
            details[str(k)] = str(v)

    return SavedQuery(
        name=name,
        description=str(raw.get("description", "")),
        event_type=_optional_str(raw.get("event_type")),
        domain=_optional_str(raw.get("domain")),
        severity_min=_optional_str(raw.get("severity_min")),
        since=_optional_str(raw.get("since")),
        details=details,
        source=source,
    )


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None
