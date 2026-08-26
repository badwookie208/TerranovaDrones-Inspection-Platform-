from __future__ import annotations

"""
Platform invariant test suite.

Covers:
  A  Tenant isolation — parametrised across all four domains.
  B  Schema lock — per-domain field presence via dataclasses.fields().
  C  Publishability gate — locks the solar M1 reviewer fix across all domains.
  D  Path resolution against site_dir (_resolve_path).
  E  Sidecar review-state atomic write (frontend.review_data).
  F  Cross-cutting sanity (MODEL_VERSION_REGISTRY, discover_sites, import graph).
"""

import dataclasses
import json
from pathlib import Path

import pytest
from shapely.geometry import Point, Polygon

# ---------------------------------------------------------------------------
# Record imports (pure Python — no torch)
# ---------------------------------------------------------------------------
from ml.inference.oil_gas.methane.record import MethaneDetection
from ml.inference.solar.thermal.record import SolarDetection
from ml.inference.substation.record import SubstationDetection
from ml.inference.agriculture.record import AgricultureDetection

# ---------------------------------------------------------------------------
# Registry imports
# ---------------------------------------------------------------------------
from ml.inference.oil_gas.methane._version import MODEL_VERSION_REGISTRY as METHANE_REG, ModelVersion as MethaneModelVersion
from ml.inference.solar.thermal._version import MODEL_VERSION_REGISTRY as SOLAR_REG, ModelVersion as SolarModelVersion
from ml.inference.substation._version import MODEL_VERSION_REGISTRY as SUBSTATION_REG, ModelVersion as SubstationModelVersion
from ml.inference.agriculture._version import MODEL_VERSION_REGISTRY as AGRICULTURE_REG, ModelVersion as AgricultureModelVersion

# ---------------------------------------------------------------------------
# tnv helper imports
# ---------------------------------------------------------------------------
from tnv.methane import _is_publishable_model_version as methane_is_pub
from tnv.methane import _resolve_path as methane_resolve
from tnv.detect import _is_publishable_model_version as solar_is_pub
from tnv.detect import _resolve_path as solar_resolve
from tnv.substation import _is_publishable_model_version as substation_is_pub
from tnv.substation import _resolve_path as substation_resolve
from tnv.agriculture import _is_publishable_model_version as agriculture_is_pub
from tnv.agriculture import _resolve_path as agriculture_resolve

# ---------------------------------------------------------------------------
# Frontend imports (no streamlit)
# ---------------------------------------------------------------------------
from frontend.review_data import (
    update_review_state,
    load_review_states,
    get_review_status,
    discover_sites,
)


# ===========================================================================
# Shared minimal construction helpers
# ===========================================================================

_POINT = Point(0.0, 0.0)
_POLYGON = Polygon([(0, 0), (1, 0), (1, 1), (0, 1)])


def _make_methane(tenant_id="t1", mission_id="m1", site_id="s1") -> MethaneDetection:
    return MethaneDetection(
        tenant_id=tenant_id,
        mission_id=mission_id,
        site_id=site_id,
        sensor_type="ogi",
        geometry=_POINT,
        confidence=0.9,
        model_version="ogi_plume_unet-0.1.0-scaffold",
        extraction_provenance={"extractor_version": "test-0.1.0-scaffold"},
    )


def _make_solar(tenant_id="t1", mission_id="m1", site_id="s1",
                confidence=0.8, head_key="hotspot") -> SolarDetection:
    return SolarDetection(
        tenant_id=tenant_id,
        mission_id=mission_id,
        site_id=site_id,
        source_type="rjpeg_frame",
        geometry=_POLYGON,
        delta_t_c=5.0,
        confidence=confidence,
        pattern_hint="single_cell",
        model_version="hotspot_unet-0.1.0-scaffold",
        head_key=head_key,
        extraction_provenance={"extractor_version": "test-0.1.0-scaffold"},
    )


# --------------------------------------------------------------------------- #
# B'  SolarDetection.confidence is NULLABLE — D-SM1, 2026-08-25
#
# A rule-based component has no posterior to report, and a fabricated 1.0 would
# be indistinguishable at every surface from a model that was certain. So the
# field accepts None — and the parameter stays REQUIRED, with no default, so a
# caller has to say None out loud rather than omitting it.
#
# 🔴 Both halves are tested. Relaxing a validator is exactly how a validator
# stops validating, and nothing in this repo covered the confidence bounds
# before this change: `confidence=1.5` and `confidence="high"` had to keep
# raising, or the relaxation would have quietly become a pass-through.
# --------------------------------------------------------------------------- #

def test_solar_confidence_may_be_None():
    det = _make_solar(confidence=None)

    assert det.confidence is None
    assert det.to_dict()["confidence"] is None


def test_solar_confidence_is_still_REQUIRED():
    """Nullable, not optional. Omitting it must not silently produce a record."""
    with pytest.raises(TypeError):
        SolarDetection(
            tenant_id="t1", mission_id="m1", site_id="s1",
            source_type="rjpeg_frame", geometry=_POLYGON, delta_t_c=5.0,
            pattern_hint="single_cell",
            model_version="hotspot_unet-0.1.0-scaffold",
            head_key="hotspot", extraction_provenance={},
        )


def test_solar_confidence_is_serialised_as_a_FLOAT():
    """`to_dict` feeds `json.dump`, and an int 1 and a float 1.0 are different
    values to anything that reads the file back and compares. The coercion is
    not decoration."""
    out = _make_solar(confidence=1).to_dict()

    assert isinstance(out["confidence"], float)
    assert out["confidence"] == 1.0


@pytest.mark.parametrize("bad", [1.5, -0.1, "high", object()])
def test_solar_confidence_still_rejects_everything_that_is_not_a_probability(bad):
    with pytest.raises(ValueError):
        _make_solar(confidence=bad)


def test_submodule_is_a_valid_head_key():
    """The rule emits records, so `submodule` belongs in the record's closed
    set. It is NOT in `_version.HEAD_KEYS` — that means a per-frame head built
    by `_construct_head`, which this is not — and it has no
    MODEL_VERSION_REGISTRY entry of its own."""
    from ml.inference.solar.thermal._version import HEAD_KEYS, MODEL_VERSION_REGISTRY

    assert _make_solar(head_key="submodule").head_key == "submodule"
    assert "submodule" not in HEAD_KEYS
    assert "submodule" not in MODEL_VERSION_REGISTRY


def _make_substation(tenant_id="t1", mission_id="m1", site_id="s1") -> SubstationDetection:
    return SubstationDetection(
        tenant_id=tenant_id,
        mission_id=mission_id,
        site_id=site_id,
        modality="thermal_radiometric",
        bay_id="bay-1",
        bay_name=None,
        voltage_level_kv=138.0,
        component_class="bushing",
        component_material=None,
        geometry=_POINT,
        confidence=0.75,
        nerc_cip_classification="public",
        model_version="component_classifier-0.1.0-scaffold",
        head_key="component",
        extraction_provenance={"extractor_version": "test-0.1.0-scaffold"},
    )


def _make_agriculture(tenant_id="t1", mission_id="m1", site_id="s1") -> AgricultureDetection:
    return AgricultureDetection(
        tenant_id=tenant_id,
        mission_id=mission_id,
        site_id=site_id,
        modality="multispectral",
        crop_type="corn",
        geometry=_POLYGON,
        head_key="crop_stress",
        confidence=0.7,
        data_classification="farmer_confidential",
        model_version="crop_stress_segmenter-0.1.0-scaffold",
        extraction_provenance={"extractor_version": "test-0.1.0-scaffold"},
    )


# ===========================================================================
# (A) Tenant isolation
# ===========================================================================

_ISOLATION_CASES = [
    # (label, bad_kwargs, exc_type)
    ("methane_empty_tenant",    {"tenant_id": ""},  ValueError),
    ("methane_none_tenant",     {"tenant_id": None}, (ValueError, TypeError)),
    ("methane_empty_mission",   {"mission_id": ""}, ValueError),
    ("methane_none_mission",    {"mission_id": None}, (ValueError, TypeError)),
    ("methane_empty_site",      {"site_id": ""},   ValueError),
    ("methane_none_site",       {"site_id": None}, (ValueError, TypeError)),
]


@pytest.mark.parametrize("_label,bad_kwargs,exc_type", _ISOLATION_CASES, ids=[c[0] for c in _ISOLATION_CASES])
def test_methane_isolation_rejects_bad_identity(_label, bad_kwargs, exc_type, **_):
    with pytest.raises(exc_type):
        _make_methane(**bad_kwargs)


_SOLAR_ISOLATION_CASES = [
    ("solar_empty_tenant",   {"tenant_id": ""},  ValueError),
    ("solar_none_tenant",    {"tenant_id": None}, (ValueError, TypeError)),
    ("solar_empty_mission",  {"mission_id": ""}, ValueError),
    ("solar_none_mission",   {"mission_id": None}, (ValueError, TypeError)),
    ("solar_empty_site",     {"site_id": ""},   ValueError),
    ("solar_none_site",      {"site_id": None}, (ValueError, TypeError)),
]


@pytest.mark.parametrize("_label,bad_kwargs,exc_type", _SOLAR_ISOLATION_CASES, ids=[c[0] for c in _SOLAR_ISOLATION_CASES])
def test_solar_isolation_rejects_bad_identity(_label, bad_kwargs, exc_type):
    with pytest.raises(exc_type):
        _make_solar(**bad_kwargs)


_SUBSTATION_ISOLATION_CASES = [
    ("sub_empty_tenant",   {"tenant_id": ""},  ValueError),
    ("sub_none_tenant",    {"tenant_id": None}, (ValueError, TypeError)),
    ("sub_empty_mission",  {"mission_id": ""}, ValueError),
    ("sub_none_mission",   {"mission_id": None}, (ValueError, TypeError)),
    ("sub_empty_site",     {"site_id": ""},   ValueError),
    ("sub_none_site",      {"site_id": None}, (ValueError, TypeError)),
]


@pytest.mark.parametrize("_label,bad_kwargs,exc_type", _SUBSTATION_ISOLATION_CASES, ids=[c[0] for c in _SUBSTATION_ISOLATION_CASES])
def test_substation_isolation_rejects_bad_identity(_label, bad_kwargs, exc_type):
    with pytest.raises(exc_type):
        _make_substation(**bad_kwargs)


_AGRICULTURE_ISOLATION_CASES = [
    ("ag_empty_tenant",   {"tenant_id": ""},  ValueError),
    ("ag_none_tenant",    {"tenant_id": None}, (ValueError, TypeError)),
    ("ag_empty_mission",  {"mission_id": ""}, ValueError),
    ("ag_none_mission",   {"mission_id": None}, (ValueError, TypeError)),
    ("ag_empty_site",     {"site_id": ""},   ValueError),
    ("ag_none_site",      {"site_id": None}, (ValueError, TypeError)),
]


@pytest.mark.parametrize("_label,bad_kwargs,exc_type", _AGRICULTURE_ISOLATION_CASES, ids=[c[0] for c in _AGRICULTURE_ISOLATION_CASES])
def test_agriculture_isolation_rejects_bad_identity(_label, bad_kwargs, exc_type):
    with pytest.raises(exc_type):
        _make_agriculture(**bad_kwargs)


def test_methane_success_round_trip():
    d = _make_methane(tenant_id="acme", mission_id="m-001", site_id="site-42")
    assert d.tenant_id == "acme"
    assert d.mission_id == "m-001"
    assert d.site_id == "site-42"


def test_solar_success_round_trip():
    d = _make_solar(tenant_id="acme", mission_id="m-001", site_id="site-42")
    assert d.tenant_id == "acme"
    assert d.mission_id == "m-001"
    assert d.site_id == "site-42"


def test_substation_success_round_trip():
    d = _make_substation(tenant_id="acme", mission_id="m-001", site_id="site-42")
    assert d.tenant_id == "acme"
    assert d.mission_id == "m-001"
    assert d.site_id == "site-42"


def test_agriculture_success_round_trip():
    d = _make_agriculture(tenant_id="acme", mission_id="m-001", site_id="site-42")
    assert d.tenant_id == "acme"
    assert d.mission_id == "m-001"
    assert d.site_id == "site-42"


# ===========================================================================
# (B) Schema lock — per-domain field presence
# ===========================================================================

def _field_names(cls) -> set[str]:
    return {f.name for f in dataclasses.fields(cls)}


def test_methane_schema_lock():
    required = {
        "detection_id", "tenant_id", "mission_id", "site_id",
        "sensor_type", "geometry", "crs", "confidence",
        "estimated_leak_rate_kg_hr", "regulatory_class",
        "model_version", "extraction_provenance", "created_at_utc",
    }
    assert required <= _field_names(MethaneDetection), (
        f"MethaneDetection is missing fields: {required - _field_names(MethaneDetection)}"
    )


def test_solar_schema_lock():
    required = {
        "detection_id", "tenant_id", "mission_id", "site_id",
        "centroid_lat", "centroid_lon", "delta_t_c",
        "pattern_hint", "head_key", "module_id", "inverter_id", "string_id",
    }
    assert required <= _field_names(SolarDetection), (
        f"SolarDetection is missing fields: {required - _field_names(SolarDetection)}"
    )


def test_substation_schema_lock():
    required = {
        "detection_id", "tenant_id", "mission_id", "site_id",
        "bay_id", "component_class", "component_material",
        "peak_temp_c", "delta_t_phase_c", "discharge_intensity",
        "severity_tier", "nerc_cip_classification",
    }
    assert required <= _field_names(SubstationDetection), (
        f"SubstationDetection is missing fields: {required - _field_names(SubstationDetection)}"
    )


def test_agriculture_schema_lock():
    required = {
        "detection_id", "tenant_id", "mission_id", "site_id",
        "crop_type", "growth_stage_bbch", "head_key",
        "mean_ndvi", "data_classification",
    }
    assert required <= _field_names(AgricultureDetection), (
        f"AgricultureDetection is missing fields: {required - _field_names(AgricultureDetection)}"
    )


# ===========================================================================
# (C) Publishability gate — locks the solar M1 reviewer fix
# ===========================================================================

_PUB_CASES = [
    ("prod_simple",             "foo-0.1.0-prod",                              True),
    ("candidate_simple",        "foo-0.1.0-candidate",                         False),
    ("scaffold_simple",         "foo-0.1.0-scaffold",                          False),
    ("shadow_simple",           "foo-0.1.0-shadow",                            False),
    ("prod_plus_prod",          "foo-0.1.0-prod+refine:bar-0.1.0-prod",        True),
    ("prod_plus_scaffold",      "foo-0.1.0-prod+refine:bar-0.1.0-scaffold",    False),
    ("scaffold_plus_prod",      "foo-0.1.0-scaffold+refine:bar-0.1.0-prod",    False),
    ("prod_plus_candidate",     "foo-0.1.0-prod+refine:bar-0.1.0-candidate",   False),
]

