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
    defaults = dict(slug="acme", legal_name="Acme Holdings, LLC", module_w_dc=405.0)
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
    """Hand-edited TOML sections the form does not surface (e.g.
    operator-added `[custom_review]` blocks) survive a Save. The
    10-section schema is form-managed as of PR β so the original
    `[technical_defaults]` / `[notes]` overrides here got replaced
    with a fully out-of-schema section."""
    customer_dir = tmp_path / "customers" / "acme"
    _write(
        customer_dir / "customer.toml",
        """
        [identity]
        legal_name = "Original Legal"
        slug       = "acme"

        [custom_review]
        reviewer = "Wendy"
        next_due = "2027-01-01"
        """,
    )
    save_customer(tmp_path, _payload(legal_name="Updated Legal"))
    with open(customer_dir / "customer.toml", "rb") as f:
        data = tomllib.load(f)
    assert data["identity"]["legal_name"] == "Updated Legal"
    # Hand-added custom section survives the save path:
    assert data["custom_review"]["reviewer"] == "Wendy"
    assert data["custom_review"]["next_due"] == "2027-01-01"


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


# ---------------------------------------------------------------------------
# Delete / archive
# ---------------------------------------------------------------------------


def test_can_delete_unknown_slug_returns_false(tmp_path):
    from terranova_operator.services.customer_write import can_delete_customer

    allowed, reason = can_delete_customer(tmp_path, "ghost")
    assert allowed is False
    assert "ghost" in reason


def test_can_delete_when_no_sites_bound(tmp_path):
    from terranova_operator.services.customer_write import can_delete_customer

    save_customer(tmp_path, _payload(slug="acme", legal_name="Acme"))
    allowed, _ = can_delete_customer(tmp_path, "acme")
    assert allowed is True


def test_can_delete_blocks_when_sites_bound(tmp_path):
    from tests.operator.conftest import make_synthetic_site

    from terranova_operator.services.customer_write import can_delete_customer

    save_customer(tmp_path, _payload(slug="acme", legal_name="Acme"))
    make_synthetic_site(
        tmp_path, "acme-block-2026-04-01", name="Block", customer_slug="acme"
    )
    allowed, reason = can_delete_customer(tmp_path, "acme")
    assert allowed is False
    assert "acme-block-2026-04-01" in reason


def test_archive_renames_to_dot_archived_directory(tmp_path):
    from terranova_operator.services.customer_write import archive_customer

    save_customer(tmp_path, _payload(slug="acme", legal_name="Acme"))
    customer_dir = tmp_path / "customers" / "acme"
    assert customer_dir.is_dir()

    archived = archive_customer(tmp_path, "acme")
    assert archived.name.startswith(".archived-acme-")
    assert archived.is_dir()
    assert not customer_dir.exists()


def test_archive_raises_when_blocked_by_sites(tmp_path):
    from tests.operator.conftest import make_synthetic_site

    from terranova_operator.services.customer_write import archive_customer

    save_customer(tmp_path, _payload(slug="acme", legal_name="Acme"))
    make_synthetic_site(
        tmp_path, "acme-bound-2026-04-01", name="Bound", customer_slug="acme"
    )
    with pytest.raises(RuntimeError, match="site folder"):
        archive_customer(tmp_path, "acme")


def test_archive_unknown_slug_raises_file_not_found(tmp_path):
    from terranova_operator.services.customer_write import archive_customer

    with pytest.raises(FileNotFoundError):
        archive_customer(tmp_path, "ghost")


def test_load_customers_skips_archived_directories(tmp_path):
    from terranova_operator.services.customer_write import archive_customer
    from terranova_operator.services.customers import load_customers

    save_customer(tmp_path, _payload(slug="acme", legal_name="Acme"))
    save_customer(tmp_path, _payload(slug="orsted", legal_name="Orsted"))
    assert {c.slug for c in load_customers(tmp_path)} == {"acme", "orsted"}

    archive_customer(tmp_path, "acme")
    assert {c.slug for c in load_customers(tmp_path)} == {"orsted"}


# ---------------------------------------------------------------------------
# Audit-log emits — customer.created / customer.edited / customer.archived
# ---------------------------------------------------------------------------


