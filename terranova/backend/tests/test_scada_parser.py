"""SCADA CSV parser tests."""
from __future__ import annotations

from app.services.scada_parser import parse_scada_csv


def test_parses_generic_csv():
    csv = (
        "timestamp,inverter_id,kw_output,expected_kw\n"
        "2026-04-27T10:00:00Z,INV1,1150,1200\n"
        "2026-04-27T11:00:00Z,INV1,1180,1220\n"
        "2026-04-27T10:00:00Z,INV2,920,1200\n"
    )
    rows = parse_scada_csv(csv)
    assert len(rows) == 3
    assert rows[0].asset_ref == "INV1"
    assert rows[0].kw_output == 1150
    assert rows[0].expected_kw == 1200


def test_aliases_alsoenergy_columns():
    csv = (
        "Date Time,Device Name,kW,Expected kW\n"
        "2026-04-27 10:00:00,INV3,800,1200\n"
        "2026-04-27 11:00:00,INV3,820,1230\n"
    )
    rows = parse_scada_csv(csv)
    assert len(rows) == 2
    assert all(r.asset_ref == "INV3" for r in rows)


def test_aliases_powertrack_columns():
    csv = (
        "Timestamp,Inverter,Power (kW),Expected Power (kW)\n"
        "2026-04-27T10:00:00,INV2,1100,1200\n"
    )
    rows = parse_scada_csv(csv)
    assert len(rows) == 1
    assert rows[0].asset_ref == "INV2"
    assert rows[0].kw_output == 1100


def test_skips_malformed_rows():
    csv = (
        "timestamp,inverter_id,kw_output\n"
        "garbage,,not-a-number\n"
        "2026-04-27T10:00:00,INV1,1100\n"
        ",INV2,1200\n"  # missing timestamp
        "2026-04-27T11:00:00,,1100\n"  # missing ref
    )
    rows = parse_scada_csv(csv)
    assert len(rows) == 1
    assert rows[0].asset_ref == "INV1"


def test_handles_multiple_timestamp_formats():
    csv = (
        "ts,inverter_id,kw\n"
        "2026-04-27T10:00:00Z,A,100\n"
        "2026-04-27 10:00:00,B,200\n"
        "04/27/2026 10:00,C,300\n"
    )
    rows = parse_scada_csv(csv)
    assert len(rows) == 3
    assert {r.asset_ref for r in rows} == {"A", "B", "C"}


def test_optional_expected_kw_is_none_when_absent():
    csv = "timestamp,inverter,kw\n2026-04-27T10:00:00Z,INV1,1100\n"
    rows = parse_scada_csv(csv)
    assert rows[0].expected_kw is None


def test_handles_thousands_separator_in_kw_values():
    csv = 'timestamp,inverter,kw\n2026-04-27T10:00:00Z,INV1,"1,150.5"\n'
    rows = parse_scada_csv(csv)
    assert rows[0].kw_output == 1150.5
