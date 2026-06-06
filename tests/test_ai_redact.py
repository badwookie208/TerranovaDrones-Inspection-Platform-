"""Tests for tnv.ai.redact — PR α'' of the adaptive-assistant arc.

Q5 (allow-list per surface) coverage:
- Input is never mutated.
- Per-(surface, sensitivity_class) policies filter correctly:
  - customer_pdf_chat + public: full finding shape passes.
  - customer_pdf_chat + farmer_confidential: notes filtered;
    coordinates rounded to ~1m.
  - customer_pdf_chat + BCSI: aggressive redact (component_id,
    notes, coordinates all filtered).
  - customer_pdf_chat + CEII: tightest (only finding_id +
    defect_type + severity + timestamp).
  - customer_pdf_chat + pseudonymised: coordinates rounded to ~1km.
- Default policy (unknown surface/class pair) only allows
  per-record IDs through.
- Dotted-path allow-list (readings.delta_t_c) drills into nested
  dicts without exposing siblings.
- Non-dict records skipped silently.
"""
from __future__ import annotations

import copy

from tnv.ai.redact import get_policy, redact_for_egress


def _finding(**overrides) -> dict:
    base = {
        "finding_id": "f-001",
        "source": "customer_pdf",
        "component_id": "INV-03/STR-12/MOD-08",
        "component_type": "module",
        "defect_type": "bypass diode",
        "severity": "high",
        "confidence_tier": "rtk_cm",
        "readings": {
            "delta_t_c": -11.2,
            "rated_w": 550,
            "irradiance_w_m2": 920,
        },
        "coordinates": {"x": -102.589123456, "y": 32.105498765, "crs": "EPSG:4326"},
        "lat": 32.105498765,
        "lon": -102.589123456,
        "pixel_position": {"col": 1234, "row": 5678},
        "timestamp": "2026-06-06T12:00:00Z",
        "notes": "operator noticed string was hot — possible BCSI hint",
    }
    base.update(overrides)
    return base


def test_redact_does_not_mutate_input():
    findings = [_finding()]
    snapshot = copy.deepcopy(findings)
    redact_for_egress(findings, surface="customer_pdf_chat", sensitivity_class="BCSI")
    assert findings == snapshot


def test_public_class_passes_full_finding_shape():
    redacted = redact_for_egress(
        [_finding()], surface="customer_pdf_chat", sensitivity_class="public"
    )
    assert "component_id" in redacted[0]
    assert "notes" in redacted[0]
    assert "coordinates" in redacted[0]


def test_farmer_confidential_filters_notes():
    """Operator-typed notes may contain unintended BCSI content;
    allow-list keeps them out by default for cloud egress."""
    redacted = redact_for_egress(
        [_finding()], surface="customer_pdf_chat",
        sensitivity_class="farmer_confidential",
    )
    assert "notes" not in redacted[0]
    # But the technical finding data flows.
    assert "defect_type" in redacted[0]
    assert "readings" in redacted[0]


def test_farmer_confidential_rounds_coordinates_to_5dp():
    """5dp ≈ 1m precision — sufficient for O&M routing without
    enabling pinpoint re-identification."""
    redacted = redact_for_egress(
        [_finding()], surface="customer_pdf_chat",
        sensitivity_class="farmer_confidential",
    )
    coords = redacted[0]["coordinates"]
    assert coords["x"] == round(-102.589123456, 5)
    assert coords["y"] == round(32.105498765, 5)


def test_bcsi_filters_component_id_and_topology_fields():
    """Network topology (inverter / string / module ID) is BCSI under
    NERC CIP — does not go to third-party LLM."""
    redacted = redact_for_egress(
        [_finding()], surface="customer_pdf_chat", sensitivity_class="BCSI",
    )
    assert "component_id" not in redacted[0]
    assert "coordinates" not in redacted[0]
    assert "lat" not in redacted[0]
    assert "lon" not in redacted[0]
    assert "notes" not in redacted[0]
    # Defect itself + severity + timestamp survive.
    assert redacted[0]["defect_type"] == "bypass diode"
    assert redacted[0]["severity"] == "high"