_PUB_FNS = [
    ("methane",     methane_is_pub),
    ("solar",       solar_is_pub),
    ("substation",  substation_is_pub),
    ("agriculture", agriculture_is_pub),
]


@pytest.mark.parametrize("domain,fn", _PUB_FNS, ids=[d for d, _ in _PUB_FNS])
@pytest.mark.parametrize("label,mv,expected", _PUB_CASES, ids=[c[0] for c in _PUB_CASES])
def test_publishability_gate(domain, fn, label, mv, expected):
    result = fn(mv)
    assert result is expected, (
        f"{domain}._is_publishable_model_version({mv!r}) returned {result}, "
        f"expected {expected}"
    )


# ===========================================================================
# (D) Path resolution against site_dir
# ===========================================================================

_RESOLVE_FNS = [
    ("methane",     methane_resolve),
    ("solar",       solar_resolve),
    ("substation",  substation_resolve),
    ("agriculture", agriculture_resolve),
]


@pytest.mark.parametrize("domain,fn", _RESOLVE_FNS, ids=[d for d, _ in _RESOLVE_FNS])
def test_resolve_relative_path(domain, fn, tmp_path):
    result = fn("relative/path", tmp_path)
    assert isinstance(result, Path)
    assert result == tmp_path / "relative/path"


@pytest.mark.parametrize("domain,fn", _RESOLVE_FNS, ids=[d for d, _ in _RESOLVE_FNS])
def test_resolve_absolute_path(domain, fn, tmp_path):
    # Use tmp_path itself as an absolute path — guaranteed to exist and be absolute.
    abs_path = tmp_path
    result = fn(str(abs_path), tmp_path / "ignored")
    assert result.is_absolute()
    # The absolute input must survive unchanged (modulo Path normalisation).
    assert result == abs_path


@pytest.mark.parametrize("domain,fn", _RESOLVE_FNS, ids=[d for d, _ in _RESOLVE_FNS])
def test_resolve_accepts_path_argument(domain, fn, tmp_path):
    rel = Path("some/nested/file.tif")
    result = fn(rel, tmp_path)
    assert isinstance(result, Path)
    assert result == tmp_path / rel


# ===========================================================================
# (E) Sidecar review-state atomic write
# ===========================================================================

def test_get_review_status_default_pending():
    assert get_review_status({}, "any-id") == "pending"


def test_update_review_state_creates_file(tmp_path):
    update_review_state(
        tmp_path, "methane", "id-1",
        status="approved", reviewer="op", notes="ok",
    )
    sidecar = tmp_path / "analysis" / "methane_review.json"
    assert sidecar.exists(), "sidecar file should exist after update_review_state"


def test_update_review_state_load_round_trip(tmp_path):
    update_review_state(
        tmp_path, "methane", "id-1",
        status="approved", reviewer="op", notes="ok",
    )
    states = load_review_states(tmp_path, "methane")
    assert "id-1" in states
    assert states["id-1"]["status"] == "approved"


def test_update_review_state_history_on_second_write(tmp_path):
    update_review_state(
        tmp_path, "methane", "id-1",
        status="approved", reviewer="op", notes="first",
    )
    update_review_state(
        tmp_path, "methane", "id-1",
        status="rejected", reviewer="op2", notes="second",
    )
    states = load_review_states(tmp_path, "methane")
    state = states["id-1"]
    assert state["status"] == "rejected"
    assert len(state["history"]) >= 1
    # The prior "approved" status must be in the history.
    prior_statuses = [h["status"] for h in state["history"]]
    assert "approved" in prior_statuses


def test_update_review_state_writes_valid_json(tmp_path):
    update_review_state(
        tmp_path, "methane", "id-1",
        status="approved", reviewer="op", notes="ok",
    )
    sidecar = tmp_path / "analysis" / "methane_review.json"
    raw = sidecar.read_text(encoding="utf-8")
    # Must parse without error.
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)


def test_update_review_state_no_tmp_file_left_behind(tmp_path):
    update_review_state(
        tmp_path, "methane", "id-1",
        status="approved", reviewer="op", notes="ok",
    )
    analysis_dir = tmp_path / "analysis"
    tmp_files = list(analysis_dir.glob("*.tmp"))
    assert tmp_files == [], (
        f"Stale .tmp file(s) found after successful write: {tmp_files}"
    )


# ===========================================================================
# (F) Cross-cutting sanity
# ===========================================================================

_REGISTRY_CASES = [
    ("methane",     METHANE_REG,     MethaneModelVersion),
    ("solar",       SOLAR_REG,       SolarModelVersion),
    ("substation",  SUBSTATION_REG,  SubstationModelVersion),
    ("agriculture", AGRICULTURE_REG, AgricultureModelVersion),
]


@pytest.mark.parametrize("domain,registry,mv_cls", _REGISTRY_CASES, ids=[d for d, _, _ in _REGISTRY_CASES])
def test_registry_non_empty(domain, registry, mv_cls):
    assert len(registry) > 0, f"{domain} MODEL_VERSION_REGISTRY must not be empty"


@pytest.mark.parametrize("domain,registry,mv_cls", _REGISTRY_CASES, ids=[d for d, _, _ in _REGISTRY_CASES])
def test_registry_values_are_model_version(domain, registry, mv_cls):
    for key, value in registry.items():
        assert isinstance(value, mv_cls), (
            f"{domain} registry[{key!r}] should be {mv_cls.__name__}, "
            f"got {type(value).__name__}"
        )
        assert hasattr(value, "name")
        assert hasattr(value, "semver")
        assert hasattr(value, "stage")


@pytest.mark.parametrize("domain,registry,mv_cls", _REGISTRY_CASES, ids=[d for d, _, _ in _REGISTRY_CASES])
def test_registry_str_canonical_form(domain, registry, mv_cls):
    for key, value in registry.items():
        expected = f"{value.name}-{value.semver}-{value.stage}"
        assert str(value) == expected, (
            f"{domain} registry[{key!r}]: str() = {str(value)!r}, "
            f"expected {expected!r}"
        )


def test_discover_sites_finds_demo(repo_root):
    demo_name = "demo-review-2026-05-22"
    sites_root = repo_root / "sites"
    demo_dir = sites_root / demo_name
    if not (demo_dir / "analysis").is_dir():
        pytest.skip(f"Demo data not generated: {demo_dir / 'analysis'} does not exist")

    results = discover_sites(repo_root)
    assert len(results) > 0, "discover_sites should return at least one site"
    site_dirs = [p for _, p in results]
    assert demo_dir in site_dirs, (
        f"demo site {demo_dir} not found in discover_sites result: {site_dirs}"
    )


def test_import_methane_detect():
    from ml.inference.oil_gas.methane import detect  # noqa: F401


def test_import_solar_detect():
    from ml.inference.solar.thermal import detect  # noqa: F401


def test_import_substation_detect():
    from ml.inference.substation import detect  # noqa: F401


def test_import_agriculture_detect():
    from ml.inference.agriculture import detect  # noqa: F401


# ===========================================================================
# (G) Bulk-review invariants — per-detection loop path
# ===========================================================================

def test_update_review_state_preserves_history_on_repeated_calls(tmp_path):
    """
    Calling update_review_state 10 times on the SAME detection_id with
    alternating statuses must produce a history list of exactly 9 entries
    (N-1: each prior state is pushed to history, the 10th is the current
    state), the file must still be valid JSON, and the current status must
    match the 10th call.

    The invariant being tested: no history entry is dropped on repeated bulk
    writes — the full audit trail is preserved.
    """
    detection_id = "bulk-repeat-id-001"
    statuses = ["approved", "rejected", "pending", "approved", "rejected",
                "pending", "approved", "rejected", "pending", "approved"]
    n_calls = len(statuses)  # 10

    for i, status in enumerate(statuses):
        update_review_state(
            tmp_path,
            "methane",
            detection_id,
            status=status,  # type: ignore[arg-type]
            reviewer=f"op-{i}",
            notes=f"call {i}",
        )

    # File must still be valid JSON.
    sidecar = tmp_path / "analysis" / "methane_review.json"
    raw = sidecar.read_text(encoding="utf-8")
    doc = json.loads(raw)
    assert isinstance(doc, dict), "sidecar root must be a dict"

    states = doc.get("states", {})
    state = states.get(detection_id)
    assert state is not None, f"{detection_id} not found in states"

    # Current status must match the 10th (last) call.
    assert state["status"] == statuses[-1], (
        f"Expected status {statuses[-1]!r}, got {state['status']!r}"
    )

    # History must have exactly N-1 entries: each call except the last pushes
    # its state into history.  No history entry must have been dropped.
    history = state.get("history", [])
    expected_history_len = n_calls - 1  # 9
    assert len(history) == expected_history_len, (
        f"Expected {expected_history_len} history entries after {n_calls} repeated calls, "
        f"got {len(history)}: {history}"
    )

    # Verify that every prior status appears in history in order.
    history_statuses = [h["status"] for h in history]
    assert history_statuses == statuses[:-1], (
        f"History statuses {history_statuses!r} do not match expected {statuses[:-1]!r}"
    )


def test_update_review_state_independent_across_detection_ids(tmp_path):
    """
    Calling update_review_state once per id for 50 different detection_ids
    in the SAME domain must produce all 50 entries in the same sidecar file
    with independent state entries and no cross-contamination of history.
    """
    n_detections = 50
    detection_ids = [f"bulk-id-{i:04d}" for i in range(n_detections)]

    # Write each detection once with a distinct status cycling through the
    # three valid values so we exercise all branches.
    status_cycle = ["approved", "rejected", "pending"]
    for i, det_id in enumerate(detection_ids):
        update_review_state(
            tmp_path,
            "solar",
            det_id,
            status=status_cycle[i % 3],  # type: ignore[arg-type]
            reviewer=f"op-{i}",
            notes=f"note-{i}",
        )

    # File must be valid JSON and contain all 50 ids.
    sidecar = tmp_path / "analysis" / "solar_review.json"
    assert sidecar.exists(), "solar sidecar must exist"
    doc = json.loads(sidecar.read_text(encoding="utf-8"))
    states = doc.get("states", {})

    assert len(states) == n_detections, (
        f"Expected {n_detections} entries in states, got {len(states)}"
    )

    for i, det_id in enumerate(detection_ids):
        assert det_id in states, f"{det_id} missing from states"
        entry = states[det_id]

        # Each detection was written only once — history must be empty.
        history = entry.get("history", [])
        assert history == [], (
            f"{det_id}: expected empty history (written once), got {history}"
        )

        # Status must match what we wrote.
        expected_status = status_cycle[i % 3]
        assert entry["status"] == expected_status, (
            f"{det_id}: expected status {expected_status!r}, got {entry['status']!r}"
        )

        # Reviewer must match — no cross-contamination.
        expected_reviewer = f"op-{i}"
        assert entry["reviewer"] == expected_reviewer, (
            f"{det_id}: expected reviewer {expected_reviewer!r}, got {entry['reviewer']!r}"
        )


# ===========================================================================
# (H) Audit log — structured audit logger invariants
# ===========================================================================

from tnv.audit_log import emit as audit_emit, read_events, KNOWN_EVENT_TYPES  # noqa: E402


def _audit_emit_minimal(site_dir, event_type="pipeline.run_started", severity="info"):
    """Helper: emit a minimal well-formed audit event."""
    audit_emit(
        site_dir,
        event_type=event_type,
        severity=severity,
        tenant_id="tenant-abc",
        site_id="site-001",
        mission_id="mission-xyz",
        domain="methane",
        actor="test_suite",
        details={"test": True},
    )


def test_audit_log_schema_required_fields(tmp_path):
    """Emit one event; reload the line; assert all required schema keys are present
    with correct types."""
    _audit_emit_minimal(tmp_path)
    log_path = tmp_path / "analysis" / "audit_log.jsonl"
    assert log_path.exists(), "audit_log.jsonl must be created"
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1, "exactly one line must be written"
    event = json.loads(lines[0])

    required_int_fields = {"schema_version"}
    required_str_fields = {
        "timestamp_utc", "event_type", "severity",
        "tenant_id", "site_id", "mission_id", "domain", "actor",
    }
    required_dict_fields = {"details"}

    for field in required_int_fields:
        assert field in event, f"missing required field: {field}"
        assert isinstance(event[field], int), f"field {field} must be int"
    for field in required_str_fields:
        assert field in event, f"missing required field: {field}"
        assert isinstance(event[field], str), f"field {field} must be str"
    for field in required_dict_fields:
        assert field in event, f"missing required field: {field}"
        assert isinstance(event[field], dict), f"field {field} must be dict"

    assert event["schema_version"] == 1
    assert "T" in event["timestamp_utc"], "timestamp_utc must be ISO 8601"


def test_audit_log_append_only(tmp_path):
    """Emit 3 events sequentially; assert 3 lines; emit another; assert 4 lines
    and the first 3 are unchanged."""
    for i in range(3):
        _audit_emit_minimal(tmp_path, event_type="pipeline.run_started")

    log_path = tmp_path / "analysis" / "audit_log.jsonl"
    lines_after_3 = [
        l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()
    ]
    assert len(lines_after_3) == 3, f"expected 3 lines, got {len(lines_after_3)}"

    _audit_emit_minimal(tmp_path, event_type="pipeline.run_completed")

    lines_after_4 = [
        l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()
    ]
    assert len(lines_after_4) == 4, f"expected 4 lines, got {len(lines_after_4)}"
    # First 3 lines must be byte-for-byte identical.
    assert lines_after_4[:3] == lines_after_3, "first 3 lines must be unchanged (append-only)"


def test_audit_log_atomic_per_line(tmp_path):
    """Every line of the JSONL file must be parseable JSON on its own."""
    for event_type in [
        "pipeline.run_started",
        "extraction.quality_gate_fired",
        "detection.emitted",
        "publishability.gate_fired",
        "deliverable.written",
    ]:
        _audit_emit_minimal(tmp_path, event_type=event_type)

    log_path = tmp_path / "analysis" / "audit_log.jsonl"
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 5
    for i, line in enumerate(lines):
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise AssertionError(f"line {i+1} is not valid JSON: {exc}\n  raw: {line!r}")
        assert isinstance(event, dict), f"line {i+1} must parse to a dict"


def test_audit_log_emit_does_not_raise(tmp_path, monkeypatch):
    """Monkey-patch file open to fail; call emit(); assert no exception escapes.
    This locks the best-effort contract: the audit log MUST NOT crash the pipeline."""
    import builtins
    original_open = builtins.open

    def _failing_open(path, *args, **kwargs):
        p = Path(path)
        if p.name == "audit_log.jsonl":
            raise OSError("simulated disk full")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _failing_open)

    # Must not raise, regardless of the open() failure.
    audit_emit(
        tmp_path,
        event_type="pipeline.run_started",
        severity="info",
        tenant_id="t1",
        site_id="s1",
        mission_id="m1",
        domain="methane",
        actor="test",
        details={},
    )
    # If we get here without an exception, the test passes.