def test_save_emits_customer_created_for_new_slug(tmp_path):
    from tnv.audit_log import read_customer_events

    save_customer(tmp_path, _payload(slug="acme", legal_name="Acme Energy"))
    events = read_customer_events(tmp_path / "customers" / "acme")
    assert len(events) == 1
    event = events[0]
    assert event["event_type"] == "customer.created"
    assert event["severity"] == "notice"
    assert event["tenant_id"] == "acme"
    assert event["site_id"] == ""
    assert event["mission_id"] == ""
    assert event["domain"] == "platform"
    assert event["details"]["legal_name"] == "Acme Energy"
    assert event["actor"].startswith("operator:")


def test_save_emits_customer_edited_with_field_diff(tmp_path):
    from tnv.audit_log import read_customer_events

    save_customer(tmp_path, _payload(slug="acme", legal_name="Original"))
    # Second save with a changed legal_name + a touched portfolio field.
    save_customer(
        tmp_path,
        _payload(
            slug="acme", legal_name="Renamed Co", total_capacity_mw=420.0
        ),
    )
    events = read_customer_events(tmp_path / "customers" / "acme")
    types = [e["event_type"] for e in events]
    assert types == ["customer.created", "customer.edited"]
    edit = events[1]
    assert "identity.legal_name" in edit["details"]["fields_changed"]
    assert "portfolio.total_capacity_mw" in edit["details"]["fields_changed"]


def test_edit_with_no_changes_emits_empty_diff(tmp_path):
    from tnv.audit_log import read_customer_events

    save_customer(tmp_path, _payload(slug="acme", legal_name="Acme"))
    save_customer(tmp_path, _payload(slug="acme", legal_name="Acme"))
    events = read_customer_events(tmp_path / "customers" / "acme")
    assert events[1]["event_type"] == "customer.edited"
    assert events[1]["details"]["fields_changed"] == []


def test_archive_emits_customer_archived_in_archived_dir(tmp_path):
    from tnv.audit_log import read_customer_events
    from terranova_operator.services.customer_write import archive_customer

    save_customer(tmp_path, _payload(slug="acme", legal_name="Acme"))
    archived = archive_customer(tmp_path, "acme")

    events = read_customer_events(archived)
    # The archive event lands in the new archived dir; the source's own
    # audit log (with the prior create event) moved with the dir, so the
    # archive event is appended after it.
    types = [e["event_type"] for e in events]
    assert types == ["customer.created", "customer.archived"]
    assert events[-1]["details"]["archived_to"] == archived.name
    assert events[-1]["tenant_id"] == "acme"


def test_save_invalid_slug_does_not_emit(tmp_path):
    from tnv.audit_log import read_customer_events

    with pytest.raises(ValueError):
        save_customer(tmp_path, _payload(slug="_template"))
    # No directory was created, so no audit log either.
    assert read_customer_events(tmp_path / "customers" / "_template") == []


def test_an_unset_nameplate_is_omitted_from_the_file_and_reads_back_as_unset(tmp_path):
    """Never 550, never 0 in the file: the key is left out, and a file
    without it loads as 0 — which the form shows as "required"."""
    import tomllib
    from terranova_operator.services.customer_write import customer_toml_path, load_payload

    assert CustomerPayload(slug="x", legal_name="X").module_w_dc == 0.0   # the dataclass default
    path = save_customer(tmp_path, _payload(module_w_dc=0.0))
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    assert "module_w_dc" not in doc["technical_defaults"]
    assert load_payload(tmp_path, "acme").module_w_dc == 0.0
    save_customer(tmp_path, _payload(module_w_dc=405.0))
    assert tomllib.loads(customer_toml_path(tmp_path, "acme").read_text(encoding="utf-8"))[
        "technical_defaults"]["module_w_dc"] == 405.0
    # ...and an edit that unsets it REMOVES the key it wrote earlier
    save_customer(tmp_path, _payload(module_w_dc=0.0))
    assert "module_w_dc" not in tomllib.loads(
        customer_toml_path(tmp_path, "acme").read_text(encoding="utf-8"))["technical_defaults"]
