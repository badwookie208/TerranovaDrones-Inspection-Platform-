from __future__ import annotations

"""Pure-Python tests for the customer write service.

Round-trip via tomllib so unknown sections aren't silently dropped on
edit. tnv/ is not exercised here — write path is pure stdlib + tomli_w.
"""

import tomllib

import pytest

from tests.operator.conftest import _write

from terranova_operator.services.customer_write import (
    CADENCE_CHOICES,
    DELIVERY_METHOD_CHOICES,
    CustomerPayload,
    customer_toml_path,
    is_valid_slug,
    load_payload,
    save_customer,
    slug_exists,
    slugify,
)


def _payload(**overrides) -> CustomerPayload:
    defaults = dict(slug="acme", legal_name="Acme Holdings, LLC")
    defaults.update(overrides)
    return CustomerPayload(**defaults)


def test_slugify_basic_cases():
    assert slugify("Acme Energy Holdings") == "acme-energy-holdings"
    assert slugify("Acme  &  Sons") == "acme-sons"
    assert slugify("   Permian Basin Solar 01  ") == "permian-basin-solar-01"


def test_slugify_clamps_length():
    long = "a" * 200
    assert len(slugify(long)) <= 64


def test_is_valid_slug_rules():
    assert is_valid_slug("acme")
    assert is_valid_slug("permian-basin-01")
    assert not is_valid_slug("")
    assert not is_valid_slug("ab")  # too short
    assert not is_valid_slug("Acme")  # uppercase
    assert not is_valid_slug("_template")
    assert not is_valid_slug("-acme")
    assert not is_valid_slug("acme--")


def test_save_creates_new_customer_file(tmp_path):
    path = save_customer(tmp_path, _payload(total_capacity_mw=350.0))
    assert path == customer_toml_path(tmp_path, "acme")
    assert path.is_file()
    with open(path, "rb") as f:
        data = tomllib.load(f)
    assert data["identity"]["slug"] == "acme"
    assert data["portfolio"]["total_capacity_mw"] == 350.0


def test_save_invalid_slug_raises(tmp_path):
    with pytest.raises(ValueError):
        save_customer(tmp_path, _payload(slug="_template"))
    with pytest.raises(ValueError):
        save_customer(tmp_path, _payload(slug="UPPERCASE"))


def test_edit_path_preserves_unknown_sections(tmp_path):
    customer_dir = tmp_path / "customers" / "acme"
    _write(
        customer_dir / "customer.toml",
        """
        [identity]
        legal_name = "Original Legal"
        slug       = "acme"

        [technical_defaults]
        module_w_dc = 550

        [notes]
        onboarding_summary = "hand-written"
        """,
    )
    save_customer(tmp_path, _payload(legal_name="Updated Legal"))
    with open(customer_dir / "customer.toml", "rb") as f:
        data = tomllib.load(f)
    assert data["identity"]["legal_name"] == "Updated Legal"
    # unknown sections survive:
    assert data["technical_defaults"]["module_w_dc"] == 550
    assert data["notes"]["onboarding_summary"] == "hand-written"


def test_slug_exists_helper(tmp_path):
    assert not slug_exists(tmp_path, "acme")
    save_customer(tmp_path, _payload())
    assert slug_exists(tmp_path, "acme")


def test_load_payload_round_trip(tmp_path):
    save_customer(
        tmp_path,
        _payload(
            legal_name="Round Trip Co",
            trade_name="RT",
            total_capacity_mw=420.5,
            inspection_cadence="semi-annual",
            delivery_method="customer-s3",
            customer_s3_bucket="rt-deliverables",
        ),
    )
    payload = load_payload(tmp_path, "acme")
    assert payload is not None
    assert payload.legal_name == "Round Trip Co"
    assert payload.trade_name == "RT"
    assert payload.total_capacity_mw == 420.5
    assert payload.inspection_cadence == "semi-annual"
    assert payload.delivery_method == "customer-s3"
    assert payload.customer_s3_bucket == "rt-deliverables"


def test_load_payload_missing_returns_none(tmp_path):
    assert load_payload(tmp_path, "ghost") is None


def test_choice_constants_match_template_schema():
    # Sanity: the form combos read these tuples. Don't let a typo drift.
    assert "annual" in CADENCE_CHOICES
    assert "ad-hoc" in CADENCE_CHOICES
    assert "secure-link" in DELIVERY_METHOD_CHOICES
    assert "customer-s3" in DELIVERY_METHOD_CHOICES