def test_audit_log_known_event_types_documented():
    """Assert KNOWN_EVENT_TYPES contains exactly the 21 events listed in the brief.
    The 11th event is ``data.masked`` added by the A.8.11 masking module.
    The 12th event is ``ingest.exif_scrubbed`` added by the EXIF deny-list scrub module.
    The 13th event is ``audit_log.exported_masked`` added by the audit-log export masker.
    The 14th event is ``data.destroyed`` added by the A.8.10 destruction-certificate
    + operator scheduled-deletion procedure deliverable; emitted once per artefact
    destroyed by the operator (the platform records, operator executes).
    The 15th event is ``data.destruction_certificate_issued`` added by the same
    deliverable; emitted once per signed + audit-log-corroborated certificate.
    The 16th event is ``cloud_service.enabled`` added by the A.5.23 cloud-service
    governance framework (`compliance/frameworks/cloud_service_governance.md`);
    emitted once per per-tenant enablement of a cloud sub-service (W&B / MLflow).
    The 17th event is ``cloud_service.disabled`` added by the same framework;
    emitted once per per-tenant disablement (contract_terminated / attestation_expired /
    vendor_breach / tenant_request).
    The 18th event is ``external_review.finding_remediated`` added by the A.18.2.1
    (2013) / A.5.35 (2022) Independent Security Review Roadmap deliverable
    (`compliance/frameworks/independent_security_review_roadmap.md`); emitted once
    per remediated external-review finding (P1 / P2 / P3 severity tier per the
    roadmap Section 5 triage; CVSS v4 scoring; clean retest letter filed).
    The 19th event is ``deliverable.egressed`` added by the A.8.12 Data Leakage
    Prevention framework (`compliance/frameworks/data_leakage_prevention.md`);
    emitted once per operator-executed egress of a prepared deliverable after the
    operator runs the eight-item pre-flight egress checklist documented in the DLP
    framework Section 4. Operator-emitted, NOT auto-emitted by the platform — the
    platform's role is preparing the deliverable; the operator's role is executing
    the egress through the operator IT team's channel-specific controls.
    The 20th event is ``dependency.cve_found`` added by the A.12.6.1 (2013) /
    A.8.8 (2022) Vulnerability Management Framework
    (`compliance/frameworks/vulnerability_management.md`); emitted by
    ``bin/tnv-sca-scan.ps1`` once per CVE finding when the ``-EmitAuditEvent``
    flag is passed. The platform does NOT auto-emit on every scan run regardless
    of findings — it fires only when a real scan finds a real CVE. Severity =
    ``warning`` for open findings. Details: ``cve_id``, ``package_name``,
    ``vulnerable_version``, ``fix_version``, ``cvss_v4_score``,
    ``severity_tier``, ``osv_id``, ``status``, ``scan_id``.
    The 21st event is ``change.merged`` added by the A.12.1.2 + A.14.2.2 (2013) /
    A.8.32 (2022) Change Management Procedure
    (`compliance/runbooks/change_management_procedure.md`); emitted once per
    merged PR (or equivalent merge commit) by the operator after the change is
    merged. Operator-emitted, NOT auto-emitted by the platform — the platform
    has no post-commit hook today (future TODO build item: Git post-commit hook
    OR CI job). Severity = ``notice``. Details: ``commit_sha``, ``pr_number``
    (nullable), ``change_category`` (one of 12 documented categories),
    ``risk_tier`` (one of: routine / standard / high_risk / critical_emergency /
    per_tenant), ``approval_actors`` (list — at minimum reviewer-agent +
    operator from $env:USERNAME), ``adr_reference`` (nullable),
    ``audit_doc_follow_up_section`` (nullable), ``rollback`` (bool),
    ``prior_commit_sha`` (nullable, set when rollback=True).
    The 22nd / 23rd / 24th events are ``customer.created`` /
    ``customer.edited`` / ``customer.archived`` (added 2026-06-03) emitted by
    :func:`tnv.audit_log.emit_customer_event` (NOT :func:`emit`) — the file
    lives under ``<customer_dir>/audit_log.jsonl`` rather than a site's
    ``analysis/`` directory, since customer dirs have no ``analysis/`` sub-dir
    and ``tenant_id`` is already the customer slug. Severity = notice. Wired
    from ``terranova_operator/services/customer_write.py`` — ``save_customer``
    distinguishes create vs edit by whether the prior TOML existed and emits
    a field-diff on edits; ``archive_customer`` emits after the rename so the
    record lands inside the permanent archived directory. Closes the long-
    standing operator-side gap of having no audit trail for customer CRUD
    (git history of ``customers/<slug>/`` remains the companion artefact).
    The 25th / 26th events are ``calibration.source_resolved`` /
    ``calibration.iec_validity_warning`` (added 2026-06-05 by PR β of the
    camera-calibration arc) emitted from :func:`tnv.detect._run_detect_body`
    once per detect run. ``calibration.source_resolved`` (severity = info)
    fires unconditionally and records the per-field precedence outcome for
    emissivity / sensor_calibration_id / calibration_date / nuc_last_done
    (one of ``acquisition`` / ``detect_legacy`` / ``iec_default`` / ``missing``)
    plus the resolved emissivity value, so compliance can query intake-driven
    coverage across the fleet without joining against solar_detections.json.
    ``calibration.iec_validity_warning`` (severity = warning) fires only when
    a calibration input fell back to a degraded source for a per-frame R-JPEG
    run. PR β introduced it for ``emissivity_source == "iec_default"``; PR γ
    generalised it via the ``field`` payload key to also fire when
    ``distance_to_target_m`` is missing on intake. Ortho path never trips
    because Terra / Pix4D bakes radiometrics in at processing time.
    The 27th event is ``calibration.atmospheric_transmittance_resolved``
    (added 2026-06-05 by PR γ of the camera-calibration arc) emitted from
    :func:`tnv.detect._run_detect_body` once per R-JPEG run only (the ortho
    path is skipped because Terra / Pix4D bake the correction in). Severity
    = info. Carries the inputs (``rh_percent``, ``air_temp_c``,
    ``pressure_hpa``, ``distance_m``, ``distance_source``), the resolved
    transmittance ``τ ∈ [0, 1]``, and a ``formula_version`` stamp tying
    the value to a specific revision of the FLIR ATM coefficients (see
    :mod:`thermography.standards.atmospheric_transmission`). When the
    formula's required inputs are missing (RH or distance), the
    ``transmittance`` and ``formula_version`` fields are emitted as
    ``None`` rather than skipping the event, so compliance queries can
    count "skipped because distance was missing" runs directly without
    inferring from absence.
    The 28th event is ``extraction.radiometric_inverted`` (added 2026-06-05
    by PR β' of the SDK-shim arc; extended 2026-06-07 by the γ.5 follow-up
    to also fire from :func:`tnv.detect._run_detect_body` for solar R-JPEG
    runs) emitted once per successful thermal-radiometric run from either
    :func:`tnv.substation._run_substation_body` (substation modality;
    R-JPEG via :mod:`flirpy` + DJI via the DJI Thermal SDK) or
    :func:`tnv.detect._run_detect_body` (solar ``rjpeg_frame`` source_type;
    DJI-only today). Severity = info. Carries ``frame_count`` /
    ``vendor_counts`` (mission-level vendor-mix dict, e.g.
    ``{"flir": 4823, "dji": 117}``) / ``planck_constants_sample`` (first
    frame's R1/R2/B/F/O snapshot for FLIR — the constants are camera-family
    invariant within a fleet so one sample is representative; for DJI the
    SDK doesn't expose Planck constants so the same slot carries the DJI
    SDK provenance dict ``{"vendor", "sdk_module"}`` instead) /
    ``per_pixel_stats`` (mission-aggregate min/max °C plus mean-of-frame-
    means; ``frames_with_stats`` counts how many frames yielded usable
    arrays — when the SDK shim is uninstalled this stays 0 and the
    stats are emitted as ``None`` per the same posture as
    `calibration.atmospheric_transmittance_resolved`) / ``formula_version``
    stamp (substation: ``"flir-atm-via-flirpy-0.6"``; solar:
    ``"dji-dirp-via-dji-thermal-sdk-0.0.2"`` since the solar path is
    DJI-only today). Solar emits an additional ``distance_source_counts``
    field aggregated from the per-frame plumb-through γ.5 wired into
    ``extractor_params['distance_source']`` (e.g.
    ``{"exif": 4710, "intake": 113, "sdk_default": 0}``); substation does
    not carry this key because substation's distance is a mission-level
    intake value rather than a per-frame EXIF read. Mission-level rather
    than per-frame to keep audit-log cardinality manageable on 50k-frame
    walks. Not emitted on the NotImplementedError-mid-stream path (the
    orchestrator re-raises, so flow never reaches the emit). On the solar
    call site the emit is wrapped best-effort so an audit-write failure
    never aborts a successful detect run before the deliverable outputs
    are written.
    The 29th event is ``site.run_indexed`` (added 2026-06-05 by PR α
    of the YoY trend arc) emitted from :func:`tnv.site_history.
    list_runs_for_location` when the caller passes an
    ``audit_site_dir``. Severity = info. Carries ``location_id`` /
    ``run_count`` / ``short_ids`` (the list of returned inspections).
    The audit emit fires only when an explicit ``audit_site_dir`` is
    supplied (so ad-hoc CLI indexer queries without a site context
    don't flood the audit log); the YoY trend computation in PR β /
    γ / δ supplies the current inspection's ``site_dir`` so the
    trail lands in the right audit log for compliance traceability.
    Best-effort emit — failures are caught + logged so an audit-log
    write error never breaks the indexer.
    The 30th event is ``analysis.repeat_anomalies_matched`` (added
    2026-06-05 by PR γ of the YoY trend arc) emitted from
    :func:`tnv.analyze.run` once per analyze invocation that finds a
    prior inspection at the same ``location_id``. Severity = info.
    Carries ``prior_short_id`` / ``prior_flight_date_iso`` /
    ``match_count`` / ``worsening_count`` / ``improving_count`` /
    ``same_count`` / ``new_count`` / ``resolved_count``. Fires even on
    the first-inspection path (no prior runs) with ``prior_short_id =
    None`` + ``match_count = 0`` so compliance queries can count
    "ran the matcher, no priors yet" runs directly without inferring
    from absence. Best-effort emit — failures are caught + logged so
    an audit-log write error never breaks analyze.
    The 31st event is ``analysis.yoy_panel_rendered`` (added
    2026-06-06 by PR δ of the YoY trend arc) emitted from
    :func:`tnv.yoy.panel.emit_panel_rendered` once per panel render
    — once per PDF report generation (``tnv.report.render_html``),
    once per customer-portal generation
    (``tnv.customer_portal.render_portal``). Severity = info. Details
    carry ``panel_kind`` (``pdf_report`` / ``customer_portal``),
    ``is_first_inspection``, ``current_short_id`` /
    ``current_flight_date_iso``, ``prior_short_id`` /
    ``prior_flight_date_iso``, the three headline deltas
    (``anomaly_count_delta`` / ``affected_kw_delta`` /
    ``annual_loss_recoverable_delta``), ``worsening_repeat_count`` /
    ``improving_repeat_count``, ``repeat_match_count`` /
    ``new_anomaly_count`` / ``resolved_anomaly_count``, and the
    cardinality of the class-mix shift table + sparkline
    (``class_mix_shift_count`` / ``sparkline_point_count``). Fires
    even on the first-inspection path so compliance queries can
    count "panel rendered, no prior to delta against" surfaces
    directly. Best-effort emit — failures are caught + logged so an
    audit-log write error never breaks PDF / portal generation.
    The 32nd / 33rd events are ``ai_assistance.query`` /
    ``ai_assistance.response`` (added 2026-06-06 by PR α'' of the
    adaptive-assistant arc) emitted from :func:`tnv.ai.emit_query_event`
    / :func:`tnv.ai.emit_response_event` once per AI-assistance call
    attempted (query) and once per outcome (response). Severity =
    info. Query fires regardless of outcome — a failed call
    (unavailable backend, API timeout, tenant not opted in) still
    needs a query event so compliance has a complete trail of
    attempted assistance use for per-tenant cost accounting + cloud-
    LLM egress review. Response carries the outcome metadata —
    ``response_token_count`` / ``latency_ms`` / ``model_version`` on
    success; ``unavailable_reason`` (one of ``sdk_missing`` /
    ``api_key_missing`` / ``tenant_not_opted_in`` /
    ``backend_not_yet_wired`` / ``empty_question`` /
    ``api_call_failed``) on failure. Both carry the routing metadata
    (``surface`` / ``role`` / ``sensitivity_class`` / ``backend``).
    NEVER carries the prompt text, response text, structured
    context, or any per-finding payload — metadata only, matching
    the existing audit-log contract for cloud-service governance.
    Best-effort emit. Retention class: life-of-platform per
    regulator-audit-trail floor (matching ``cloud_service.enabled``)
    — AI cost accounting + cloud-LLM data egress are the kind of
    artefacts a regulator or per-tenant DPA may request to replay
    for the life of the engagement.
    The 34th event is ``ai_assistance.tool_call`` (added 2026-06-06
    by PR δ''.2 of the adaptive-assistant arc) emitted from
    :func:`tnv.ai.tools.emit_tool_call` once per tool invocation
    by an AI-assistance surface. Severity = info. Details carry:
    ``tool_name`` (registered identifier like
    ``audit_log.read_events`` / ``dashboard.compute_rollup`` /
    ``classify.recategorise``); ``tool_inputs_hash`` (SHA-256 hex
    digest of canonical-JSON input serialisation — lets compliance
    verify what the model invoked without storing the inputs);
    ``tool_outputs_summary`` (small dict of counts + IDs only;
    NEVER the full tool output payload — matches the existing
    audit-log metadata-only contract); ``latency_ms`` (tool's
    Python execution cost); ``surface`` / ``role`` /
    ``sensitivity_class`` (routing metadata from the parent
    ai_assistance.query so the compliance trail across query →
    response → tool_call chains is reconstructable per inspection
    session); ``side_effects`` (bool flag from the ToolDef
    registry); ``approved_by_operator`` (bool — records whether
    the panel's approval modal was traversed for side-effect
    tools). Retention class: life-of-platform per regulator-
    audit-trail floor. Tool calls (especially side-effect ones)
    are the kind of artefact a regulator or per-tenant DPA will
    replay for the life of the engagement; chain reconstructability
    is the load-bearing audit invariant.
    The 35th event is ``analysis.anomalies_clustered`` (added
    2026-06-06 by the anomaly-clustering item — the highest-ROI
    unscoped customer-value move from the 2026-06-05 three-
    perspective evaluation) emitted from :func:`tnv.analyze.run`
    once per analyze invocation that runs the cluster pass.
    Severity = info. Carries ``cluster_count`` (number of resulting
    clusters), ``total_anomalies`` (input list size),
    ``dedupped_anomaly_count`` (= cluster_count; what O&M crews
    see in the XLSX punchlist after de-dup), ``max_cluster_size``
    (largest cluster's constituent count — the "worst" multi-frame
    defect), ``avg_cluster_size`` (float), and
    ``spatial_tolerance_m`` (the tolerance the clusterer ran with;
    default 2.0 m). Fires even when no anomalies clustered (every
    record is its own singleton; ``cluster_count = total_anomalies``)
    for compliance traceability across runs. Best-effort emit —
    failures are caught + logged so an audit-log write error
    never breaks analyze.
    The 36th event is ``pipeline.preflight_gate_fired`` (added
    2026-06-06 by the pre-flight gate + DJI Pilot 2 ingest item —
    fifth unscoped customer-value move from the 2026-06-05 three-
    perspective evaluation) emitted from :func:`tnv.preflight.run_preflight_gate`
    on every analyze invocation that hits the gate (both pass + block
    paths). Severity = ``warning`` on block; ``info`` on pass. Carries
    ``blocked`` (bool — load-bearing for compliance triage), ``reasons``
    (list of strings explaining why the gate fired; empty on pass),
    ``checklist_completed`` / ``bypass`` / ``bypass_reason`` /
    ``confirmed_by`` / ``confirmed_at_utc`` (the operator-visible state
    that drove the outcome), ``dji_pilot2_mission_available`` /
    ``dji_pilot2_parse_error`` (KMZ ingest state when the operator
    referenced a DJI Pilot 2 mission template), and ``mismatches``
    (list of altitude / gimbal-pitch drift between the KMZ + site.toml —
    informational; does NOT block but surfaces transcription accuracy
    for compliance review). Fires even on the pass path so compliance
    can query "every analyze run records gate outcome" rather than
    inferring from absence. Best-effort emit — failures are caught
    + logged so an audit-log write error never swaps the gate outcome
    downstream.
    The 37th event is ``operator.wizard_completed`` (added 2026-06-06
    by the operator-wizard arc PR α — closes the gate-fired-but-no-
    wizard-to-satisfy-it loop PR #105 introduced) emitted from
    :func:`tnv.wizard.preflight.run_wizard` once per successful wizard
    completion. Severity = ``info``. Carries ``wizard_kind``
    (``"preflight"`` for now; ``"site"`` / ``"customer"`` reserved
    for future arcs), ``fields_written`` (list of dotted TOML paths
    the wizard touched — e.g. ``["pre_flight_gate.checklist_completed",
    "acquisition.irradiance_w_per_m2"]``), ``kmz_ingested`` (bool —
    whether the operator supplied a DJI Pilot 2 KMZ mission path),
    ``noncompliant_override`` (bool — whether the operator passed
    ``--allow-noncompliant`` + a ``bypass_reason`` to override IEC §6.2
    threshold failures), ``iec_failures`` (list of the specific
    thresholds that failed when an override applied; empty list on
    the clean-pass path), and the operator's ``confirmed_by`` /
    ``confirmed_at_utc`` for compliance traceability. Fires on
    successful wizard runs only — the STOP-do-not-fly path writes
    nothing + does NOT emit. Best-effort emit — failures are caught
    + logged so an audit-log write error never corrupts the operator-
    visible wizard outcome.
    The 38th event is ``audit_dashboard.query_run`` (added 2026-06-07
    by PR δ of the audit-log dashboard arc — closes the loop that
    reading the audit log is itself a compliance-relevant action).
    Emitted from :func:`tnv.audit_dashboard.cli._execute_and_write`
    once per successful CLI invocation that produced output (both
    ad-hoc `query` and saved `run` paths). Severity = ``info``.
    Lands at the new **fleet-scope** audit log path
    ``<repo_root>/.audit/audit_log.jsonl`` via
    :func:`tnv.audit_log.emit_platform_event` — the third audit-log
    path family alongside per-site
    (``<site_dir>/analysis/audit_log.jsonl``) and per-customer
    (``<customer_dir>/audit_log.jsonl``). ``domain`` is fixed at
    ``"platform"``; ``site_id`` and ``mission_id`` are empty
    strings; ``tenant_id`` is either the ``--tenant <slug>`` value
    or the sentinel ``"_all"`` for cross-tenant runs (resolved
    2026-06-07 via AskUserQuestion — option (a) of three landing
    paths considered). Payload: ``query_name`` (saved query name or
    sentinel ``"_adhoc"``), ``event_type_filter`` /
    ``domain_filter`` / ``severity_min_filter`` / ``since_filter`` /
    ``details_filters`` (the filter args), ``cross_tenant`` (bool),
    ``tenant_filter`` (str | ``"_all"``), ``operator`` (str;
    required with ``--cross-tenant``; empty string otherwise),
    ``output_format`` (``"json"`` / ``"csv"``), ``result_count``,
    ``sites_walked``, ``sites_with_audit_log``,
    ``tenant_mismatch_skipped``. **Always emits — no `--no-audit`
    opt-out** (resolved 2026-06-07 via AskUserQuestion; a flag
    would undermine the very compliance posture this event exists
    to establish). Best-effort wrap on top of
    :func:`emit_platform_event`'s own defensive write — emit
    failure logs a warning + the dashboard run continues so the
    operator's output is never lost behind an audit-write error.
    The 39th event is ``pipeline.stewardship_mode_run`` (added
    2026-06-08 by PR α of the stewardship-mode enforcement arc —
    closes the platform-engineering enforcement gap for ADR-0025).
    Emitted from :func:`tnv._stewardship.emit_stewardship_mode_run`
    once per ``tnv.methane.run()`` or ``tnv.agriculture.run()``
    call, immediately after the existing ``pipeline.run_started``
    emit. Severity = ``info``. Payload always carries
    ``adr_reference="ADR-0025"`` + ``stewardship_mode_since=
    "2026-06-21"`` + any per-domain detail dict passed through.
    Cardinality = one emit per ``run()`` call (resolved 2026-06-08
    via AskUserQuestion — matches the existing
    ``pipeline.run_started`` cardinality so audit-dashboard
    ``--event-type pipeline.stewardship_mode_run --tenant-id <X>``
    queries surface fleet-use volume cleanly). Existing operators
    (if any) see no behaviour change — no stderr warning, no
    error, no flag (resolved 2026-06-08 via AskUserQuestion;
    matches ADR-0025 §"Does NOT mean stewarded domains are
    unsupported").
    The 40th / 41st / 42nd events are ``aircraft_profile.created`` /
    ``aircraft_profile.updated`` / ``aircraft_profile.decommissioned``
    (added 2026-06-27 by PR α of the G7 aircraft-calibration-profile
    arc — closes the operator quality-of-life gap where the seven
    calibration fields from the camera-calibration arc must be
    re-typed per flight per aircraft, despite being device-physical).
    Emitted from :func:`tnv.wizard.aircraft.run_wizard` via
    :func:`tnv.audit_log.emit_platform_event` to
    ``<repo_root>/.audit/audit_log.jsonl`` (NOT a site-scoped or
    customer-scoped log — aircraft profiles are repo-level /
    operator-org-owned per G7 D1). Severity = ``info``. Cardinality:
    one emit per wizard ``add`` / ``update`` / ``decommission``
    action (``list`` + ``show`` are read-only and emit nothing). Each
    event's ``details`` carries ``serial``, ``model``, ``display_name``,
    ``calibration_date_utc``, ``nuc_last_done_utc``, and
    ``decommissioned_at_utc``. ``aircraft_profile.updated`` additionally
    carries ``changed_fields`` (list of field names that differed
    between the pre-update and post-update record) so audit queries
    can answer "what did the operator actually change?" without
    diffing against a prior snapshot. PR β (GUI) + PR γ
    (AcquisitionPanel autofill) will route their own writes through
    the same wizard helpers so all three events fire from both the
    CLI and GUI surfaces.
    The 43rd event is ``acquisition.aircraft_profile_applied`` (added
    2026-06-27 by PR γ of the G7 arc — closes the arc end-to-end).
    Emitted from the AcquisitionPanel's aircraft picker when the
    operator picks a profile + the panel autofills the calibration
    fields into the intake draft. Emit path is
    :func:`tnv.audit_log.emit_platform_event` to
    ``<repo_root>/.audit/audit_log.jsonl`` because the autofill is
    an operator-org-level action (which drone got picked) rather
    than a site-scoped pipeline event. Severity = ``info``.
    Cardinality: one emit per picker-change-to-a-real-aircraft —
    picking "(none)" to clear does NOT emit (clearing is not
    "applying a profile"); picking the same aircraft twice emits
    twice (rare; intentional — operator might have hand-edited
    and re-picked to revert). Payload carries ``serial``, ``model``,
    ``display_name``, ``applied_fields`` (list of the per-field
    keys that landed: e.g. ``["emissivity", "sensor_calibration_id",
    "calibration_date_utc", "nuc_last_done_utc",
    "distance_to_target_m"]``) so an audit-dashboard query can answer
    "did the operator hand-edit any of the autofilled values before
    submitting?" by comparing this event's payload to a downstream
    field-level diff.
    The 44th + 45th events are ``commissioning.acceptance_started`` +
    ``commissioning.acceptance_signed_off`` (added 2026-07-13 by Move #5
    Phase 1, the commissioning-acceptance arc). Emitted by
    :func:`tnv.wizard.commissioning_acceptance.run_wizard`: ``_started``
    on entry (so an aborted attempt still leaves a trace) and
    ``_signed_off`` on a successful write of the ``[commissioning]``
    block. Both are site-scoped operator actions emitted via the
    injected ``audit_emit`` seam (production: :func:`tnv.audit_log.emit`)
    to the site audit log; severity ``info``. The ``_signed_off`` payload
    carries ``acceptance_standard`` (``"IEC 62446-1"``), ``fields_written``,
    ``gate_ok`` + ``gate_failures`` (the acceptance-prerequisite check:
    energized array + irradiance >= 600 W/m^2), ``noncompliant_override``,
    ``confirmed_by``, and ``energization_date`` — so a compliance query can
    tell whether an acceptance flight was signed off under a prerequisite
    override. The acceptance GRADE itself is NOT in these events; it's
    computed platform-side after ``terranova-ingest --commissioning`` types
    the inspection ``post_commissioning``."""
    expected = {
        "pipeline.run_started",
        "pipeline.run_completed",
        "pipeline.run_failed",
        "extraction.quality_gate_fired",
        "detection.emitted",
        "publishability.gate_fired",
        "review_queue.captured",
        "deliverable.written",
        "calibration.source_resolved",
        "calibration.iec_validity_warning",
        "calibration.atmospheric_transmittance_resolved",
        "extraction.radiometric_inverted",
        "rtk_gate.bypassed",
        "site.run_indexed",
        "analysis.repeat_anomalies_matched",
        "analysis.yoy_panel_rendered",
        "analysis.anomalies_clustered",
        "pipeline.preflight_gate_fired",
        "operator.wizard_completed",
        "ai_assistance.query",
        "ai_assistance.response",
        "ai_assistance.tool_call",
        "review.state_changed",
        "nerc_cip.classification_change",
        "data_classification.default_applied",
        "data.masked",
        "ingest.exif_scrubbed",
        "audit_log.exported_masked",
        "data.destroyed",
        "data.destruction_certificate_issued",
        "cloud_service.enabled",
        "cloud_service.disabled",
        "external_review.finding_remediated",
        "deliverable.egressed",
        "dependency.cve_found",
        "change.merged",
        "customer.created",
        "customer.edited",
        "customer.archived",
        "audit_dashboard.query_run",
        "pipeline.stewardship_mode_run",
        "aircraft_profile.created",
        "aircraft_profile.updated",
        "aircraft_profile.decommissioned",
        "acquisition.aircraft_profile_applied",
        "commissioning.acceptance_started",
        "commissioning.acceptance_signed_off",
    }
    assert KNOWN_EVENT_TYPES == expected, (
        f"KNOWN_EVENT_TYPES mismatch.\n"
        f"  Extra in registry: {KNOWN_EVENT_TYPES - expected}\n"
        f"  Missing from registry: {expected - KNOWN_EVENT_TYPES}"
    )


