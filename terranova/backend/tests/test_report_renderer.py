"""Renderer tests — HTML output only. The PDF byte step is exercised in
test_report_endpoint via a stubbed writer (real WeasyPrint isn't required to
run the suite)."""
from app.reporting.renderer import render_html


_MIN_VM = {
    "site": {
        "name": "Test Site",
        "capacity_mw": 100,
        "location": "Nevada, USA",
        "orthomosaic_with_defects_url": None,
    },
    "org": {"name": "Acme PV", "logo_url": None},
    "terranova_logo_url": "https://example.com/terranova.svg",
    "inspection": {
        "date": "2026-05-25T00:00:00Z",
        "drone_model": "DJI M30T",
        "pilot_name": "Pilot Pete",
        "weather_summary": "Clear, 25°C",
        "flight_altitude_m": 50,
        "gsd_cm": 2.0,
        "thermal_sensor": "Zenmuse M30T",
        "rgb_sensor": "Zenmuse M30T 48MP",
        "ambient_temp_c": 25,
        "irradiance_w_m2": 850,
        "min_irradiance_w_m2": 600,
        "wind_speed_ms": 3.5,
        "sky_conditions": "Clear",
        "capture_start_local": "10:00",
        "capture_end_local": "12:00",
    },
    "report": {
        "id_short": "abcd1234",
        "generated_at": "2026-05-27T18:00:00Z",
        "template_version": "v1",
    },
    "summary": {
        "total_defects": 2,
        "critical_defects": 1,
        "total_annual_loss_usd": 5400,
        "recoverable_kw": 1.5,
        "top_actions": [
            {
                "title": "Dispatch field tech",
                "description": "Replace 3 modules in INV1-CB2-S4",
                "annual_value_usd": 1200,
            }
        ],
        "by_block": [
            {
                "name": "INV1",
                "defect_count": 2,
                "critical_count": 1,
                "annual_loss_usd": 5400,
            }
        ],
        "defect_delta_pct": None,
        "critical_delta_pct": None,
        "loss_delta_pct": None,
    },
    "critical_defects": [
        {
            "id_short": "1111aaaa",
            "type_display": "Multi-cell hotspot",
            "severity": 4,
            "asset_path": "INV1 › CB2 › S4",
            "thermal_image_url": None,
            "rgb_image_url": None,
            "delta_temp_c": 12.3,
            "affected_modules": 3,
            "annual_loss_usd": 4200,
            "string_underperformance_pct": 8.5,
            "recommended_action": "Schedule module replacement.",
            "correlation_notes": ["Suspected bypass diode cluster"],
            "lat": 36.001,
            "lng": -115.501,
        }
    ],
    "all_defects": [
        {
            "id_short": "1111aaaa",
            "type_display": "Multi-cell hotspot",
            "severity": 4,
            "asset_path": "INV1 › CB2 › S4",
            "annual_loss_usd": 4200,
        },
        {
            "id_short": "2222bbbb",
            "type_display": "Soiling",
            "severity": 2,
            "asset_path": "INV2 › CB1 › S1",
            "annual_loss_usd": 1200,
        },
    ],
    "previous_inspection": None,
    "has_scada": False,
    "correlations": [],
}


def test_render_html_produces_doctype_and_site_name():
    html = render_html(_MIN_VM)
    assert "<!DOCTYPE html>" in html
    assert "Test Site" in html


def test_render_html_shows_truncation_notes_at_scale():
    # At utility scale the view model caps the rendered lists but the summary
    # aggregates carry the true totals. The template must surface both caps.
    import copy

    vm = copy.deepcopy(_MIN_VM)
    vm["summary"]["total_defects"] = 30000  # > len(all_defects) == 2
    vm["summary"]["critical_defects"] = 900  # > 50 → cap notice fires

    html = render_html(vm)
    # Inventory truncation note (true total from summary, not len(all_defects)).
    assert "Showing the top 2 of 30000 defects" in html
    # Critical-findings cap notice uses the true total, not the capped list.
    assert "900" in html
    assert "critical defects in total" in html


def test_render_html_includes_critical_defect_details():
    html = render_html(_MIN_VM)
    assert "Multi-cell hotspot" in html
    assert "INV1 › CB2 › S4" in html
    assert "Schedule module replacement" in html


def test_render_html_omits_orthomosaic_when_absent():
    html = render_html(_MIN_VM)
    assert "Orthomosaic not available" in html


def test_render_html_applies_currency_filter():
    html = render_html(_MIN_VM)
    # 4,200 / 5,400 / 1,200 all appear in summary or finding pages
    assert "5,400" in html or "4,200" in html


def test_render_html_skips_production_section_when_no_scada():
    html = render_html(_MIN_VM)
    assert "Production Correlation" not in html


def test_render_html_with_correlation_includes_production_section():
    vm = {**_MIN_VM, "has_scada": True, "correlations": [
        {
            "asset_path": "INV3",
            "underperformance_pct": 32.1,
            "linked_defect_count": 4,
            "annual_loss_usd": 9000,
            "action_summary": "Check combiner fuses",
        },
    ]}
    html = render_html(vm)
    assert "Production Correlation" in html
    assert "INV3" in html
