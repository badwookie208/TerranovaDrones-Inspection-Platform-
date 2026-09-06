"""The substation export must actually receive the site's masking policy.

`tnv.substation_punchlist.export_all` accepts `site_toml` and `site_dir`, and
until 2026-09-06 `tnv.substation` passed NEITHER. So
`MaskingPolicy.from_site_toml({})` always returned the no-op policy: the
`[masking]` block documented in every substation site.toml was inert config —
uncommenting it changed nothing — and the `data.masked` audit event was
unreachable.

This matters more here than anywhere on the platform. Substation imagery is
BCSI / CEII-sensitive, and the site.toml comment states the block's purpose is
deliveries to recipients NOT on the CIP-004-7 authorised-personnel list. That
is exactly the case where believing masking is on while it is off is a
disclosure.
"""
from __future__ import annotations

import inspect

from tnv.masking import MaskingPolicy


def test_an_empty_config_yields_the_NOOP_policy():
    """The thing substation always got, whatever its site.toml said."""
    assert MaskingPolicy.from_site_toml({}).is_noop is True


def test_a_configured_block_yields_a_LIVE_policy():
    policy = MaskingPolicy.from_site_toml({"masking": {
        "coordinate_precision_m": 100,
        "redact_metadata_keys": ["bay_id", "bay_name"],
        "salt": "delivery-2026-09-06-acme",
    }})
    assert policy.is_noop is False


def test_the_substation_run_PASSES_site_toml_and_site_dir():
    """Without both, from_site_toml receives {} and masking is silently off."""
    from tnv import substation

    src = inspect.getsource(substation)
    call = src[src.index("substation_punchlist.export_all("):]
    call = call[:call.index(")")]
    assert "site_toml=cfg" in call, "site_toml must reach export_all"
    assert "site_dir=site_dir" in call, "site_dir must reach export_all"


def test_export_all_still_accepts_them():
    """Guards the other side of the wire."""
    from tnv import substation_punchlist

    params = inspect.signature(substation_punchlist.export_all).parameters
    assert "site_toml" in params and "site_dir" in params