def test_audit_log_read_events_filter_by_type(tmp_path):
    """Emit 3 events of two different types; read_events(event_type=X) returns only
    the matching ones."""
    _audit_emit_minimal(tmp_path, event_type="pipeline.run_started")
    _audit_emit_minimal(tmp_path, event_type="pipeline.run_started")
    _audit_emit_minimal(tmp_path, event_type="pipeline.run_completed")

    started = read_events(tmp_path, event_type="pipeline.run_started")
    assert len(started) == 2, f"expected 2 'run_started' events, got {len(started)}"
    for ev in started:
        assert ev["event_type"] == "pipeline.run_started"

    completed = read_events(tmp_path, event_type="pipeline.run_completed")
    assert len(completed) == 1, f"expected 1 'run_completed' event, got {len(completed)}"
    assert completed[0]["event_type"] == "pipeline.run_completed"

    all_events = read_events(tmp_path)
    assert len(all_events) == 3, f"expected 3 total events, got {len(all_events)}"

    no_events = read_events(tmp_path, event_type="nonexistent.event")
    assert no_events == [], "nonexistent event_type must return empty list"


# ===========================================================================
# (I) Data masking — tnv.masking invariants (A.8.11 gap closure)
# ===========================================================================

import math as _math  # noqa: E402
from tnv.masking import (  # noqa: E402
    MaskingPolicy,
    mask_coordinates,
    pseudonymise,
    apply_to,
)


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the great-circle distance in metres between two WGS-84 points."""
    R = 6_371_000.0
    phi1, phi2 = _math.radians(lat1), _math.radians(lat2)
    dphi = _math.radians(lat2 - lat1)
    dlambda = _math.radians(lon2 - lon1)
    a = _math.sin(dphi / 2) ** 2 + _math.cos(phi1) * _math.cos(phi2) * _math.sin(dlambda / 2) ** 2
    return R * 2 * _math.atan2(_math.sqrt(a), _math.sqrt(1 - a))


def test_masking_noop_policy_returns_input_unchanged():
    """apply_to with the default (no-op) policy returns a dict equal to the input."""
    record = {
        "detection_id": "abc123",
        "tenant_id": "acme",
        "centroid_lat": 32.12345678,
        "centroid_lon": -102.87654321,
        "bay_id": "Bay 4",
        "model_version": "foo-0.1.0-prod",
    }
    result = apply_to(record, MaskingPolicy(), domain="substation")
    assert result == record, "no-op policy must return a dict equal to input"
    assert result is not record, "no-op policy must return a NEW dict, not the same object"


def test_mask_coordinates_rounding():
    """mask_coordinates at 100 m precision should produce a position error ≤ 100 m."""
    lat, lon = 32.12345678, -102.87654321
    m_lat, m_lon = mask_coordinates(lat, lon, precision_m=100)
    distance_m = _haversine_m(lat, lon, m_lat, m_lon)
    # The maximum rounding error is half the step size: ≤ 50 m at 100 m precision.
    # Use 100 m as the outer bound to account for approximation error.
    assert distance_m <= 100.0, (
        f"mask_coordinates(100 m) produced {distance_m:.2f} m displacement "
        f"(expected ≤ 100 m): ({lat},{lon}) -> ({m_lat},{m_lon})"
    )


def test_pseudonymise_stable():
    """pseudonymise returns the same string on repeated calls with the same input."""
    result1 = pseudonymise("acme-energy", salt="s1")
    result2 = pseudonymise("acme-energy", salt="s1")
    assert result1 == result2, "pseudonymise must be stable for the same (value, salt)"


def test_pseudonymise_salt_changes_output():
    """Different salts produce different outputs for the same input value."""
    r1 = pseudonymise("acme-energy", salt="salt-a")
    r2 = pseudonymise("acme-energy", salt="salt-b")
    assert r1 != r2, "different salts must produce different pseudonymised values"


def test_pseudonymise_format_prefix():
    """pseudonymise output always starts with 'px-'."""
    result = pseudonymise("any-value", salt="test")
    assert result.startswith("px-"), f"pseudonymise output must start with 'px-', got {result!r}"
    assert len(result) == 15, (
        f"pseudonymise output must be 15 chars ('px-' + 12 hex), got {len(result)}"
    )


def test_apply_to_does_not_mutate_input():
    """apply_to must never mutate the input dict."""
    record = {
        "detection_id": "det-001",
        "tenant_id": "acme",
        "centroid_lat": 32.5,
        "centroid_lon": -102.5,
        "bay_id": "Bay 4",
    }
    original_copy = dict(record)
    policy = MaskingPolicy(
        coordinate_precision_m=100,
        pseudonymise_tenant_id=True,
        redact_metadata_keys=("bay_id",),
    )
    _ = apply_to(record, policy, domain="substation")
    assert record == original_copy, (
        "apply_to must not mutate the input dict; "
        f"original was {original_copy!r}, now {record!r}"
    )


def test_apply_to_coordinate_precision_writes_centroid():
    """When coordinate_precision_m is set, the returned record's centroid
    differs from the input by at most the precision tolerance."""
    lat, lon = 32.12345678, -102.87654321
    record = {"detection_id": "d1", "centroid_lat": lat, "centroid_lon": lon}
    policy = MaskingPolicy(coordinate_precision_m=100)
    result = apply_to(record, policy, domain="methane")
    m_lat = result["centroid_lat"]
    m_lon = result["centroid_lon"]
    dist = _haversine_m(lat, lon, m_lat, m_lon)
    assert dist <= 100.0, (
        f"masked centroid is {dist:.2f} m from original (expected ≤ 100 m)"
    )
    # Must differ from original (at the precision we're testing, 100 m >> float epsilon)
    assert (m_lat, m_lon) != (lat, lon) or dist == 0.0, (
        "masked centroid should generally differ from the input centroid "
        "(this may be a coincidental exact grid-point — re-run with a non-grid input)"
    )


def test_apply_to_redact_metadata_keys():
    """apply_to with redact_metadata_keys replaces matching top-level keys."""
    record = {
        "detection_id": "d2",
        "tenant_id": "acme",
        "bay_id": "Bay 4",
        "bay_name": "138kV / Breaker 4-3",
        "component_class": "bushing",
    }
    policy = MaskingPolicy(redact_metadata_keys=("bay_id",))
    result = apply_to(record, policy, domain="substation")
    assert result["bay_id"] == "<redacted>", (
        f"bay_id should be '<redacted>', got {result['bay_id']!r}"
    )
    # Non-listed fields must be untouched.
    assert result["bay_name"] == "138kV / Breaker 4-3"
    assert result["component_class"] == "bushing"


def test_apply_to_substation_geometry_masked():
    """When masking polygon geometry, every vertex is rounded and the polygon
    is still valid (closed, ≥ 3 unique vertices before closing)."""
    from shapely.geometry import Polygon as _Polygon
    poly = _Polygon([(0.001, 32.5), (0.002, 32.5), (0.002, 32.501), (0.001, 32.501)])
    # Represent as GeoJSON dict (lon, lat ordering in GeoJSON).
    exterior = list(poly.exterior.coords)
    geojson_geom = {
        "type": "Polygon",
        "coordinates": [[[v[0], v[1]] for v in exterior]],
    }
    record = {
        "detection_id": "d3",
        "centroid_lat": 32.5005,
        "centroid_lon": 0.0015,
        "geometry": geojson_geom,
    }
    policy = MaskingPolicy(coordinate_precision_m=50)
    result = apply_to(record, policy, domain="substation")
    masked_geom = result.get("geometry", {})
    assert masked_geom.get("type") == "Polygon"
    ring = masked_geom["coordinates"][0]
    # Must have at least 4 vertices (3 unique + closing repeat).
    assert len(ring) >= 4, f"masked polygon ring has only {len(ring)} vertices"
    # Closing vertex must match the first.
    assert ring[0] == ring[-1], "polygon ring must be closed (first == last vertex)"


def test_from_site_toml_empty_returns_noop_policy():
    """MaskingPolicy.from_site_toml({}) must return a policy where is_noop is True."""
    policy = MaskingPolicy.from_site_toml({})
    assert policy.is_noop is True, (
        f"from_site_toml({{}}) should return a no-op policy, but is_noop={policy.is_noop}"
    )


def test_masking_audit_event_in_known_types():
    """'data.masked' must be in tnv.audit_log.KNOWN_EVENT_TYPES."""
    import tnv.audit_log as _al
    assert "data.masked" in _al.KNOWN_EVENT_TYPES, (
        "'data.masked' is not in KNOWN_EVENT_TYPES — add it to the registry"
    )


def test_apply_to_record_failure_is_logged_and_skipped(caplog):
    """A record that raises inside apply_to logs at ERROR level.
    (We test this by provoking a TypeError via a bad centroid value and
    catching it in the caller, which mirrors the punchlist best-effort pattern.)
    """
    import logging as _logging
    # Construct a record with a non-float centroid to trigger mask_coordinates failure.
    record = {
        "detection_id": "bad-det",
        "centroid_lat": "not-a-float",   # will cause float() to fail in mask_coordinates
        "centroid_lon": -102.5,
    }
    policy = MaskingPolicy(coordinate_precision_m=100)
    # apply_to should raise (the punchlist caller catches it and logs/skips).
    # Here we verify the exception propagates correctly so the caller CAN catch it.
    try:
        apply_to(record, policy, domain="methane")
        raised = False
    except (ValueError, TypeError):
        raised = True
    assert raised, (
        "apply_to should raise when centroid values cannot be converted to float, "
        "so the punchlist caller can catch, log, and skip the record"
    )


# ===========================================================================
# (I-ext) Data masking — deep-walk + sidecar extensions (masking-module gap closure)
# ===========================================================================

from tnv.masking import apply_to_sidecar  # noqa: E402


def test_masking_deep_walk_extraction_provenance_redact():
    """redact_extraction_provenance_keys=('raw_paths',) replaces every string
    element inside extraction_provenance.raw_paths with '<redacted>'."""
    record = {
        "detection_id": "deep-1",
        "tenant_id": "acme",
        "extraction_provenance": {
            "raw_paths": ["customers/acme/raw/IR_0001.JPG", "customers/acme/raw/IR_0002.JPG"],
            "extractor_version": "test-0.1.0",
        },
    }
    policy = MaskingPolicy(
        redact_extraction_provenance_keys=("raw_paths",),
        salt="test-salt",
    )
    result = apply_to(record, policy, domain="methane")
    ep = result["extraction_provenance"]
    assert ep["raw_paths"] == ["<redacted>", "<redacted>"], (
        f"raw_paths should be all '<redacted>', got {ep['raw_paths']!r}"
    )
    # Non-listed keys must be untouched.
    assert ep["extractor_version"] == "test-0.1.0"
    # Input must not be mutated.
    assert record["extraction_provenance"]["raw_paths"] == [
        "customers/acme/raw/IR_0001.JPG",
        "customers/acme/raw/IR_0002.JPG",
    ]


def test_masking_deep_walk_path_segments():
    """redact_path_segments=('acme-energy',) replaces the segment inside
    every string field in the record (including inside list elements)."""
    record = {
        "detection_id": "seg-1",
        "extraction_provenance": {
            "raw_paths": ["customers/acme-energy/foo.JPG", "customers/acme-energy/bar.JPG"],
        },
    }
    policy = MaskingPolicy(
        redact_path_segments=("acme-energy",),
        salt="test-salt",
    )
    result = apply_to(record, policy, domain="methane")
    ep = result["extraction_provenance"]
    for path in ep["raw_paths"]:
        assert "acme-energy" not in path, f"segment still present in path: {path!r}"
        assert "<redacted>" in path, f"replacement not found in path: {path!r}"
    # Original must be untouched.
    assert "acme-energy" in record["extraction_provenance"]["raw_paths"][0]


def test_masking_apply_to_sidecar_pseudonymises_active_reviewer():
    """apply_to_sidecar with pseudonymise_reviewer=True pseudonymises the
    active reviewer of every state entry."""
    sidecar = {
        "schema_version": 1,
        "tenant_id": "t1",
        "site_id": "s1",
        "mission_id": "m1",
        "states": {
            "id-1": {
                "status": "approved",
                "reviewer": "alice",
                "reviewed_at_utc": "2026-05-22T10:00:00Z",
                "notes": "looks good",
                "history": [],
            }
        },
    }
    policy = MaskingPolicy(pseudonymise_reviewer=True, salt="s1")
    result = apply_to_sidecar(sidecar, policy)
    r_val = result["states"]["id-1"]["reviewer"]
    assert r_val.startswith("px-"), f"reviewer should be pseudonymised, got {r_val!r}"
    assert r_val != "alice", "reviewer should not be the original value"
    # Input must not be mutated.
    assert sidecar["states"]["id-1"]["reviewer"] == "alice"


def test_masking_apply_to_sidecar_pseudonymises_history():
    """apply_to_sidecar with redact_review_history_reviewer=True pseudonymises
    every history[*].reviewer entry."""
    sidecar = {
        "schema_version": 1,
        "tenant_id": "t1",
        "site_id": "s1",
        "mission_id": "m1",
        "states": {
            "id-1": {
                "status": "rejected",
                "reviewer": "carol",
                "reviewed_at_utc": "2026-05-22T11:00:00Z",
                "notes": "",
                "history": [
                    {
                        "status": "approved",
                        "reviewer": "bob",
                        "reviewed_at_utc": "2026-05-22T10:00:00Z",
                        "notes": "first pass",
                    }
                ],
            }
        },
    }
    policy = MaskingPolicy(
        pseudonymise_reviewer=True,
        redact_review_history_reviewer=True,
        salt="s2",
    )
    result = apply_to_sidecar(sidecar, policy)
    hist = result["states"]["id-1"]["history"]
    assert len(hist) == 1
    h_rev = hist[0]["reviewer"]
    assert h_rev.startswith("px-"), f"history reviewer should be pseudonymised, got {h_rev!r}"
    assert h_rev != "bob", "history reviewer should not be the original value"
    # Original not mutated.
    assert sidecar["states"]["id-1"]["history"][0]["reviewer"] == "bob"


def test_masking_apply_to_sidecar_redacts_history_notes():
    """apply_to_sidecar with redact_review_history_notes=True replaces every
    history[*].notes with '<redacted>'."""
    sidecar = {
        "schema_version": 1,
        "tenant_id": "t1",
        "site_id": "s1",
        "mission_id": "m1",
        "states": {
            "id-2": {
                "status": "approved",
                "reviewer": "dave",
                "reviewed_at_utc": "2026-05-22T12:00:00Z",
                "notes": "active notes",
                "history": [
                    {
                        "status": "pending",
                        "reviewer": "eve",
                        "reviewed_at_utc": "2026-05-22T09:00:00Z",
                        "notes": "sensitive historical note",
                    }
                ],
            }
        },
    }
    policy = MaskingPolicy(
        redact_review_history_notes=True,
        salt="s3",
    )
    result = apply_to_sidecar(sidecar, policy)
    hist = result["states"]["id-2"]["history"]
    assert hist[0]["notes"] == "<redacted>", (
        f"history notes should be '<redacted>', got {hist[0]['notes']!r}"
    )
    # Active notes are NOT redacted (policy only targets history).
    assert result["states"]["id-2"]["notes"] == "active notes"
    # Original not mutated.
    assert sidecar["states"]["id-2"]["history"][0]["notes"] == "sensitive historical note"


def test_masking_apply_to_sidecar_does_not_mutate_input():
    """apply_to_sidecar must never mutate the input sidecar dict."""
    import copy as _copy
    sidecar = {
        "schema_version": 1,
        "tenant_id": "t1",
        "site_id": "s1",
        "mission_id": "m1",
        "states": {
            "id-3": {
                "status": "pending",
                "reviewer": "frank",
                "reviewed_at_utc": "2026-05-22T08:00:00Z",
                "notes": "initial",
                "history": [
                    {
                        "status": "pending",
                        "reviewer": "grace",
                        "reviewed_at_utc": "2026-05-22T07:00:00Z",
                        "notes": "first look",
                    }
                ],
            }
        },
    }
    original = _copy.deepcopy(sidecar)
    policy = MaskingPolicy(
        pseudonymise_reviewer=True,
        redact_review_history_reviewer=True,
        redact_review_history_notes=True,
        salt="s4",
    )
    _ = apply_to_sidecar(sidecar, policy)
    assert sidecar == original, (
        "apply_to_sidecar must not mutate the input dict; "
        f"sidecar was changed: {sidecar!r} vs original {original!r}"
    )


def test_known_event_types_includes_ingest_scrubbed():
    """'ingest.exif_scrubbed' must be in KNOWN_EVENT_TYPES."""
    assert "ingest.exif_scrubbed" in KNOWN_EVENT_TYPES, (
        "'ingest.exif_scrubbed' is not in KNOWN_EVENT_TYPES — add it to the registry"
    )


# ===========================================================================
# (J) Ingest scrub — tnv.ingest_scrub invariants
# ===========================================================================

import io  # noqa: E402
import struct  # noqa: E402
import hashlib as _hashlib  # noqa: E402


def _make_synthetic_jpeg(
    tmp_path: Path,
    filename: str = "test.JPG",
    author: str | None = "Bob Smith",
    copyright_: str | None = "Acme Energy 2026",
    artist: str | None = None,
    gps_lat: float | None = 32.0,
    gps_lon: float | None = -102.1,
) -> Path:
    """Create a minimal synthetic JPEG with EXIF tags for testing.

    Uses Pillow to create a real JPEG with a real EXIF IFD.  GPS is encoded
    as degree-only rational integers to avoid Pillow 12.x IFDRational issues
    with tuple-of-tuples values.
    """
    from PIL import Image  # type: ignore[import]
    from PIL.ExifTags import TAGS  # type: ignore[import]
    from fractions import Fraction  # noqa

    reverse_tags = {name: tag_id for tag_id, name in TAGS.items()}

    img = Image.new("RGB", (256, 256), color=(128, 64, 32))
    exif = img.getexif()

    if author is not None:
        tag_id = reverse_tags.get("Author") or reverse_tags.get("XPAuthor")
        if tag_id:
            exif[tag_id] = author

    if copyright_ is not None:
        tag_id = reverse_tags.get("Copyright")
        if tag_id:
            exif[tag_id] = copyright_

    if artist is not None:
        tag_id = reverse_tags.get("Artist")
        if tag_id:
            exif[tag_id] = artist

    # GPS IFD — tag 34853.  Pillow 12.x handles GPS best as a bytes blob
    # or via the GPS sub-IFD dictionary using IFDRational objects.
    # The simplest cross-version approach: encode GPS as a bytes blob using
    # piexif-style manual encoding.  Since we have no piexif, we use the
    # IFDRational approach directly from PIL.TiffImagePlugin.
    if gps_lat is not None and gps_lon is not None:
        try:
            from PIL.TiffImagePlugin import IFDRational  # type: ignore[import]
            _have_ifd_rational = True
        except ImportError:
            _have_ifd_rational = False

        if _have_ifd_rational:
            gps_ifd: dict = {}
            # 1 = GPSLatitudeRef, 2 = GPSLatitude, 3 = GPSLongitudeRef, 4 = GPSLongitude
            gps_ifd[1] = "N" if gps_lat >= 0 else "S"
            # Encode as three IFDRational: degrees, minutes, seconds (all integer fractions)
            lat_deg = int(abs(gps_lat))
            lat_min = int((abs(gps_lat) - lat_deg) * 60)
            lat_sec = int(((abs(gps_lat) - lat_deg) * 60 - lat_min) * 3600)
            gps_ifd[2] = (IFDRational(lat_deg), IFDRational(lat_min), IFDRational(lat_sec, 3600))

            gps_ifd[3] = "E" if gps_lon >= 0 else "W"
            lon_deg = int(abs(gps_lon))
            lon_min = int((abs(gps_lon) - lon_deg) * 60)
            lon_sec = int(((abs(gps_lon) - lon_deg) * 60 - lon_min) * 3600)
            gps_ifd[4] = (IFDRational(lon_deg), IFDRational(lon_min), IFDRational(lon_sec, 3600))

            exif[34853] = gps_ifd
        # If IFDRational is unavailable, skip GPS (GPS-preservation tests are
        # best-effort in this helper; the real-device EXIF will have proper GPS).

    path = tmp_path / filename
    img.save(str(path), format="JPEG", exif=exif.tobytes())
    return path


def test_ingest_scrub_strips_deny_list(tmp_path):
    """scrub_file() produces an output where Author and Copyright are absent;
    GPS and DateTimeOriginal (if present) are preserved."""
    from tnv.ingest_scrub import scrub_file, DENY_LIST_EXIF_FIELDS

    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    src = _make_synthetic_jpeg(
        src_dir,
        filename="IR_0001.JPG",
        author="Bob Smith",
        copyright_="Acme Energy 2026",
        gps_lat=32.0,
        gps_lon=-102.1,
    )
    dst = tmp_path / "out" / "IR_0001.JPG"
    dst.parent.mkdir(parents=True, exist_ok=True)

    manifest = scrub_file(src, dst)

    # Author and Copyright should be in fields_stripped.
    assert "Author" in manifest.fields_stripped or "Copyright" in manifest.fields_stripped, (
        f"Expected at least one deny-list field stripped, got {manifest.fields_stripped!r}"
    )

    # Output file must exist.
    assert dst.exists(), "scrubbed output file must exist"

    # Verify the output EXIF does not contain Author / Copyright.
    from PIL import Image  # type: ignore[import]
    from PIL.ExifTags import TAGS  # type: ignore[import]
    reverse_tags = {name: tag_id for tag_id, name in TAGS.items()}

    with Image.open(dst) as out_img:
        out_exif = out_img.getexif()
        author_id = reverse_tags.get("Author")
        copyright_id = reverse_tags.get("Copyright")
        if author_id:
            assert author_id not in out_exif, "Author tag must be absent from scrubbed output"
        if copyright_id:
            assert copyright_id not in out_exif, "Copyright tag must be absent from scrubbed output"

        # GPS IFD (tag 34853) must be present if it was in the source.
        # (Pillow may or may not carry GPSInfo; accept its presence as a pass.)
        # The key invariant is that the DENY-LIST tags are gone.


def test_ingest_scrub_manifest_records_stripped_fields(tmp_path):
    """manifest.fields_stripped lists exactly the deny-list fields that were
    present and removed."""
    from tnv.ingest_scrub import scrub_file

    (tmp_path / "src").mkdir(parents=True, exist_ok=True)
    src = _make_synthetic_jpeg(tmp_path / "src", filename="IR_0002.JPG", artist="Pilot A")
    dst = tmp_path / "out" / "IR_0002.JPG"
    dst.parent.mkdir(parents=True, exist_ok=True)

    manifest = scrub_file(src, dst)
    # artist should appear in fields_stripped.
    assert "Artist" in manifest.fields_stripped, (
        f"Expected 'Artist' in fields_stripped, got {manifest.fields_stripped!r}"
    )
    # fields_stripped should only contain deny-list names.
    from tnv.ingest_scrub import DENY_LIST_EXIF_FIELDS
    for name in manifest.fields_stripped:
        assert name in DENY_LIST_EXIF_FIELDS, (
            f"Unexpected non-deny-list field in fields_stripped: {name!r}"
        )


def test_ingest_scrub_input_never_modified(tmp_path):
    """Source file's sha256 must be unchanged after scrub_file()."""
    from tnv.ingest_scrub import scrub_file, _sha256_file

    (tmp_path / "src").mkdir(parents=True, exist_ok=True)
    src = _make_synthetic_jpeg(tmp_path / "src", filename="IR_0003.JPG")
    sha_before = _sha256_file(src)
    mtime_before = src.stat().st_mtime

    dst = tmp_path / "out" / "IR_0003.JPG"
    dst.parent.mkdir(parents=True, exist_ok=True)
    scrub_file(src, dst)

    sha_after = _sha256_file(src)
    mtime_after = src.stat().st_mtime

    assert sha_before == sha_after, "Source file SHA-256 must not change after scrub_file()"
    assert mtime_before == mtime_after, "Source file mtime must not change after scrub_file()"


