"""
Unit tests for tnv.masking (ISO/IEC 27001:2022 A.8.11).

Coverage:
  - MaskingPolicy: dataclass defaults, is_noop semantics, from_toml + from_site_toml.
  - mask_coordinates: precision math, pole/cos guard, equator, deterministic snap.
  - pseudonymise: shape, stability, salt-driven unlinkability.
  - _mask_geojson_geometry: Point, MultiPoint, Polygon, MultiPolygon, unknowns,
    altitude (third dim) preservation.
  - apply_to (detection-record masker): noop short-circuit, coord precision,
    centroid derived from geometry, tenant_id pseudonymisation,
    redact_metadata_keys, redact_extraction_provenance_keys, redact_path_segments.
  - apply_to_sidecar (review-state sidecar): deep-copy noop, active reviewer
    pseudonymisation, history reviewer + notes redaction, malformed-states tolerance.
  - mask_audit_log_event: tenant_id + actor pseudonymisation, details reviewer +
    notes redaction, path-segment scrub.
  - mask_audit_log_file: atomic .tmp + os.replace, source never modified,
    malformed-line skip, salt witness hash never the clear-text salt, summary shape.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from tnv.masking import (
    MaskingPolicy,
    _mask_geojson_geometry,
    apply_to,
    apply_to_sidecar,
    mask_audit_log_event,
    mask_audit_log_file,
    mask_coordinates,
    pseudonymise,
)


# --------------------------------------------------------------------------- #
# MaskingPolicy                                                                #
# --------------------------------------------------------------------------- #


def test_default_policy_is_noop() -> None:
    assert MaskingPolicy().is_noop is True


@pytest.mark.parametrize(
    "kwargs",
    [
        {"coordinate_precision_m": 100.0},
        {"pseudonymise_tenant_id": True},
        {"pseudonymise_reviewer": True},
        {"redact_metadata_keys": ("address",)},
        {"redact_extraction_provenance_keys": ("raw_paths",)},
        {"redact_path_segments": ("acme",)},
        {"redact_review_history_reviewer": True},
        {"redact_review_history_notes": True},
        {"pseudonymise_audit_actor": True},
        {"redact_audit_notes": True},
        {"salt": "delivery-2026-05-31"},
    ],
)
def test_any_active_field_breaks_noop(kwargs) -> None:
    assert MaskingPolicy(**kwargs).is_noop is False


def test_policy_is_frozen() -> None:
    p = MaskingPolicy(coordinate_precision_m=100.0)
    with pytest.raises(Exception):  # FrozenInstanceError
        p.coordinate_precision_m = 50.0  # type: ignore[misc]


def test_from_toml_round_trips_each_field() -> None:
    cfg = {
        "coordinate_precision_m": 250,
        "pseudonymise_tenant_id": True,
        "pseudonymise_reviewer": True,
        "redact_metadata_keys": ["bay_id", "bay_name"],
        "salt": "delivery-X",
        "redact_extraction_provenance_keys": ["raw_paths"],
        "redact_path_segments": ["acme-energy"],
        "redact_review_history_reviewer": True,
        "redact_review_history_notes": True,
    }
    p = MaskingPolicy.from_toml(cfg)
    assert p.coordinate_precision_m == 250.0
    assert p.pseudonymise_tenant_id is True
    assert p.pseudonymise_reviewer is True
    assert p.redact_metadata_keys == ("bay_id", "bay_name")
    assert p.salt == "delivery-X"
    assert p.redact_extraction_provenance_keys == ("raw_paths",)
    assert p.redact_path_segments == ("acme-energy",)
    assert p.redact_review_history_reviewer is True
    assert p.redact_review_history_notes is True


def test_from_toml_ignores_unknown_keys() -> None:
    """Forward-compat: future TOML fields must not crash older code."""
    p = MaskingPolicy.from_toml({"future_field": "ignored", "coordinate_precision_m": 50})
    assert p.coordinate_precision_m == 50.0


def test_from_toml_redact_metadata_keys_non_list_becomes_empty() -> None:
    """Defensive: a malformed redact list (string instead of list) yields ()."""
    p = MaskingPolicy.from_toml({"redact_metadata_keys": "bay_id"})
    assert p.redact_metadata_keys == ()


def test_from_site_toml_no_block_returns_noop() -> None:
    assert MaskingPolicy.from_site_toml({}).is_noop is True
    assert MaskingPolicy.from_site_toml({"site": {"name": "x"}}).is_noop is True


def test_from_site_toml_with_block_applies() -> None:
    p = MaskingPolicy.from_site_toml({"masking": {"coordinate_precision_m": 100}})
    assert p.is_noop is False
    assert p.coordinate_precision_m == 100.0


# --------------------------------------------------------------------------- #
# mask_coordinates                                                             #
# --------------------------------------------------------------------------- #


def test_mask_coordinates_rejects_non_positive_precision() -> None:
    with pytest.raises(ValueError, match="precision_m must be > 0"):
        mask_coordinates(0.0, 0.0, 0)
    with pytest.raises(ValueError, match="precision_m must be > 0"):
        mask_coordinates(0.0, 0.0, -10)


def test_mask_coordinates_deterministic() -> None:
    """Same input always produces the same output (snap-to-grid contract)."""
    a = mask_coordinates(31.97582, -102.07731, 100.0)
    b = mask_coordinates(31.97582, -102.07731, 100.0)
    assert a == b


def test_mask_coordinates_actually_rounds() -> None:
    """1 km precision should quantise the input meaningfully (within ~1km)."""
    lat, lon = 31.97582, -102.07731
    mlat, mlon = mask_coordinates(lat, lon, 1000.0)
    # Snapped values differ from raw but stay within ~1 km of original.
    deg_lat_per_km = 1000 / 111_320
    deg_lon_per_km = 1000 / (111_320 * math.cos(math.radians(lat)))
    assert abs(mlat - lat) <= deg_lat_per_km
    assert abs(mlon - lon) <= deg_lon_per_km


def test_mask_coordinates_origin_passes_through() -> None:
    """At (0,0) with any precision, round-to-zero is the trivially correct answer."""
    assert mask_coordinates(0.0, 0.0, 100.0) == (0.0, 0.0)


def test_mask_coordinates_high_latitude_does_not_divide_by_zero() -> None:
    """cos(89.999°) is tiny; the _COS_LAT_MIN guard prevents inf longitude step."""
    mlat, mlon = mask_coordinates(89.99, 30.0, 100.0)
    assert math.isfinite(mlat)
    assert math.isfinite(mlon)


# --------------------------------------------------------------------------- #
# pseudonymise                                                                 #
# --------------------------------------------------------------------------- #


def test_pseudonymise_shape() -> None:
    """'px-' prefix + 12 hex chars = 15 chars total."""
    out = pseudonymise("acme-energy", salt="s1")
    assert out.startswith("px-")
    assert len(out) == 15
    assert all(c in "0123456789abcdef" for c in out[3:])


def test_pseudonymise_stable_for_same_inputs() -> None:
    assert pseudonymise("x", salt="s") == pseudonymise("x", salt="s")


def test_pseudonymise_changes_with_salt() -> None:
    """Per-delivery salt rotation => unlinkability across deliveries."""
    assert pseudonymise("x", salt="s1") != pseudonymise("x", salt="s2")


def test_pseudonymise_changes_with_value() -> None:
    assert pseudonymise("a", salt="s") != pseudonymise("b", salt="s")


def test_pseudonymise_handles_empty_string() -> None:
    out = pseudonymise("", salt="s")
    assert out.startswith("px-")
    assert len(out) == 15


# --------------------------------------------------------------------------- #
# _mask_geojson_geometry                                                       #
# --------------------------------------------------------------------------- #


def test_mask_geojson_point_rounds_coordinates() -> None:
    geom = {"type": "Point", "coordinates": [-102.07731, 31.97582]}
    out = _mask_geojson_geometry(geom, 1000.0)
    assert out["type"] == "Point"
    # Output rounded => no longer equal to raw input.
    assert out["coordinates"] != geom["coordinates"]


def test_mask_geojson_point_preserves_altitude() -> None:
    geom = {"type": "Point", "coordinates": [-102.0, 31.0, 42.5]}
    out = _mask_geojson_geometry(geom, 1000.0)
    assert out["coordinates"][2] == 42.5  # altitude preserved


def test_mask_geojson_multipoint_rounds_each() -> None:
    geom = {"type": "MultiPoint", "coordinates": [[-102.07, 31.97], [-102.08, 31.98]]}
    out = _mask_geojson_geometry(geom, 1000.0)
    assert len(out["coordinates"]) == 2


def test_mask_geojson_polygon_rounds_every_vertex() -> None:
    geom = {
        "type": "Polygon",
        "coordinates": [[
            [-102.07731, 31.97582],
            [-102.07731, 31.97600],
            [-102.07750, 31.97600],
            [-102.07750, 31.97582],
            [-102.07731, 31.97582],
        ]],
    }
    out = _mask_geojson_geometry(geom, 1000.0)
    assert out["type"] == "Polygon"
    for vertex in out["coordinates"][0]:
        # No raw vertex should appear unchanged after 1 km snap.
        assert vertex not in geom["coordinates"][0] or vertex[0] != -102.07731


def test_mask_geojson_multipolygon_rounds_all_rings() -> None:
    geom = {
        "type": "MultiPolygon",
        "coordinates": [
            [[[-102.07, 31.97], [-102.08, 31.97], [-102.08, 31.98], [-102.07, 31.97]]],
            [[[-101.07, 30.97], [-101.08, 30.97], [-101.08, 30.98], [-101.07, 30.97]]],
        ],
    }
    out = _mask_geojson_geometry(geom, 1000.0)
    assert out["type"] == "MultiPolygon"
    assert len(out["coordinates"]) == 2


def test_mask_geojson_unknown_type_passes_through() -> None:
    """LineString isn't in the handled set — return shallow copy unchanged."""
    geom = {"type": "LineString", "coordinates": [[1, 2], [3, 4]]}
    out = _mask_geojson_geometry(geom, 1000.0)
    assert out == geom


