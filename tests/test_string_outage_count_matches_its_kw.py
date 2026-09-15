"""A string outage's module count matches the string its loss was priced at.

`string_outage` has no module-grouping post-pass, so it never carries a measured
`affected_module_count` — while `tnv.production_loss._module_count_for` prices
it at the site's `default_string_size`. The cloud envelope's `or 1` fallback
then shipped:

    affected_module_count : 1
    estimated_power_loss_kw : 15.4

i.e. **15.4 kW from a single module**, on a site whose modules are 550 W. A 28x
overstatement of the per-module wattage, in the same payload that carries the
correct money — and "Affected modules: 1" is the number a technician is
dispatched on. Both `string_outage` fixtures in this repo have exactly this
shape.

The second half of the same defect: `default_string_size` is documented as
"configurable per site" (`tnv/production_loss.py`) and IS read from config by
`scripts/regenerate_sample_report.py`, but `tnv/analyze.py` built its
`LossModel` without it — so the pipeline always used the dataclass default of
28 and any `site.toml` value was silently ignored. A config key nothing reads
fails exactly like a correct one.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from tnv.delivery.saas import build_findings_envelope
from tnv.production_loss import (
    STRING_SCALE_CLASSES,
    LossModel,
    central_finding_estimate,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

#: The demo fixture's real numbers: 550 W modules, derate 1.0, 28-module string.
STRING_OUTAGE = {
    "id": "A-001",
    "cluster_id": "A-001",
    "class_slug": "string_outage",
    "kw_affected": 15.4,
    "annual_loss_usd": 1457.0,
    "cluster_size": 1,
    "production_derate": 1.0,
}
MODULE_KW = 0.55  # module_w_dc 550 / 1000 * derate 1.0


def _envelope(anomaly: dict, **kw) -> dict:
    env = build_findings_envelope(
        {}, [anomaly], [],
        idempotency_key="k-1",
        generated_at_utc="2026-09-14T00:00:00Z",
        **kw)
    assert len(env["findings"]) == 1, env
    return env["findings"][0]


# ---------------------------------------------------------------------------
# The count and the kW describe the same fault
# ---------------------------------------------------------------------------

def test_the_shipped_count_matches_the_string_the_loss_was_priced_at():
    finding = _envelope(STRING_OUTAGE, default_string_size=28)
    assert finding["affected_module_count"] == 28


def test_the_per_module_wattage_is_the_real_one():
    """The #849 invariant, which is what makes this a contradiction rather than
    merely an understatement: `kW / count` must be the module's own wattage."""
    finding = _envelope(STRING_OUTAGE, default_string_size=28)
    per_module = (finding["estimated_power_loss_kw"]
                  / finding["affected_module_count"])
    assert per_module == pytest.approx(MODULE_KW), (
        f"the payload asserts {per_module:.2f} kW per module; the site's "
        f"modules are {MODULE_KW} kW")


def test_without_the_string_size_it_does_not_invent_one():
    """⛔ The honest fallback. Absent the site's configuration there is no
    number to substitute, so the floor of 1 stands and
    `_warn_on_string_scale_count_of_one` reports the contradiction. Inventing
    28 here would hardcode an assumption about someone else's array."""
    assert _envelope(STRING_OUTAGE)["affected_module_count"] == 1


def test_a_site_with_a_different_string_size_gets_its_own():
    """Guards against the fix being a hardcoded 28."""
    assert _envelope(STRING_OUTAGE, default_string_size=20)[
        "affected_module_count"] == 20


def test_a_measured_count_still_outranks_the_configured_string_size():
    """A count someone actually measured beats a site-level assumption --
    the ordering `_module_count_for` documents."""
    measured = dict(STRING_OUTAGE, affected_module_count=33)
    assert _envelope(measured, default_string_size=28)[
        "affected_module_count"] == 33


def test_non_string_classes_are_untouched_by_the_string_size():
    hotspot = dict(STRING_OUTAGE, class_slug="cell_hotspot",
                   kw_affected=0.405, annual_loss_usd=31.0)
    assert _envelope(hotspot, default_string_size=28)[
        "affected_module_count"] == 1


def test_the_estimator_itself_reports_the_configured_string_size():
    out = central_finding_estimate(STRING_OUTAGE, default_string_size=28)
    assert out["affected_module_count"] == 28
    assert out["kw_affected"] == STRING_OUTAGE["kw_affected"], (
        "the kW was already priced at a full string and must not be scaled")


# ---------------------------------------------------------------------------
# The configured value actually reaches the pipeline
# ---------------------------------------------------------------------------

def test_the_loss_model_default_is_the_documented_one():
    assert LossModel(
        module_w_dc=550.0, specific_yield_kwh_per_kw=1820.0,
        tariff_usd_per_kwh=0.052).default_string_size == 28


def test_analyze_passes_default_string_size_into_the_loss_model():
    """🔴 THIS IS THE HALF THAT HAD NO SYMPTOM.

    `default_string_size` is documented as per-site configurable and is read
    from `[loss_model]` by `scripts/regenerate_sample_report.py`, but
    `tnv/analyze.py` constructed its `LossModel` without it. Every site
    therefore got the dataclass default, and a `site.toml` that set the key was
    ignored in silence -- while the demo bundle's own generator honoured it, so
    the regenerated artifact and the pipeline could disagree.

    Asserted against the SOURCE rather than by running `analyze`, which needs a
    full site tree: the defect was a missing keyword argument, and that is
    exactly what this reads.
    """
    src = (REPO_ROOT / "tnv" / "analyze.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call)
             and getattr(n.func, "id", None) == "LossModel"]
    assert calls, "tnv/analyze.py no longer constructs a LossModel"
    for call in calls:
        kwargs = {k.arg for k in call.keywords}
        assert "default_string_size" in kwargs, (
            "analyze.py builds a LossModel without default_string_size, so "
            "the site's configured value is ignored")


def test_the_regenerator_and_the_pipeline_read_the_same_config_key():
    """Both must read `[loss_model].default_string_size`, or the committed demo
    bundle stops representing what the pipeline produces."""
    for rel in ("tnv/analyze.py", "scripts/regenerate_sample_report.py"):
        src = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "default_string_size" in src, f"{rel} does not read the key"


# ---------------------------------------------------------------------------
# The repo's own fixtures
# ---------------------------------------------------------------------------

def test_every_string_outage_on_disk_would_ship_a_consistent_count():
    """Both `string_outage` records in this repo are hand-authored fixtures,
    and both are customer-facing artifacts."""
    checked = 0
    for path in sorted(REPO_ROOT.glob("sites/*/analysis/anomalies.json")):
        anomalies = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(anomalies, list):
            continue
        for a in anomalies:
            if not isinstance(a, dict):
                continue
            if a.get("class_slug") not in STRING_SCALE_CLASSES:
                continue
            if not a.get("kw_affected"):
                continue
            out = central_finding_estimate(a, default_string_size=28)
            per_module = out["kw_affected"] / out["affected_module_count"]
            assert per_module < 5.0, (
                f"{path.parent.parent.name}: {per_module:.1f} kW per module is "
                "not a photovoltaic module; the count still contradicts the kW")
            checked += 1
    assert checked >= 1, (
        "no string_outage fixture found -- this guard is not seeing them")