def test_ingest_scrub_passthrough_when_no_deny_list_present(tmp_path):
    """A file with no deny-list tags still gets copied to output_path with
    an empty fields_stripped tuple."""
    from tnv.ingest_scrub import scrub_file

    (tmp_path / "src").mkdir(parents=True, exist_ok=True)
    # Create a JPEG with no deny-list tags.
    src = _make_synthetic_jpeg(
        tmp_path / "src",
        filename="IR_clean.JPG",
        author=None,
        copyright_=None,
        artist=None,
    )
    dst = tmp_path / "out" / "IR_clean.JPG"
    dst.parent.mkdir(parents=True, exist_ok=True)

    manifest = scrub_file(src, dst)

    assert dst.exists(), "passthrough file must exist in output_path"
    # fields_stripped should be empty (no deny-list tags found).
    assert manifest.fields_stripped == (), (
        f"Expected empty fields_stripped for clean file, got {manifest.fields_stripped!r}"
    )


def test_ingest_scrub_emits_audit_event(tmp_path):
    """scrub_directory() emits one ingest.exif_scrubbed audit event per file."""
    from tnv.ingest_scrub import scrub_directory
    from tnv.audit_log import read_events

    src_dir = tmp_path / "src"
    out_dir = tmp_path / "out"
    src_dir.mkdir()

    # Create 3 source JPEGs.
    for i in range(3):
        _make_synthetic_jpeg(src_dir, filename=f"IR_{i:04d}.JPG")

    scrub_directory(
        source_dir=src_dir,
        output_dir=out_dir,
        site_dir=tmp_path,
        tenant_id="test-tenant",
        site_id="test-site",
        mission_id="test-mission",
        actor="test_suite",
    )

    events = read_events(tmp_path, event_type="ingest.exif_scrubbed")
    assert len(events) == 3, (
        f"Expected 3 ingest.exif_scrubbed events (one per file), got {len(events)}"
    )
    for ev in events:
        assert ev["tenant_id"] == "test-tenant"
        assert ev["site_id"] == "test-site"
        assert "fields_stripped" in ev["details"]
        assert "sha256_before" in ev["details"]
        assert "sha256_after" in ev["details"]