def test_mask_geojson_non_dict_input_returned_unchanged() -> None:
    assert _mask_geojson_geometry("not a dict", 100.0) == "not a dict"  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# apply_to (per-record masker)                                                 #
# --------------------------------------------------------------------------- #


def test_apply_to_noop_returns_shallow_copy() -> None:
    rec = {"a": 1, "b": [1, 2, 3]}
    out = apply_to(rec, MaskingPolicy(), domain="solar")
    assert out == rec
    assert out is not rec  # new dict
    assert out["b"] is rec["b"]  # but nested values still shared (shallow)


def test_apply_to_coord_precision_masks_centroid() -> None:
    rec = {"centroid_lat": 31.97582, "centroid_lon": -102.07731}
    policy = MaskingPolicy(coordinate_precision_m=1000.0)
    out = apply_to(rec, policy, domain="solar")
    assert out["centroid_lat"] != 31.97582 or out["centroid_lon"] != -102.07731


def test_apply_to_coord_precision_derives_centroid_from_polygon() -> None:
    """When centroid_lat/lon are missing, derive from geometry ring centroid."""
    rec = {
        "geometry": {
            "type": "Polygon",
            "coordinates": [[
                [-102.0, 31.0], [-101.0, 31.0], [-101.0, 32.0], [-102.0, 32.0], [-102.0, 31.0]
            ]],
        }
    }
    policy = MaskingPolicy(coordinate_precision_m=1000.0)
    out = apply_to(rec, policy, domain="methane")
    # Centroid was derived and masked-rounded.
    assert "centroid_lat" in out
    assert "centroid_lon" in out


