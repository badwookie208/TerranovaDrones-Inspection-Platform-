"""`tnv analyze` refuses to run the loss model without a module nameplate.

Every kW, MWh and $ figure in the report multiplies by `[loss_model].module_w_dc`,
and a default of 550 W sat silently behind Permian's 405 W modules. There is
no default anywhere any more (owner's call 2026-10-20): a site.toml without
the field, or with 0, stops Analyze with an operator-facing message that
names the field — never a KeyError, never a priced report.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from tnv.analyze import run
from tnv.errors import OperatorFacingError

_SITE_TOML = """
[site]
name        = "Synthetic"
short_id    = "synth-np"
capacity_mw = 100
location    = "TX"
[customer]
slug      = ""
name      = "Test Customer"
logo_path = ""
[flight]
date              = "2026-05-30"
pilot             = "A. Pilot"
pilot_credential  = "Part 107"
aircraft          = "M3T"
altitude_m_agl    = 40
thermal_gsd_cm    = 4.7
overlap           = "80 / 80"
photogrammetry    = "DJI Terra"
[loss_model]
{nameplate}
specific_yield_kwh_per_kw    = 1600.0
tariff_usd_per_kwh           = 0.045
performance_ratio            = 0.85
[acquisition]
irradiance_w_per_m2     = 750
wind_avg_m_per_s        = 3.0
wind_gust_m_per_s       = 6.0
reflected_temp_c        = 12
[pre_flight_gate]
bypass        = true
bypass_reason = "synthetic test fixture; no flight conducted"
"""
_RAW = [
    {"id": "a-hot", "lat": 31.97582, "lon": -102.07731, "delta_t_c": 22.0,
     "module_id": "MOD-08", "inverter_id": "INV-03", "string_id": "STR-12",
     "pattern_hints": ["substring"]},
]


def _site(tmp_path: Path, nameplate: str) -> Path:
    site_dir = tmp_path / "synthetic-site"
    (site_dir / "analysis").mkdir(parents=True)
    (site_dir / "site.toml").write_text(_SITE_TOML.format(nameplate=nameplate), encoding="utf-8")
    (site_dir / "analysis" / "raw_anomalies.json").write_text(json.dumps(_RAW), encoding="utf-8")
    return site_dir


@pytest.mark.parametrize("nameplate", ["", "module_w_dc = 0", "module_w_dc = 0.0",
                                       'module_w_dc = "405"', "module_w_dc = true"])
def test_a_site_without_a_usable_nameplate_stops_analyze_and_names_the_field(tmp_path, nameplate):
    with pytest.raises(OperatorFacingError) as exc:
        run(_site(tmp_path, nameplate))
    msg = str(exc.value)
    assert "module_w_dc" in msg and "no default" in msg and "datasheet" in msg


def test_a_site_with_a_nameplate_analyses(tmp_path):
    result = run(_site(tmp_path, "module_w_dc = 405.0"))
    assert result["summary_json"]
