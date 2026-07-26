from __future__ import annotations

"""ADR-0033 edge→cloud ingest envelope schema (PR-2: model + schema only).

Pure Pydantic validation — no DB, no endpoint (that's PR-3), no real-data fixture
(deferred). Locks the contract shape the edge builder (PR-4) must conform to."""

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.inspection_findings import (
    DetectionFindingIngestItem,
    DetectionFindingsBatchIngest,
    PublishabilityBlock,
)


def _item(**over):
    base = dict(
        source_detection_id=uuid4(),
        defect_type_code="single_cell_hotspot",
        severity=3,
        model_version="hotspot_unet-1.0.0-prod",
    )
    base.update(over)
    return DetectionFindingIngestItem(**base)


def _batch(**over):
    base = dict(
        publishability=PublishabilityBlock(unpublishable=False),
        findings=[_item()],
    )
    base.update(over)
    return DetectionFindingsBatchIngest(**base)


def test_minimal_valid_item_and_batch():
    item = _item()
    assert item.affected_module_count == 1  # default
    assert item.model_version == "hotspot_unet-1.0.0-prod"  # no protected-ns error
    batch = _batch()
    assert batch.schema_version == 1
    assert batch.publishability.unpublishable is False
    assert len(batch.findings) == 1


@pytest.mark.parametrize("bad", [0, 6, -1])
def test_severity_out_of_range_rejected(bad):
    with pytest.raises(ValidationError):
        _item(severity=bad)


@pytest.mark.parametrize("bad", [-0.01, 1.01])
def test_confidence_out_of_range_rejected(bad):
    with pytest.raises(ValidationError):
        _item(confidence=bad)


def test_affected_module_count_must_be_ge_1():
    with pytest.raises(ValidationError):
        _item(affected_module_count=0)


@pytest.mark.parametrize(
    "missing", ["source_detection_id", "defect_type_code", "severity", "model_version"]
)
def test_required_fields_missing_rejected(missing):
    kwargs = dict(
        source_detection_id=uuid4(),
        defect_type_code="x",
        severity=3,
        model_version="m-1.0.0-prod",
    )
    kwargs.pop(missing)
    with pytest.raises(ValidationError):
        DetectionFindingIngestItem(**kwargs)


def test_batch_requires_publishability_block():
    with pytest.raises(ValidationError):
        DetectionFindingsBatchIngest(findings=[_item()])


def test_publishability_carries_reasons_and_versions():
    pb = PublishabilityBlock(
        unpublishable=True,
        unpublishable_reasons=["Non-production model version(s)"],
        model_versions=["hotspot_unet-0.4.0-candidate"],
    )
    assert pb.unpublishable is True
    assert pb.unpublishable_reasons and pb.model_versions
    # defaults are empty lists, not None
    assert PublishabilityBlock(unpublishable=False).unpublishable_reasons == []


def test_unknown_field_is_ignored_not_rejected():
    # Adding an optional field is non-breaking (FINDINGS_SCHEMA_VERSION policy):
    # a newer edge sending an extra key must not break an older cloud.
    item = _item(some_future_field="tolerated")
    assert not hasattr(item, "some_future_field")


def test_vertical_generic_linkage_inputs_optional():
    # Solar sends location; substation sends asset_external_id; both optional here
    # (the receiver picks the matcher). Neither present is still a valid item.
    assert _item().location is None
    assert _item(asset_external_id="BAY-07").asset_external_id == "BAY-07"