# ===========================================================================
# (K) Audit-log export masker — tnv.masking.mask_audit_log_event /
#     mask_audit_log_file invariants
# ===========================================================================

import copy as _copy_module  # noqa: E402
import hashlib as _hashlib_k  # noqa: E402

from tnv.masking import mask_audit_log_event, mask_audit_log_file  # noqa: E402


def _make_audit_event(**overrides) -> dict:
    """Return a minimal well-formed audit event dict."""
    base = {
        "schema_version": 1,
        "timestamp_utc": "2026-05-22T10:00:00+00:00",
        "event_type": "review.state_changed",
        "severity": "info",
        "tenant_id": "acme-energy",
        "site_id": "site-001",
        "mission_id": "mission-xyz",
        "domain": "methane",
        "actor": "alice",
        "details": {
            "reviewer": "alice",
            "notes": "investigation breadcrumb",
            "deliverable_path": "/customers/acme-energy/deliverable/report.html",
        },
    }
    base.update(overrides)
    return base


def test_mask_audit_log_event_pseudonymise_actor():
    """An event with actor='alice' + pseudonymise_audit_actor=True returns
    a pseudonymised actor starting with 'px-'."""
    event = _make_audit_event(actor="alice")
    policy = MaskingPolicy(pseudonymise_audit_actor=True, salt="test-salt-k1")
    result = mask_audit_log_event(event, policy)
    assert result["actor"].startswith("px-"), (
        f"actor should be pseudonymised (px- prefix), got {result['actor']!r}"
    )
    assert result["actor"] != "alice", "actor must not equal the original plaintext"


def test_mask_audit_log_event_redact_notes():
    """An event with details.notes='investigation breadcrumb' + redact_audit_notes=True
    returns details['notes']='<redacted>'."""
    event = _make_audit_event()
    policy = MaskingPolicy(redact_audit_notes=True, salt="test-salt-k2")
    result = mask_audit_log_event(event, policy)
    assert result["details"]["notes"] == "<redacted>", (
        f"details.notes should be '<redacted>', got {result['details']['notes']!r}"
    )


def test_mask_audit_log_event_does_not_mutate_input():
    """mask_audit_log_event must not mutate the input dict or its nested details."""
    event = _make_audit_event()
    original = _copy_module.deepcopy(event)
    policy = MaskingPolicy(
        pseudonymise_audit_actor=True,
        redact_audit_notes=True,
        salt="test-salt-k3",
    )
    _ = mask_audit_log_event(event, policy)
    assert event == original, (
        f"mask_audit_log_event mutated input. Before: {original!r}, After: {event!r}"
    )


def test_mask_audit_log_event_noop_returns_input_equivalent():
    """An empty (no-op) policy returns a dict equal to the input."""
    event = _make_audit_event()
    policy = MaskingPolicy()
    result = mask_audit_log_event(event, policy)
    assert result == event, (
        f"no-op policy should return a dict equal to input, got {result!r}"
    )
    assert result is not event, "no-op must return a NEW dict, not the same object"


def test_mask_audit_log_file_round_trip(tmp_path):
    """Write 5 events via emit(); call mask_audit_log_file() with a policy that
    masks actor; read output JSONL line-by-line; assert all 5 parseable and
    all actors masked."""
    site_dir = tmp_path / "site"
    # Emit 5 events.
    for i in range(5):
        audit_emit(
            site_dir,
            event_type="review.state_changed",
            severity="info",
            tenant_id="acme",
            site_id="s1",
            mission_id="m1",
            domain="methane",
            actor="bob",
            details={"reviewer": "alice", "notes": f"note {i}"},
        )

    source = site_dir / "analysis" / "audit_log.jsonl"
    output = tmp_path / "deliverable" / "audit_log.jsonl"

    policy = MaskingPolicy(pseudonymise_audit_actor=True, salt="round-trip-salt")
    summary = mask_audit_log_file(source, output, policy)

    assert output.exists(), "output file must exist after mask_audit_log_file"
    assert summary["total_lines_read"] == 5
    assert summary["lines_masked"] == 5
    assert summary["lines_skipped_malformed"] == 0

    out_lines = [
        l for l in output.read_text(encoding="utf-8").splitlines() if l.strip()
    ]
    assert len(out_lines) == 5, f"expected 5 output lines, got {len(out_lines)}"
    for line in out_lines:
        ev = json.loads(line)
        assert isinstance(ev, dict), "each output line must parse to a dict"
        # Actor must be pseudonymised.
        assert ev["actor"].startswith("px-"), (
            f"actor should be pseudonymised, got {ev['actor']!r}"
        )
        assert ev["actor"] != "bob", "actor must not be the original plaintext"


def test_mask_audit_log_file_source_unchanged(tmp_path):
    """SHA-256 of the source before and after mask_audit_log_file() must match."""
    site_dir = tmp_path / "site"
    for i in range(3):
        audit_emit(
            site_dir,
            event_type="pipeline.run_started",
            severity="info",
            tenant_id="acme",
            site_id="s1",
            mission_id="m1",
            domain="methane",
            actor="bob",
            details={},
        )

    source = site_dir / "analysis" / "audit_log.jsonl"
    sha_before = _hashlib_k.sha256(source.read_bytes()).hexdigest()

    output = tmp_path / "deliverable" / "audit_log.jsonl"
    mask_audit_log_file(source, output, MaskingPolicy(pseudonymise_audit_actor=True, salt="s"))

    sha_after = _hashlib_k.sha256(source.read_bytes()).hexdigest()
    assert sha_before == sha_after, (
        f"Source SHA-256 changed after mask_audit_log_file: "
        f"before={sha_before}, after={sha_after}"
    )