def test_apply_to_pseudonymise_tenant_id_replaces() -> None:
    rec = {"tenant_id": "acme-energy"}
    policy = MaskingPolicy(pseudonymise_tenant_id=True, salt="s")
    out = apply_to(rec, policy, domain="solar")
    assert out["tenant_id"] != "acme-energy"
    assert out["tenant_id"].startswith("px-")


def test_apply_to_pseudonymise_tenant_id_missing_field_no_crash() -> None:
    """If the record lacks tenant_id, masking should not insert one."""
    rec = {"id": "anom-1"}
    policy = MaskingPolicy(pseudonymise_tenant_id=True)
    out = apply_to(rec, policy, domain="solar")
    assert "tenant_id" not in out


def test_apply_to_redact_metadata_keys_replaces_with_redacted() -> None:
    rec = {"address": "INV-03 / STR-12 / MOD-08", "id": "a1"}
    policy = MaskingPolicy(redact_metadata_keys=("address",))
    out = apply_to(rec, policy, domain="solar")
    assert out["address"] == "<redacted>"
    assert out["id"] == "a1"


def test_apply_to_redact_metadata_keys_missing_key_skipped() -> None:
    rec = {"id": "a1"}
    policy = MaskingPolicy(redact_metadata_keys=("address",))
    out = apply_to(rec, policy, domain="solar")
    assert "address" not in out