def test_bcsi_passes_nested_dotted_readings_only():
    """readings.delta_t_c is permitted but rated_w / irradiance
    aren't — sibling fields filter to nothing."""
    redacted = redact_for_egress(
        [_finding()], surface="customer_pdf_chat", sensitivity_class="BCSI",
    )
    assert redacted[0]["readings"] == {"delta_t_c": -11.2}


def test_ceii_filters_to_minimum_shape():
    """CEII is the tightest class — only finding_id + defect_type +
    severity + timestamp survive."""
    redacted = redact_for_egress(
        [_finding()], surface="customer_pdf_chat", sensitivity_class="CEII",
    )
    assert set(redacted[0].keys()) == {"finding_id", "defect_type", "severity", "timestamp"}


def test_pseudonymised_rounds_coordinates_to_2dp():
    """2dp ≈ 1km grid — re-identification-resistant for academic /
    research surfaces."""
    redacted = redact_for_egress(
        [_finding()], surface="customer_pdf_chat",
        sensitivity_class="pseudonymised",
    )
    coords = redacted[0]["coordinates"]
    assert coords["x"] == round(-102.589123456, 2)
    assert coords["y"] == round(32.105498765, 2)


def test_default_policy_for_unknown_pair_passes_only_ids():
    """No specific policy for (unknown_surface, public) → default
    policy passes only id-like fields."""
    record = {"id": "X", "finding_id": "Y", "event_id": "Z",
              "secret": "leaked", "lat": 1.0}
    redacted = redact_for_egress(
        [record], surface="unknown_surface", sensitivity_class="public",
    )
    assert "secret" not in redacted[0]
    assert "lat" not in redacted[0]
    assert redacted[0]["id"] == "X"
    assert redacted[0]["finding_id"] == "Y"


def test_non_dict_records_skipped():
    """Resilience — the redactor never raises on garbage input."""
    redacted = redact_for_egress(
        [_finding(), "not a dict", None, 42],
        surface="customer_pdf_chat", sensitivity_class="public",
    )
    assert len(redacted) == 1


def test_output_key_order_matches_policy():
    """Deterministic JSON for prompt token accounting + audit log."""
    redacted = redact_for_egress(
        [_finding()], surface="customer_pdf_chat", sensitivity_class="CEII",
    )
    policy = get_policy("customer_pdf_chat", "CEII")
    # Output keys must appear in the order they're declared in the
    # policy's allowed_keys tuple.
    assert list(redacted[0].keys()) == [
        k for k in policy.allowed_keys if k in redacted[0]
    ]


# --------------------------------------------------------------------------- #
# customer_assistant surface — solar ClassifiedAnomaly shape (PR γ'')          #
# --------------------------------------------------------------------------- #


def _solar_anomaly(**overrides) -> dict:
    """Solar ClassifiedAnomaly.to_dict() shape (tnv.classify)."""
    base = {
        "id": "A-001",
        "lat": 32.105498765,
        "lon": -102.589123456,
        "delta_t_c": -11.2,
        "class_slug": "string_outage",
        "class_name": "String / combiner outage",
        "severity": "High",
        "confidence": 0.9,
        "recommended_action": "Inspect inverter INV-03 string STR-12 contactors.",
        "production_derate": 0.5,
        "address": "INV-03 / STR-12",
        "rgb_thumbnail": "data:image/png;base64,SECRET_RGB_BLOB",
        "thermal_thumbnail": "data:image/png;base64,SECRET_IR_BLOB",
        "kw_affected": 12.3,
        "annual_loss_usd": 524.71,
        "priority": "P1",
        "prior_run_match": {
            "prior_short_id": "acme-block-a-2025-05-18",
            "prior_anomaly_id": "P-1",
            "prior_severity": "Medium",
            "delta_direction": "worsening",
            "match_method": "address",
        },
    }
    base.update(overrides)
    return base