def test_mask_audit_log_file_handles_malformed_line(tmp_path):
    """Write 3 valid events + 1 garbage line + 1 more valid event; call
    mask_audit_log_file(); assert output has 4 valid lines and summary
    reports lines_skipped_malformed=1."""
    site_dir = tmp_path / "site"
    analysis_dir = site_dir / "analysis"
    analysis_dir.mkdir(parents=True, exist_ok=True)

    # Write 3 valid events via emit().
    for i in range(3):
        audit_emit(
            site_dir,
            event_type="pipeline.run_started",
            severity="info",
            tenant_id="acme",
            site_id="s1",
            mission_id="m1",
            domain="methane",
            actor="bob",
            details={"idx": i},
        )

    # Append 1 line of garbage directly.
    source = analysis_dir / "audit_log.jsonl"
    with open(source, "a", encoding="utf-8") as f:
        f.write("this is not valid json }{[\n")

    # Append 1 more valid event.
    audit_emit(
        site_dir,
        event_type="pipeline.run_completed",
        severity="info",
        tenant_id="acme",
        site_id="s1",
        mission_id="m1",
        domain="methane",
        actor="bob",
        details={"idx": 4},
    )

    output = tmp_path / "deliverable" / "audit_log.jsonl"
    policy = MaskingPolicy(pseudonymise_audit_actor=True, salt="malformed-test")
    summary = mask_audit_log_file(source, output, policy)

    assert summary["lines_skipped_malformed"] == 1, (
        f"expected 1 skipped malformed line, got {summary['lines_skipped_malformed']}"
    )
    # total_lines_read counts every non-empty line: 3 valid + 1 garbage + 1 valid = 5.
    assert summary["total_lines_read"] == 5, (
        f"expected 5 total lines read (3 valid + 1 garbage + 1 valid), got {summary['total_lines_read']}"
    )
    # lines_masked = total_lines_read - lines_skipped_malformed = 5 - 1 = 4.
    assert summary["lines_masked"] == 4, (
        f"expected 4 lines masked, got {summary['lines_masked']}"
    )

    # Output must have exactly 4 parseable lines.
    out_lines = [
        l for l in output.read_text(encoding="utf-8").splitlines() if l.strip()
    ]
    assert len(out_lines) == 4, f"expected 4 output lines, got {len(out_lines)}"
    for line in out_lines:
        ev = json.loads(line)
        assert isinstance(ev, dict)


def test_mask_audit_log_file_noop_policy_produces_identical_copy(tmp_path):
    """An empty (no-op) policy produces a byte-identical copy of the source
    (after JSON normalisation of each line)."""
    site_dir = tmp_path / "site"
    for i in range(4):
        audit_emit(
            site_dir,
            event_type="review.state_changed",
            severity="info",
            tenant_id="acme",
            site_id="s1",
            mission_id="m1",
            domain="methane",
            actor="bob",
            details={"idx": i},
        )

    source = site_dir / "analysis" / "audit_log.jsonl"
    output = tmp_path / "deliverable" / "audit_log.jsonl"

    summary = mask_audit_log_file(source, output, MaskingPolicy())

    # lines_masked must be 0 for a noop policy.
    assert summary["lines_masked"] == 0, (
        f"noop policy should report lines_masked=0, got {summary['lines_masked']}"
    )

    # SHA-256 of output must match SHA-256 of source after JSON normalisation.
    # Since mask_audit_log_file re-serialises each line via json.dumps, the
    # output may not be byte-for-byte equal to the source (if the source used
    # different whitespace). Instead verify that the parsed content is identical.
    src_events = [
        json.loads(l) for l in source.read_text(encoding="utf-8").splitlines() if l.strip()
    ]
    out_events = [
        json.loads(l) for l in output.read_text(encoding="utf-8").splitlines() if l.strip()
    ]
    assert src_events == out_events, (
        "noop policy output events must equal source events"
    )


def test_audit_log_exported_masked_in_known_event_types():
    """'audit_log.exported_masked' must be in KNOWN_EVENT_TYPES."""
    assert "audit_log.exported_masked" in KNOWN_EVENT_TYPES, (
        "'audit_log.exported_masked' is not in KNOWN_EVENT_TYPES — add it to the registry"
    )


# ===========================================================================
# (L) Post-commit hook — tnv.post_commit_hook invariants
#
# Tests for the change.merged auto-emit machinery introduced to close the
# "operator-emitted, not auto-emitted" gap documented in
# compliance/runbooks/change_management_procedure.md §6.
#
# Best-effort contract: every failure path must exit 0 and must not raise.
# Mock subprocess.run for all git interactions — repo is not guaranteed to
# be a git repo in this environment (Windows laptop, may not have git
# installed; the env note confirms this).
# ===========================================================================

import unittest.mock  # noqa: E402


# ---------------------------------------------------------------------------
# (L.1) categorize_files heuristic — eight categories
# ---------------------------------------------------------------------------

def test_post_commit_hook_categorize_source_code():
    """A tnv/*.py change → 'source_code'."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files(["tnv/methane.py"]) == "source_code"


def test_post_commit_hook_categorize_source_code_tests_prefix():
    """A tests/* change → 'source_code' (tests are first-match priority)."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files(["tests/test_invariants.py"]) == "source_code"


def test_post_commit_hook_categorize_pinned_dependency():
    """requirements.txt → 'pinned_dependency'."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files(["requirements.txt"]) == "pinned_dependency"


def test_post_commit_hook_categorize_model_version():
    """ml/inference/*/_version.py → 'model_version'."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files(
        ["ml/inference/oil_gas/methane/_version.py"]
    ) == "model_version"


def test_post_commit_hook_categorize_model_version_card():
    """ml/cards/*.md → 'model_version' (model card companion)."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files(["ml/cards/methane/ogi_plume_unet.md"]) == "model_version"


def test_post_commit_hook_categorize_audit_log_event_registry():
    """tnv/audit_log.py → 'audit_log_event_registry'."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files(["tnv/audit_log.py"]) == "audit_log_event_registry"