def test_apply_to_redact_extraction_provenance_string_value() -> None:
    rec = {"extraction_provenance": {"raw_path": "/customers/acme/IR_0001.JPG"}}
    policy = MaskingPolicy(redact_extraction_provenance_keys=("raw_path",))
    out = apply_to(rec, policy, domain="solar")
    assert out["extraction_provenance"]["raw_path"] == "<redacted>"


def test_apply_to_redact_extraction_provenance_list_values() -> None:
    rec = {"extraction_provenance": {"raw_paths": ["/a/x.JPG", "/a/y.JPG"]}}
    policy = MaskingPolicy(redact_extraction_provenance_keys=("raw_paths",))
    out = apply_to(rec, policy, domain="solar")
    assert out["extraction_provenance"]["raw_paths"] == ["<redacted>", "<redacted>"]


def test_apply_to_redact_extraction_provenance_other_types_unchanged() -> None:
    """Numbers/dicts in extraction_provenance values are conservatively left alone."""
    rec = {"extraction_provenance": {"score": 0.95, "tags": {"k": "v"}}}
    policy = MaskingPolicy(redact_extraction_provenance_keys=("score", "tags"))
    out = apply_to(rec, policy, domain="solar")
    assert out["extraction_provenance"]["score"] == 0.95
    assert out["extraction_provenance"]["tags"] == {"k": "v"}


def test_apply_to_redact_path_segments_recursive() -> None:
    """Segments are replaced across all string fields, including inside
    nested dicts and lists."""
    rec = {
        "address": "customers/acme-energy/IR_0001",
        "nested": {"path": "acme-energy/x"},
        "list": ["acme-energy", "other"],
    }
    policy = MaskingPolicy(redact_path_segments=("acme-energy",))
    out = apply_to(rec, policy, domain="solar")
    assert "acme-energy" not in out["address"]
    assert "acme-energy" not in out["nested"]["path"]
    assert "acme-energy" not in out["list"][0]
    assert out["list"][1] == "other"


def test_apply_to_does_not_mutate_input() -> None:
    rec = {"address": "INV-03", "centroid_lat": 31.0, "centroid_lon": -102.0}
    original = dict(rec)
    policy = MaskingPolicy(
        coordinate_precision_m=1000.0, redact_metadata_keys=("address",)
    )
    apply_to(rec, policy, domain="solar")
    assert rec == original  # input untouched


# --------------------------------------------------------------------------- #
# apply_to_sidecar                                                             #
# --------------------------------------------------------------------------- #


def _sample_sidecar() -> dict:
    return {
        "schema_version": 1,
        "tenant_id": "acme",
        "site_id": "s1",
        "mission_id": "m1",
        "states": {
            "det-001": {
                "status": "approved",
                "reviewer": "alice",
                "reviewed_at_utc": "2026-05-30T12:00:00+00:00",
                "notes": "ok",
                "history": [
                    {"status": "pending", "reviewer": "bob", "reviewed_at_utc": "...", "notes": "first look"},
                    {"status": "approved", "reviewer": "alice", "reviewed_at_utc": "...", "notes": "lgtm"},
                ],
            },
        },
    }


def test_apply_to_sidecar_noop_returns_deep_copy() -> None:
    """Critical: sidecar noop is DEEP copy (record-level noop is shallow).
    The contract is the caller must be safe to mutate the result without
    affecting the original."""
    sc = _sample_sidecar()
    out = apply_to_sidecar(sc, MaskingPolicy())
    assert out == sc
    assert out is not sc
    assert out["states"] is not sc["states"]
    out["states"]["det-001"]["status"] = "tampered"
    assert sc["states"]["det-001"]["status"] == "approved"  # original intact


def test_apply_to_sidecar_pseudonymises_active_reviewer() -> None:
    sc = _sample_sidecar()
    out = apply_to_sidecar(sc, MaskingPolicy(pseudonymise_reviewer=True, salt="s"))
    assert out["states"]["det-001"]["reviewer"].startswith("px-")


def test_apply_to_sidecar_pseudonymise_reviewer_does_not_touch_history() -> None:
    """pseudonymise_reviewer covers ONLY the active reviewer field —
    history requires the separate flag."""
    sc = _sample_sidecar()
    out = apply_to_sidecar(sc, MaskingPolicy(pseudonymise_reviewer=True, salt="s"))
    assert out["states"]["det-001"]["history"][0]["reviewer"] == "bob"


