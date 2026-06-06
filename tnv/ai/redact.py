"""Allow-list redaction before LLM egress (PR α'' of the adaptive-
assistant arc).

Q5 of the memo chose **allow-list per surface** over deny-list:
each helper declares exactly which JSON keys go to the LLM; every
other key is filtered before the call.

The five-class sensitivity vocabulary from :mod:`tnv.delivery.ship`
drives the policy: ``BCSI`` / ``CEII`` surfaces redact aggressively
(asset identifiers, network topology, vendor part numbers);
``farmer_confidential`` redacts customer-personally-identifiable
fields but keeps technical defect data; ``public`` is unredacted.
``pseudonymised`` blocks re-identification fields (lat/lon
precision, exact addresses).

The redaction layer is one of two gates protecting against leaks
to a cloud LLM — the other is the classifier-driven backend
routing (cloud-allowed classes route to :class:`ClaudeAPIClient`;
the others route to :class:`UnavailableClient`). A bug in this
module + a bug in the router both have to fire for classified data
to reach the cloud; the audit-emit captures what was actually sent
either way.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Iterable


@dataclass(frozen=True)
class RedactionPolicy:
    """Per-surface allow-list of JSON keys that go to the LLM.

    Attributes
    ----------
    surface
        Surface identifier (matches the :data:`tnv.ai.prompts.
        KNOWN_SURFACES` keys).
    allowed_keys
        Tuple of dotted-path strings (e.g. ``"finding_id"``,
        ``"readings.delta_t_c"``). When a record is filtered, only
        keys whose dotted path matches an allowed prefix survive.
    coordinate_precision_dp
        Decimal places lat/lon are rounded to before egress. ``5``
        ≈ 1m precision (defensible for most solar O&M routing
        without enabling pinpoint re-identification); ``2`` for
        ``pseudonymised`` where 1km grid resolution is the target.
        ``None`` = no rounding.
    """

    surface: str
    allowed_keys: tuple[str, ...]
    coordinate_precision_dp: int | None = None
    coordinate_keys: tuple[str, ...] = field(
        default_factory=lambda: ("lat", "lon", "x", "y")
    )


#: Per-(surface, sensitivity_class) allow-lists. PR #67's
#: customer_pdf_chat allowed-list mirrors what its system prompt
#: documented as the finding shape — minus any free-text /
#: identifying field that wasn't already in the prompt.
_POLICIES: dict[tuple[str, str], RedactionPolicy] = {
    ("customer_pdf_chat", "public"): RedactionPolicy(
        surface="customer_pdf_chat",
        allowed_keys=(
            "finding_id", "source", "component_id", "component_type",
            "defect_type", "severity", "confidence_tier", "readings",
            "coordinates", "pixel_position", "timestamp", "notes",
        ),
    ),
    ("customer_pdf_chat", "farmer_confidential"): RedactionPolicy(
        surface="customer_pdf_chat",
        allowed_keys=(
            "finding_id", "source", "component_id", "component_type",
            "defect_type", "severity", "confidence_tier", "readings",
            "coordinates", "pixel_position", "timestamp",
        ),
        # `notes` filtered — operator may have typed BCSI-relevant
        # context into the free-text field; allow-list keeps it out.
        coordinate_precision_dp=5,  # ~1m precision.
    ),
    ("customer_pdf_chat", "BCSI"): RedactionPolicy(
        surface="customer_pdf_chat",
        allowed_keys=(
            "finding_id", "defect_type", "severity", "confidence_tier",
            "readings.delta_t_c", "timestamp",
        ),
        # Inverter / string / module identifiers ARE network-topology
        # adjacent under NERC CIP — they don't go to a third-party LLM.
        coordinate_precision_dp=None,
    ),
    ("customer_pdf_chat", "CEII"): RedactionPolicy(
        surface="customer_pdf_chat",
        allowed_keys=(
            "finding_id", "defect_type", "severity", "timestamp",
        ),
        coordinate_precision_dp=None,
    ),
    ("customer_pdf_chat", "pseudonymised"): RedactionPolicy(
        surface="customer_pdf_chat",
        allowed_keys=(
            "finding_id", "source", "component_type", "defect_type",
            "severity", "confidence_tier", "readings.delta_t_c",
            "coordinates", "timestamp",
        ),
        coordinate_precision_dp=2,  # ~1km — re-identification-resistant.
    ),

    # ---------------------------------------------------------------------
    # customer_assistant surface (PR γ'' of the adaptive-assistant arc)
    # ---------------------------------------------------------------------
    # The customer-portal assistant operates on solar ClassifiedAnomaly
    # records (tnv.classify shape: id / lat / lon / class_slug /
    # class_name / severity / confidence / delta_t_c / kw_affected /
    # annual_loss_usd / priority / address / etc.).
    #
    # Customer surfaces by-construction do not see BCSI / CEII content —
    # the backend router (tnv.ai.get_client_for) sends those to
    # UnavailableClient — but allow-list policies still exist for them
    # so the routing-bug + redact-bug "both have to fire" defence-in-
    # depth is real.

    ("customer_assistant", "public"): RedactionPolicy(
        surface="customer_assistant",
        allowed_keys=(
            "id", "lat", "lon", "delta_t_c",
            "class_slug", "class_name", "severity", "confidence",
            "recommended_action", "production_derate",
            "address", "kw_affected", "annual_loss_usd", "priority",
            "prior_run_match",
        ),
    ),
    ("customer_assistant", "farmer_confidential"): RedactionPolicy(
        surface="customer_assistant",
        allowed_keys=(
            "id", "lat", "lon", "delta_t_c",
            "class_slug", "class_name", "severity", "confidence",
            "recommended_action",
            "address", "kw_affected", "annual_loss_usd", "priority",
            "prior_run_match.delta_direction", "prior_run_match.prior_short_id",
        ),
        # production_derate filtered — internal modelling input, not
        # customer-facing. Thumbnails (rgb_thumbnail / thermal_thumbnail)
        # filtered by absence from the allow-list — they're base64 data
        # URIs that bloat the prompt for no marginal value.
        coordinate_precision_dp=5,  # ~1m precision.
    ),
    ("customer_assistant", "BCSI"): RedactionPolicy(
        surface="customer_assistant",
        allowed_keys=(
            "id", "class_name", "severity", "priority",
            "delta_t_c", "annual_loss_usd",
        ),
        # No coords, no address — network topology under NERC CIP must
        # not reach a third-party LLM. The router gates the call to
        # UnavailableClient already; this is belt-and-braces.
        coordinate_precision_dp=None,
    ),
    ("customer_assistant", "CEII"): RedactionPolicy(
        surface="customer_assistant",
        allowed_keys=(
            "id", "class_name", "severity", "priority",
        ),
        # Tightest customer-side policy: even the loss number is off-
        # limits (substation/methane loss figures are CEII-adjacent).
        coordinate_precision_dp=None,
    ),
    ("customer_assistant", "pseudonymised"): RedactionPolicy(
        surface="customer_assistant",
        allowed_keys=(
            "id", "lat", "lon", "delta_t_c",
            "class_slug", "class_name", "severity",
            "priority", "kw_affected",
        ),
        # Address filtered (re-identification field); thumbnails
        # filtered; production_derate filtered. Coords rounded to 1km.
        coordinate_precision_dp=2,
    ),
}


#: Default policy applied when a (surface, sensitivity_class) pair
#: has no specific policy. Conservative: nothing leaves except a
#: per-record identifier. Caller adds a specific policy when the
#: surface lands.
_DEFAULT_POLICY = RedactionPolicy(
    surface="_default",
    allowed_keys=("id", "finding_id", "event_id"),
)


def get_policy(surface: str, sensitivity_class: str) -> RedactionPolicy:
    """Look up the policy for a given surface + sensitivity class.

    Falls back to a conservative default that only allows
    per-record identifiers through. Callers can ship a new policy
    by extending :data:`_POLICIES`.
    """
    return _POLICIES.get((surface, sensitivity_class), _DEFAULT_POLICY)


def redact_for_egress(
    records: Iterable[dict],
    *,
    surface: str,
    sensitivity_class: str,
) -> list[dict]:
    """Return a NEW list of NEW dicts containing only the allow-listed
    fields per the (surface, sensitivity_class) policy.

    Input is never mutated. Coordinates are rounded per the policy's
    ``coordinate_precision_dp`` when set. Nested dotted-key allow-
    listing is supported: ``"readings.delta_t_c"`` permits the
    ``delta_t_c`` field inside the ``readings`` sub-dict while
    filtering everything else under ``readings``.

    The output dict shape is canonical — keys appear in the order
    they're declared in the policy's ``allowed_keys`` tuple — so
    callers get a deterministic JSON payload for prompt token
    accounting + audit-log emission.
    """
    policy = get_policy(surface, sensitivity_class)
    out: list[dict] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        filtered = _filter_record(record, policy.allowed_keys)
        if policy.coordinate_precision_dp is not None:
            _round_coordinates(filtered, policy)
        out.append(filtered)
    return out


def _filter_record(record: dict, allowed: tuple[str, ...]) -> dict:
    """Build a new dict containing only the allow-listed keys.

    Dotted keys (``"readings.delta_t_c"``) drill into nested dicts.
    Bare keys (``"finding_id"``) pass the value through unchanged
    when present, are skipped when absent. Order in the output
    matches the order in *allowed*.
    """
    out: dict = {}
    for path in allowed:
        if "." not in path:
            if path in record:
                out[path] = record[path]
            continue
        head, _, rest = path.partition(".")
        nested = record.get(head)
        if not isinstance(nested, dict):
            continue
        if head not in out:
            out[head] = {}
        sub = out[head]
        if not isinstance(sub, dict):  # pragma: no cover — policy mis-config
            continue
        nested_filtered = _filter_record(nested, (rest,))
        sub.update(nested_filtered)
    # Drop empty nested dicts that the filter produced (e.g.
    # `readings.delta_t_c` permitted but the input had no
    # `delta_t_c`) so the JSON payload is clean.
    for key in list(out.keys()):
        value = out[key]
        if isinstance(value, dict) and not value:
            del out[key]
    return out


def _round_coordinates(record: dict, policy: RedactionPolicy) -> None:
    """In-place: round any coordinate fields the policy lists to
    the policy's decimal-place precision.

    Walks the top-level keys + a ``coordinates`` sub-dict (matches
    PR #67's customer-PDF finding shape: top-level ``lat`` /
    ``lon`` or nested ``coordinates: {x, y}``).
    """
    dp = policy.coordinate_precision_dp
    if dp is None:
        return
    for key in policy.coordinate_keys:
        if key in record:
            record[key] = _round_to_dp(record[key], dp)
    coords = record.get("coordinates")
    if isinstance(coords, dict):
        for key in policy.coordinate_keys:
            if key in coords:
                coords[key] = _round_to_dp(coords[key], dp)


def _round_to_dp(value, dp: int):
    """Round numeric *value* to *dp* decimal places. Non-numeric or
    NaN/inf returns unchanged so the policy never silently corrupts
    a field it can't safely transform."""
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return value
    if math.isnan(numeric) or math.isinf(numeric):
        return value
    return round(numeric, dp)