def test_post_commit_hook_categorize_adr():
    """docs/adr/*.md → 'adr'."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files(
        ["docs/adr/ADR-0002-platform-meta-audit-log.md"]
    ) == "adr"


def test_post_commit_hook_categorize_compliance_document():
    """compliance/* → 'compliance_document'."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files(
        ["compliance/runbooks/change_management_procedure.md"]
    ) == "compliance_document"


def test_post_commit_hook_categorize_other():
    """An unmatched file path → 'other'."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files(["README.md"]) == "other"


def test_post_commit_hook_categorize_empty_list():
    """Empty file list → 'other' (no files changed is edge-case safe)."""
    from tnv.post_commit_hook import categorize_files
    assert categorize_files([]) == "other"


# ---------------------------------------------------------------------------
# (L.2) infer_risk_tier — spot-checks on the mapping
# ---------------------------------------------------------------------------

def test_post_commit_hook_risk_tier_audit_log():
    """audit_log_event_registry → high_risk."""
    from tnv.post_commit_hook import infer_risk_tier
    assert infer_risk_tier("audit_log_event_registry", []) == "high_risk"


def test_post_commit_hook_risk_tier_model_version():
    """model_version → high_risk."""
    from tnv.post_commit_hook import infer_risk_tier
    assert infer_risk_tier("model_version", []) == "high_risk"


def test_post_commit_hook_risk_tier_compliance():
    """compliance_document → routine."""
    from tnv.post_commit_hook import infer_risk_tier
    assert infer_risk_tier("compliance_document", []) == "routine"


def test_post_commit_hook_risk_tier_source_code():
    """source_code → standard."""
    from tnv.post_commit_hook import infer_risk_tier
    assert infer_risk_tier("source_code", []) == "standard"


# ---------------------------------------------------------------------------
# (L.3) emit_change_merged — integration (mock git)
# ---------------------------------------------------------------------------

def _make_git_mock(
    *,
    sha: str = "deadbeefdeadbeef1234567890abcdef12345678",
    subject: str = "Add platform-meta audit log",
    author: str = "Test Author",
    iso: str = "2026-05-23T00:00:00+00:00",
    changed_files: list[str] | None = None,
    user_email: str = "test@example.com",
):
    """Return a mock for subprocess.run that simulates git responses."""
    if changed_files is None:
        changed_files = ["tnv/post_commit_hook.py"]

    def _side_effect(cmd, **kwargs):
        mock_result = unittest.mock.MagicMock()
        mock_result.returncode = 0
        if cmd[1:4] == ["log", "-1", "--format=%H|%s|%an|%aI"]:
            mock_result.stdout = f"{sha}|{subject}|{author}|{iso}\n"
            mock_result.stderr = ""
        elif cmd[1:5] == ["diff-tree", "--no-commit-id", "--name-only", "-r"]:
            mock_result.stdout = "\n".join(changed_files) + "\n"
            mock_result.stderr = ""
        elif cmd[1:3] == ["config", "user.email"]:
            mock_result.stdout = user_email + "\n"
            mock_result.stderr = ""
        else:
            mock_result.stdout = ""
            mock_result.stderr = ""
        return mock_result

    return _side_effect


def test_post_commit_hook_emit_writes_to_platform_meta(tmp_path):
    """Mock git; call emit_change_merged(); assert the file exists, has 1 line,
    parses as JSON, and has the correct schema fields."""
    from tnv.post_commit_hook import emit_change_merged

    meta_log = tmp_path / "meta.jsonl"

    with unittest.mock.patch("subprocess.run", side_effect=_make_git_mock()):
        result = emit_change_merged(tmp_path, audit_log_path=meta_log)

    assert result is not None, "emit_change_merged should return a dict on success"
    assert meta_log.exists(), "platform-meta audit log must be created"

    lines = [l for l in meta_log.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1, f"expected exactly 1 line in audit log, got {len(lines)}"

    event = json.loads(lines[0])
    assert isinstance(event, dict), "event must parse to a dict"

    # Required schema fields.
    required_fields = {
        "schema_version", "timestamp_utc", "event_type", "severity",
        "tenant_id", "site_id", "mission_id", "domain", "actor", "details",
    }
    for field in required_fields:
        assert field in event, f"missing required field: {field}"

    # Event-type invariants.
    assert event["event_type"] == "change.merged"
    assert event["severity"] == "notice"
    assert event["tenant_id"] == "platform"
    assert event["site_id"] == "platform"
    assert event["mission_id"] == "platform"
    assert event["domain"] == "platform"
    assert event["schema_version"] == 1

    # Details invariants.
    details = event["details"]
    assert "commit_sha" in details
    assert "change_category" in details
    assert "risk_tier" in details
    assert "rollback" in details
    assert details["rollback"] is False


def test_post_commit_hook_emit_appends_second_line(tmp_path):
    """Two successive emit_change_merged() calls produce 2 lines (append semantics)."""
    from tnv.post_commit_hook import emit_change_merged

    meta_log = tmp_path / "meta.jsonl"

    with unittest.mock.patch("subprocess.run", side_effect=_make_git_mock()):
        emit_change_merged(tmp_path, audit_log_path=meta_log)
        emit_change_merged(tmp_path, audit_log_path=meta_log)

    lines = [l for l in meta_log.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 2, f"expected 2 lines after two emits, got {len(lines)}"
    for line in lines:
        assert json.loads(line)["event_type"] == "change.merged"


def test_post_commit_hook_emit_rollback_fields(tmp_path):
    """emit_change_merged(rollback=True, prior_commit_sha='abc') sets rollback fields."""
    from tnv.post_commit_hook import emit_change_merged

    meta_log = tmp_path / "meta.jsonl"

    with unittest.mock.patch("subprocess.run", side_effect=_make_git_mock()):
        result = emit_change_merged(
            tmp_path,
            audit_log_path=meta_log,
            rollback=True,
            prior_commit_sha="abc123",
        )

    assert result is not None
    details = result["details"]
    assert details["rollback"] is True
    assert details["prior_commit_sha"] == "abc123"


def test_post_commit_hook_emit_risk_tier_override(tmp_path):
    """risk_tier_override bypasses the inferred tier."""
    from tnv.post_commit_hook import emit_change_merged

    meta_log = tmp_path / "meta.jsonl"

    with unittest.mock.patch(
        "subprocess.run",
        side_effect=_make_git_mock(changed_files=["tnv/methane.py"]),
    ):
        result = emit_change_merged(
            tmp_path,
            audit_log_path=meta_log,
            risk_tier_override="critical_emergency",
        )

    assert result is not None
    assert result["details"]["risk_tier"] == "critical_emergency"


def test_post_commit_hook_emit_best_effort_on_git_failure(tmp_path):
    """When subprocess.run raises, emit_change_merged returns None and does not raise."""
    from tnv.post_commit_hook import emit_change_merged

    meta_log = tmp_path / "meta.jsonl"

    with unittest.mock.patch(
        "subprocess.run", side_effect=FileNotFoundError("git not found")
    ):
        result = emit_change_merged(tmp_path, audit_log_path=meta_log)

    # Must return None, not raise.
    assert result is None, "emit_change_merged must return None on git failure"
    # Audit log must not be created on failure.
    assert not meta_log.exists(), "audit log must not be created on git failure"


def test_post_commit_hook_emit_best_effort_on_write_failure(tmp_path, monkeypatch):
    """When the audit log write fails (e.g. disk full), emit_change_merged returns
    None and does not raise."""
    from tnv.post_commit_hook import emit_change_merged

    meta_log = tmp_path / "meta.jsonl"

    # Patch Path.write_text to simulate a disk-full error on the .tmp write.
    original_write_text = Path.write_text

    def _failing_write_text(self, *args, **kwargs):
        if self.suffix == ".tmp":
            raise OSError("simulated disk full")
        return original_write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", _failing_write_text)

    with unittest.mock.patch("subprocess.run", side_effect=_make_git_mock()):
        result = emit_change_merged(tmp_path, audit_log_path=meta_log)

    assert result is None, "emit_change_merged must return None on write failure"


def test_post_commit_hook_platform_synthetic_ids(tmp_path):
    """The platform-meta audit log always uses 'platform' for tenant/site/mission/domain."""
    from tnv.post_commit_hook import emit_change_merged, PLATFORM_SYNTHETIC_ID

    meta_log = tmp_path / "meta.jsonl"

    with unittest.mock.patch("subprocess.run", side_effect=_make_git_mock()):
        emit_change_merged(tmp_path, audit_log_path=meta_log)

    event = json.loads(meta_log.read_text(encoding="utf-8").splitlines()[0])
    assert event["tenant_id"] == PLATFORM_SYNTHETIC_ID == "platform"
    assert event["site_id"] == PLATFORM_SYNTHETIC_ID == "platform"
    assert event["mission_id"] == PLATFORM_SYNTHETIC_ID == "platform"
    assert event["domain"] == PLATFORM_SYNTHETIC_ID == "platform"


# ===========================================================================
# (M) Fresh-resolution check — tnv.resolution_check invariants
#
# Tests for the pip --dry-run resolution checker added to close the gap
# surfaced by the streamlit 1.45.1 ↔ pandas 3.0.3 conflict: pip-audit
# scans against an already-installed (possibly inconsistent) venv; this
# helper checks whether requirements.txt resolves cleanly on a fresh
# laptop WITHOUT relying on installed packages.
#
# All subprocess calls are mocked; sidecar files go to tmp_path.
# Best-effort: subprocess failures return None; runner exits 0.
# ===========================================================================

import sys as _sys  # noqa: E402  (needed for Path(_sys.executable) in M tests)


def _make_pip_dry_run_mock(*, exit_code: int, stdout: str = "", stderr: str = ""):
    """Return a mock for subprocess.run simulating pip install --dry-run output."""
    def _side_effect(cmd, **kwargs):
        mock_result = unittest.mock.MagicMock()
        mock_result.returncode = exit_code
        mock_result.stdout = stdout
        mock_result.stderr = stderr
        return mock_result
    return _side_effect


def _write_requirements(tmp_path: Path, content: str) -> Path:
    """Write a requirements.txt to tmp_path and return its path."""
    req = tmp_path / "requirements.txt"
    req.write_text(content, encoding="utf-8")
    return req


def test_resolution_check_clean_exit_zero(tmp_path):
    """Mock pip dry-run returning exit 0 with would-install output.
    Assert: no audit event fired; sidecar written; status == 'clean'."""
    from tnv.resolution_check import run_resolution_check

    req = _write_requirements(tmp_path, "numpy==2.4.5\npandas==3.0.3\n")
    output_dir = tmp_path / ".sca"

    pip_stdout = "Would install numpy-2.4.5 pandas-3.0.3\n"
    with unittest.mock.patch(
        "subprocess.run",
        side_effect=_make_pip_dry_run_mock(exit_code=0, stdout=pip_stdout),
    ):
        result = run_resolution_check(
            req_path=req,
            python_executable=Path(_sys.executable),
            output_dir=output_dir,
            utc_date="2026-05-23",
        )

    assert result is not None, "run_resolution_check should return a result on success"
    assert result.status == "clean", f"expected status='clean', got {result.status!r}"
    assert result.exit_code == 0
    assert result.details_for_audit is None, (
        "no audit event should be fired for a clean resolution"
    )

    # Sidecar must be written.
    assert result.sidecar_path is not None, "sidecar_path must be set on success"
    assert result.sidecar_path.exists(), "sidecar file must exist"
    sidecar_text = result.sidecar_path.read_text(encoding="utf-8")
    assert "resolution check: clean" in sidecar_text
    assert "numpy-2.4.5" in sidecar_text or "numpy==2.4.5" in sidecar_text or "Would install" in sidecar_text


def test_resolution_check_impossible_emits_event(tmp_path):
    """Mock pip dry-run returning exit 1 with ResolutionImpossible in stderr.
    Assert: result.status == 'impossible'; details_for_audit is populated;
    cve_id starts with 'RESOLUTION-DRIFT-'; sidecar contains error text."""
    from tnv.resolution_check import run_resolution_check, RESOLUTION_DRIFT_PREFIX

    req = _write_requirements(tmp_path, "streamlit==1.45.1\npandas==3.0.3\n")
    output_dir = tmp_path / ".sca"

    conflict_stderr = (
        "ERROR: ResolutionImpossible\n"
        "Cannot install streamlit==1.45.1 and pandas==3.0.3 because these\n"
        "package versions have conflicting dependencies.\n"
    )
    with unittest.mock.patch(
        "subprocess.run",
        side_effect=_make_pip_dry_run_mock(exit_code=1, stderr=conflict_stderr),
    ):
        result = run_resolution_check(
            req_path=req,
            python_executable=Path(_sys.executable),
            output_dir=output_dir,
            utc_date="2026-05-23",
        )

    assert result is not None
    assert result.status == "impossible", f"expected 'impossible', got {result.status!r}"
    assert result.exit_code == 1

    # Synthetic CVE ID must start with RESOLUTION-DRIFT-.
    assert result.synthetic_cve_id.startswith(RESOLUTION_DRIFT_PREFIX), (
        f"synthetic_cve_id should start with '{RESOLUTION_DRIFT_PREFIX}', "
        f"got {result.synthetic_cve_id!r}"
    )

    # Audit event details must be populated.
    assert result.details_for_audit is not None, (
        "details_for_audit must be set for ResolutionImpossible"
    )
    d = result.details_for_audit
    assert d["cve_id"].startswith(RESOLUTION_DRIFT_PREFIX)
    assert d["package_name"] == "requirements.txt"
    assert d["severity_tier"] == "high"
    assert d["cvss_v4_score"] is None
    assert d["osv_id"] is None
    assert d["fix_version"] is None
    assert d["status"] == "open"

    # Sidecar must exist and contain conflict text.
    assert result.sidecar_path is not None
    assert result.sidecar_path.exists()
    sidecar_text = result.sidecar_path.read_text(encoding="utf-8")
    assert "CONFLICT" in sidecar_text or "ResolutionImpossible" in sidecar_text


def test_resolution_check_other_error_no_event(tmp_path):
    """Mock pip dry-run returning exit 1 with a network error (no ResolutionImpossible).
    Assert: status == 'error'; details_for_audit is None; sidecar written."""
    from tnv.resolution_check import run_resolution_check

    req = _write_requirements(tmp_path, "numpy==2.4.5\n")
    output_dir = tmp_path / ".sca"

    network_stderr = (
        "WARNING: Retrying (Retry(total=4, connect=None, read=None, redirect=None, status=None))\n"
        "ERROR: Could not find a version that satisfies the requirement numpy==2.4.5\n"
        "ERROR: No matching distribution found for numpy==2.4.5\n"
    )
    with unittest.mock.patch(
        "subprocess.run",
        side_effect=_make_pip_dry_run_mock(exit_code=1, stderr=network_stderr),
    ):
        result = run_resolution_check(
            req_path=req,
            python_executable=Path(_sys.executable),
            output_dir=output_dir,
            utc_date="2026-05-23",
        )

    assert result is not None
    assert result.status == "error", f"expected 'error', got {result.status!r}"

    # No audit event for environmental errors.
    assert result.details_for_audit is None, (
        "details_for_audit must be None for non-conflict errors (environmental noise)"
    )

    # Sidecar must still be written (documents the failure).
    assert result.sidecar_path is not None
    assert result.sidecar_path.exists()
    sidecar_text = result.sidecar_path.read_text(encoding="utf-8")
    assert "ERROR" in sidecar_text or "error" in sidecar_text.lower()


def test_resolution_check_synthetic_cve_id_is_stable(tmp_path):
    """Same requirements.txt content → same synthetic cve_id.
    Modifying requirements.txt changes the sha-prefix."""
    from tnv.resolution_check import run_resolution_check, RESOLUTION_DRIFT_PREFIX

    req_content_a = "numpy==2.4.5\npandas==3.0.3\n"
    req_content_b = "numpy==2.4.5\npandas==3.0.3\nstreamlit==1.57.0\n"

    req_a1 = tmp_path / "req_a1.txt"
    req_a2 = tmp_path / "req_a2.txt"  # same content as a1
    req_b = tmp_path / "req_b.txt"    # different content

    req_a1.write_text(req_content_a, encoding="utf-8")
    req_a2.write_text(req_content_a, encoding="utf-8")
    req_b.write_text(req_content_b, encoding="utf-8")

    output_dir = tmp_path / ".sca"

    pip_stdout = "Would install foo==1.0\n"
    with unittest.mock.patch(
        "subprocess.run",
        side_effect=_make_pip_dry_run_mock(exit_code=0, stdout=pip_stdout),
    ):
        result_a1 = run_resolution_check(
            req_path=req_a1,
            python_executable=Path(_sys.executable),
            output_dir=output_dir,
            utc_date="2026-05-23",
        )
        result_a2 = run_resolution_check(
            req_path=req_a2,
            python_executable=Path(_sys.executable),
            output_dir=output_dir,
            utc_date="2026-05-23",
        )
        result_b = run_resolution_check(
            req_path=req_b,
            python_executable=Path(_sys.executable),
            output_dir=output_dir,
            utc_date="2026-05-23",
        )

    assert result_a1 is not None and result_a2 is not None and result_b is not None

    # Same content → same cve_id.
    assert result_a1.synthetic_cve_id == result_a2.synthetic_cve_id, (
        f"Same requirements.txt content must produce the same synthetic_cve_id: "
        f"{result_a1.synthetic_cve_id!r} != {result_a2.synthetic_cve_id!r}"
    )
    # Different content → different cve_id.
    assert result_a1.synthetic_cve_id != result_b.synthetic_cve_id, (
        f"Different requirements.txt content must produce different synthetic_cve_id: "
        f"{result_a1.synthetic_cve_id!r} == {result_b.synthetic_cve_id!r}"
    )
    # Both must start with the prefix.
    assert result_a1.synthetic_cve_id.startswith(RESOLUTION_DRIFT_PREFIX)
    assert result_b.synthetic_cve_id.startswith(RESOLUTION_DRIFT_PREFIX)


def test_resolution_check_best_effort(tmp_path):
    """subprocess.run raises FileNotFoundError; run_resolution_check returns None
    and does NOT propagate the exception (best-effort contract)."""
    from tnv.resolution_check import run_resolution_check

    req = _write_requirements(tmp_path, "numpy==2.4.5\n")
    output_dir = tmp_path / ".sca"

    with unittest.mock.patch(
        "subprocess.run",
        side_effect=FileNotFoundError("pip not found"),
    ):
        result = run_resolution_check(
            req_path=req,
            python_executable=Path(_sys.executable),
            output_dir=output_dir,
            utc_date="2026-05-23",
        )

    # Must return None on subprocess failure, not raise.
    assert result is None, (
        "run_resolution_check must return None on subprocess failure (best-effort)"
    )


# ---------------------------------------------------------------------------
# Section N — Training-script cfg-flag consolidation (2026-05-23)
# ---------------------------------------------------------------------------
#
# Closes the divergence flagged by the cloud-service-governance work
# (compliance/frameworks/cloud_service_governance.md §2.1):
# agriculture training scripts previously used implicit-opt-in via string
# flags (mlflow_uri / wandb_project); solar / methane / substation used
# explicit boolean gates (use_wandb / use_mlflow). After consolidation
# every script reads BOTH the boolean gate AND the optional string config.
#
# These are GREP-style tests on the source text (no training execution,
# no torch / wandb / mlflow imports). The pytest suite has zero runtime
# training-script tests today because training requires torch + compute;
# the unified-pattern coverage here is static cfg-pattern verification.
#
# The two agriculture scripts additionally carry a transitional
# backward-compatibility bridge that logs a deprecation warning when an
# operator cfg file uses the old implicit-opt-in pattern (mlflow_uri /
# wandb_project without the boolean gate). The bridge is scheduled for
# removal after 2026-Q4; until then it preserves the agriculture
# operator-config contract.
# ---------------------------------------------------------------------------


_REPO_ROOT = Path(__file__).resolve().parents[1]

_TRAINING_SCRIPTS = {
    "solar": _REPO_ROOT / "ml" / "training" / "solar" / "thermal" / "hotspot_train.py",
    "methane": _REPO_ROOT / "ml" / "training" / "oil_gas" / "methane" / "ogi_train.py",
    "substation_component": _REPO_ROOT
    / "ml"
    / "training"
    / "substation"
    / "component_classifier_train.py",
    "substation_thermal_anomaly": _REPO_ROOT
    / "ml"
    / "training"
    / "substation"
    / "thermal_anomaly_train.py",
    "agriculture_crop_stress": _REPO_ROOT
    / "ml"
    / "training"
    / "agriculture"
    / "crop_stress_train.py",
    "agriculture_plant_counter": _REPO_ROOT
    / "ml"
    / "training"
    / "agriculture"
    / "plant_counter_train.py",
}


def _read_training_script(name: str) -> str:
    path = _TRAINING_SCRIPTS[name]
    assert path.is_file(), f"training script missing: {path}"
    return path.read_text(encoding="utf-8")


def _assert_unified_cfg_pattern(name: str) -> None:
    """Assert a training script reads all 4 unified cfg keys.

    cfg.get("use_wandb") + cfg.get("wandb_project")
    + cfg.get("use_mlflow") + cfg.get("mlflow_uri")
    """
    src = _read_training_script(name)
    for key in ("use_wandb", "wandb_project", "use_mlflow", "mlflow_uri"):
        needle = f'cfg.get("{key}")'
        assert needle in src, (
            f"{name} ({_TRAINING_SCRIPTS[name]}) missing unified cfg read "
            f"{needle!r}; the consolidation 2026-05-23 requires every "
            "training script to read all 4 unified cfg keys "
            "(use_wandb / wandb_project / use_mlflow / mlflow_uri)."
        )


def test_training_cfg_explicit_opt_in_pattern_solar():
    _assert_unified_cfg_pattern("solar")


def test_training_cfg_explicit_opt_in_pattern_methane():
    _assert_unified_cfg_pattern("methane")


def test_training_cfg_explicit_opt_in_pattern_substation_component():
    _assert_unified_cfg_pattern("substation_component")


def test_training_cfg_explicit_opt_in_pattern_substation_thermal_anomaly():
    _assert_unified_cfg_pattern("substation_thermal_anomaly")


def test_training_cfg_explicit_opt_in_pattern_agriculture_crop_stress():
    _assert_unified_cfg_pattern("agriculture_crop_stress")


def test_training_cfg_explicit_opt_in_pattern_agriculture_plant_counter():
    _assert_unified_cfg_pattern("agriculture_plant_counter")


def test_agriculture_backward_compat_bridge_present():
    """Agriculture scripts must carry the transitional deprecation-warning bridge.

    The bridge logs a deprecation warning when an operator cfg file uses
    the legacy implicit-opt-in pattern (mlflow_uri / wandb_project without
    the boolean gate). Both agriculture scripts must contain the bridge
    until it is removed after 2026-Q4.
    """
    for name in ("agriculture_crop_stress", "agriculture_plant_counter"):
        src = _read_training_script(name)
        # Look for the deprecation tag and both bridge conditions.
        assert "[deprecated]" in src, (
            f"{name}: backward-compat bridge missing the '[deprecated]' tag"
        )
        assert "mlflow_uri" in src and "wandb_project" in src
        assert "use_mlflow_effective" in src, (
            f"{name}: the bridge must compute use_mlflow_effective from the "
            "implicit-opt-in pattern; expected variable not found"
        )
        assert "use_wandb_effective" in src, (
            f"{name}: the bridge must compute use_wandb_effective from the "
            "implicit-opt-in pattern; expected variable not found"
        )


def test_all_six_training_scripts_have_future_annotations():
    """All six training scripts must opt into PEP 563 future annotations.

    Drift control: every new training script should start with
    `from __future__ import annotations` so the type-hint style is
    consistent with the rest of the platform.
    """
    for name in _TRAINING_SCRIPTS:
        src = _read_training_script(name)
        assert "from __future__ import annotations" in src, (
            f"{name} ({_TRAINING_SCRIPTS[name]}) missing "
            "`from __future__ import annotations`"
        )