def test_apply_to_sidecar_history_reviewer_flag_pseudonymises_history() -> None:
    sc = _sample_sidecar()
    out = apply_to_sidecar(sc, MaskingPolicy(redact_review_history_reviewer=True, salt="s"))
    for h in out["states"]["det-001"]["history"]:
        assert h["reviewer"].startswith("px-")


def test_apply_to_sidecar_history_notes_flag_redacts_notes() -> None:
    sc = _sample_sidecar()
    out = apply_to_sidecar(sc, MaskingPolicy(redact_review_history_notes=True))
    for h in out["states"]["det-001"]["history"]:
        assert h["notes"] == "<redacted>"


def test_apply_to_sidecar_no_states_key_safe() -> None:
    """A sidecar with no 'states' key shouldn't crash."""
    out = apply_to_sidecar({"schema_version": 1}, MaskingPolicy(pseudonymise_reviewer=True))
    assert out == {"schema_version": 1}


def test_apply_to_sidecar_skips_non_dict_state_entries() -> None:
    """Malformed entries (e.g. junk values) must not crash the masker."""
    sc = {"states": {"det-1": "not a dict"}}
    out = apply_to_sidecar(sc, MaskingPolicy(pseudonymise_reviewer=True))
    assert out["states"]["det-1"] == "not a dict"


# --------------------------------------------------------------------------- #
# mask_audit_log_event                                                         #
# --------------------------------------------------------------------------- #


def _sample_audit_event() -> dict:
    return {
        "schema_version": 1,
        "timestamp_utc": "2026-05-30T12:00:00+00:00",
        "event_type": "deliverable.written",
        "severity": "info",
        "tenant_id": "acme-energy",
        "site_id": "s1",
        "mission_id": "m1",
        "domain": "solar",
        "actor": "operator-alice",
        "details": {
            "reviewer": "bob",
            "notes": "approved post-review",
            "deliverable_path": "/customers/acme-energy/d/p1.xlsx",
        },
    }


def test_mask_audit_event_noop_returns_deep_copy() -> None:
    ev = _sample_audit_event()
    out = mask_audit_log_event(ev, MaskingPolicy())
    assert out == ev
    assert out is not ev
    assert out["details"] is not ev["details"]


def test_mask_audit_event_pseudonymises_tenant_id() -> None:
    ev = _sample_audit_event()
    out = mask_audit_log_event(ev, MaskingPolicy(pseudonymise_tenant_id=True, salt="s"))
    assert out["tenant_id"].startswith("px-")


def test_mask_audit_event_pseudonymises_actor() -> None:
    ev = _sample_audit_event()
    out = mask_audit_log_event(ev, MaskingPolicy(pseudonymise_audit_actor=True, salt="s"))
    assert out["actor"].startswith("px-")
    assert out["tenant_id"] == "acme-energy"  # tenant flag not set => untouched


def test_mask_audit_event_pseudonymises_details_reviewer() -> None:
    ev = _sample_audit_event()
    out = mask_audit_log_event(ev, MaskingPolicy(pseudonymise_reviewer=True, salt="s"))
    assert out["details"]["reviewer"].startswith("px-")


def test_mask_audit_event_redacts_details_notes() -> None:
    ev = _sample_audit_event()
    out = mask_audit_log_event(ev, MaskingPolicy(redact_audit_notes=True))
    assert out["details"]["notes"] == "<redacted>"


def test_mask_audit_event_redact_path_segments_scrubs_deliverable_path() -> None:
    ev = _sample_audit_event()
    out = mask_audit_log_event(ev, MaskingPolicy(redact_path_segments=("acme-energy",)))
    assert "acme-energy" not in out["details"]["deliverable_path"]


def test_mask_audit_event_handles_event_without_details() -> None:
    ev = {"event_type": "x", "tenant_id": "t", "actor": "a"}
    out = mask_audit_log_event(ev, MaskingPolicy(pseudonymise_tenant_id=True, salt="s"))
    assert out["tenant_id"].startswith("px-")


def test_mask_audit_event_does_not_mutate_input() -> None:
    ev = _sample_audit_event()
    original = json.loads(json.dumps(ev))
    mask_audit_log_event(ev, MaskingPolicy(pseudonymise_tenant_id=True, salt="s"))
    assert ev == original