def test_customer_assistant_public_passes_full_anomaly_shape():
    redacted = redact_for_egress(
        [_solar_anomaly()], surface="customer_assistant", sensitivity_class="public",
    )
    # Everything in the public allow-list flows.
    for key in (
        "id", "lat", "lon", "delta_t_c", "class_slug", "class_name",
        "severity", "confidence", "recommended_action",
        "production_derate", "address", "kw_affected",
        "annual_loss_usd", "priority", "prior_run_match",
    ):
        assert key in redacted[0], f"key {key!r} should be allowed for public"
    # Thumbnails are still filtered (huge base64 blobs that bloat the
    # prompt for no marginal value).
    assert "rgb_thumbnail" not in redacted[0]
    assert "thermal_thumbnail" not in redacted[0]


def test_customer_assistant_farmer_confidential_filters_production_derate():
    """production_derate is an internal modelling input; customers
    don't see it. Thumbnails filtered by absence from the allow-list."""
    redacted = redact_for_egress(
        [_solar_anomaly()], surface="customer_assistant",
        sensitivity_class="farmer_confidential",
    )
    assert "production_derate" not in redacted[0]
    assert "rgb_thumbnail" not in redacted[0]
    assert "thermal_thumbnail" not in redacted[0]
    # Operational fields survive.
    assert redacted[0]["recommended_action"] == "Inspect inverter INV-03 string STR-12 contactors."
    assert redacted[0]["annual_loss_usd"] == 524.71


def test_customer_assistant_farmer_confidential_rounds_coords_to_5dp():
    redacted = redact_for_egress(
        [_solar_anomaly()], surface="customer_assistant",
        sensitivity_class="farmer_confidential",
    )
    assert redacted[0]["lat"] == round(32.105498765, 5)
    assert redacted[0]["lon"] == round(-102.589123456, 5)


def test_customer_assistant_farmer_confidential_passes_partial_prior_run_match():
    """Dotted allow-list keeps only delta_direction + prior_short_id
    inside prior_run_match — prior_anomaly_id / prior_severity /
    match_method (BCSI-adjacent internal identifiers) are filtered."""
    redacted = redact_for_egress(
        [_solar_anomaly()], surface="customer_assistant",
        sensitivity_class="farmer_confidential",
    )
    assert redacted[0]["prior_run_match"] == {
        "prior_short_id": "acme-block-a-2025-05-18",
        "delta_direction": "worsening",
    }


def test_customer_assistant_bcsi_filters_coords_and_address():
    """BCSI route ALREADY goes to UnavailableClient by routing, but
    the redact policy is belt-and-braces: even if the routing layer
    had a bug, no network topology data leaks."""
    redacted = redact_for_egress(
        [_solar_anomaly()], surface="customer_assistant", sensitivity_class="BCSI",
    )
    assert "lat" not in redacted[0]
    assert "lon" not in redacted[0]
    assert "address" not in redacted[0]
    assert "recommended_action" not in redacted[0]
    assert "prior_run_match" not in redacted[0]
    # Severity + priority + the loss figure survive (compliance signal).
    assert redacted[0]["severity"] == "High"
    assert redacted[0]["priority"] == "P1"
    assert redacted[0]["annual_loss_usd"] == 524.71


def test_customer_assistant_ceii_filters_loss_figure():
    """CEII is the tightest customer-side policy — even the loss
    number is off-limits (substation/methane loss figures are
    CEII-adjacent)."""
    redacted = redact_for_egress(
        [_solar_anomaly()], surface="customer_assistant", sensitivity_class="CEII",
    )
    assert set(redacted[0].keys()) == {"id", "class_name", "severity", "priority"}


def test_customer_assistant_pseudonymised_rounds_coords_to_2dp():
    redacted = redact_for_egress(
        [_solar_anomaly()], surface="customer_assistant",
        sensitivity_class="pseudonymised",
    )
    assert redacted[0]["lat"] == round(32.105498765, 2)
    assert redacted[0]["lon"] == round(-102.589123456, 2)
    # Address (re-identification field) is filtered.
    assert "address" not in redacted[0]


def test_customer_assistant_does_not_mutate_input():
    findings = [_solar_anomaly()]
    import copy
    snapshot = copy.deepcopy(findings)
    redact_for_egress(
        findings, surface="customer_assistant", sensitivity_class="BCSI",
    )
    assert findings == snapshot