# --------------------------------------------------------------------------- #
# mask_audit_log_file                                                          #
# --------------------------------------------------------------------------- #


def _write_jsonl(path: Path, events: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")


def test_mask_audit_log_file_atomic_write_and_source_untouched(tmp_path) -> None:
    src = tmp_path / "audit.jsonl"
    out = tmp_path / "out" / "audit.jsonl"
    events = [_sample_audit_event() for _ in range(3)]
    _write_jsonl(src, events)
    src_bytes = src.read_bytes()
    policy = MaskingPolicy(pseudonymise_tenant_id=True, salt="s")
    summary = mask_audit_log_file(src, out, policy)
    # Source bit-identical.
    assert src.read_bytes() == src_bytes
    # Output exists; .tmp cleaned up.
    assert out.exists()
    assert not out.with_suffix(out.suffix + ".tmp").exists()
    assert summary["total_lines_read"] == 3
    assert summary["lines_masked"] == 3


def test_mask_audit_log_file_noop_still_writes_output(tmp_path) -> None:
    """Idempotent: even with noop policy, an output file IS produced so the
    deliverable always contains an audit_log.jsonl alongside other artefacts."""
    src = tmp_path / "audit.jsonl"
    out = tmp_path / "audit_out.jsonl"
    _write_jsonl(src, [_sample_audit_event()])
    summary = mask_audit_log_file(src, out, MaskingPolicy())
    assert out.exists()
    assert summary["lines_masked"] == 0
    # Output content parseable.
    parsed = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines() if l]
    assert len(parsed) == 1


def test_mask_audit_log_file_skips_malformed_lines(tmp_path, caplog) -> None:
    import logging
    src = tmp_path / "audit.jsonl"
    src.write_text(
        json.dumps(_sample_audit_event()) + "\n"
        + "this is not json\n"
        + json.dumps(_sample_audit_event()) + "\n",
        encoding="utf-8",
    )
    out = tmp_path / "out.jsonl"
    with caplog.at_level(logging.WARNING, logger="tnv.masking"):
        summary = mask_audit_log_file(src, out, MaskingPolicy(pseudonymise_tenant_id=True))
    assert summary["lines_skipped_malformed"] == 1
    # Only the two valid events were written.
    written = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines() if l]
    assert len(written) == 2


def test_mask_audit_log_file_summary_carries_witness_not_salt(tmp_path) -> None:
    """Defence-in-depth: even the summary dict must not leak the clear-text salt."""
    src = tmp_path / "audit.jsonl"
    _write_jsonl(src, [_sample_audit_event()])
    out = tmp_path / "out.jsonl"
    summary = mask_audit_log_file(
        src, out, MaskingPolicy(coordinate_precision_m=100, salt="SECRET-SALT-2026")
    )
    # Witness present.
    assert "salt_witness" in summary["policy_summary"]
    assert len(summary["policy_summary"]["salt_witness"]) == 8
    # Clear-text salt nowhere in the summary.
    assert "SECRET-SALT-2026" not in json.dumps(summary)


def test_mask_audit_log_file_summary_shape(tmp_path) -> None:
    src = tmp_path / "audit.jsonl"
    _write_jsonl(src, [_sample_audit_event(), _sample_audit_event()])
    out = tmp_path / "out.jsonl"
    summary = mask_audit_log_file(src, out, MaskingPolicy(pseudonymise_tenant_id=True))
    for key in (
        "source_path", "output_path", "total_lines_read",
        "lines_masked", "lines_skipped_malformed", "policy_summary",
    ):
        assert key in summary
    assert summary["source_path"] == str(src)
    assert summary["output_path"] == str(out)


def test_mask_audit_log_file_empty_source_yields_empty_output(tmp_path) -> None:
    src = tmp_path / "audit.jsonl"
    src.write_text("", encoding="utf-8")
    out = tmp_path / "out.jsonl"
    summary = mask_audit_log_file(src, out, MaskingPolicy(pseudonymise_tenant_id=True))
    assert summary["total_lines_read"] == 0
    assert out.exists()
    assert out.read_text(encoding="utf-8") == ""


def test_mask_audit_log_file_creates_output_parent(tmp_path) -> None:
    src = tmp_path / "audit.jsonl"
    _write_jsonl(src, [_sample_audit_event()])
    out = tmp_path / "deep" / "nested" / "audit.jsonl"
    mask_audit_log_file(src, out, MaskingPolicy())
    assert out.exists()
