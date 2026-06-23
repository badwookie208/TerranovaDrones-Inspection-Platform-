"""SCADA CSV parsing.

Real-world solar SCADA exports vary across vendors (AlsoEnergy, PowerTrack,
QuickBase, Locus, Solar-Log). Like the Terra parser, we normalize column
names via an alias map and tolerate extra columns. Required: a timestamp,
an asset identifier (inverter / string / device name), and a kW output.
Optional: an expected kW (used as-is when present; otherwise downstream
correlation defaults to a per-asset average).
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from io import StringIO


# CSV column alias map. Lowercased keys with dashes/spaces → underscores.
COLUMN_ALIASES: dict[str, str] = {
    # Timestamp
    "timestamp": "timestamp",
    "ts": "timestamp",
    "time": "timestamp",
    "datetime": "timestamp",
    "date_time": "timestamp",
    "date": "timestamp",
    # Asset identifier
    "inverter_id": "asset_ref",
    "inverter": "asset_ref",
    "inverter_name": "asset_ref",
    "device": "asset_ref",
    "device_name": "asset_ref",
    "device_id": "asset_ref",
    "string_id": "asset_ref",
    "string": "asset_ref",
    "asset_id": "asset_ref",
    "asset": "asset_ref",
    "name": "asset_ref",
    # Output
    "kw_output": "kw_output",
    "kw": "kw_output",
    "power_kw": "kw_output",
    "power": "kw_output",
    "ac_power_kw": "kw_output",
    "active_power_kw": "kw_output",
    # Expected (optional)
    "expected_kw": "expected_kw",
    "expected_power": "expected_kw",
    "expected_power_kw": "expected_kw",
    "kw_expected": "expected_kw",
    "kw_target": "expected_kw",
    # Irradiance & temp (currently informational, not persisted)
    "irradiance": "irradiance_w_m2",
    "irradiance_w_m2": "irradiance_w_m2",
    "poa_irradiance": "irradiance_w_m2",
    "ghi": "irradiance_w_m2",
    "ambient_temp": "ambient_temp_c",
    "ambient_temp_c": "ambient_temp_c",
    "temperature_c": "ambient_temp_c",
}


@dataclass
class ParsedReading:
    timestamp: datetime
    asset_ref: str  # the customer's identifier — matched against Asset.external_id
    kw_output: float
    expected_kw: float | None
    irradiance_w_m2: float | None
    ambient_temp_c: float | None


def _normalize_key(k: str) -> str:
    return (
        k.lower().strip()
        .replace("(", "").replace(")", "")
        .replace("-", "_").replace(" ", "_")
    )


def _parse_timestamp(s: str) -> datetime | None:
    if not s:
        return None
    s = s.strip()
    # ISO 8601 (with or without tz) — datetime.fromisoformat handles most.
    try:
        if s.endswith("Z"):
            dt = datetime.fromisoformat(s[:-1])
            return dt.replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(s)
    except ValueError:
        pass
    # Common AlsoEnergy / PowerTrack formats
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _coerce_float(s) -> float | None:
    if s is None or s == "":
        return None
    try:
        return float(str(s).replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_scada_csv(content: str | bytes) -> list[ParsedReading]:
    """Parse a SCADA CSV. Skips malformed rows silently; the caller surfaces counts."""
    if isinstance(content, bytes):
        content = content.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(StringIO(content))
    out: list[ParsedReading] = []
    for raw in reader:
        row: dict[str, str | None] = {}
        for k, v in raw.items():
            if k is None:
                continue
            nk = _normalize_key(k)
            row[COLUMN_ALIASES.get(nk, nk)] = v

        ts = _parse_timestamp(str(row.get("timestamp") or ""))
        ref = (row.get("asset_ref") or "").strip()
        kw = _coerce_float(row.get("kw_output"))
        if ts is None or not ref or kw is None:
            continue

        out.append(
            ParsedReading(
                timestamp=ts,
                asset_ref=ref,
                kw_output=kw,
                expected_kw=_coerce_float(row.get("expected_kw")),
                irradiance_w_m2=_coerce_float(row.get("irradiance_w_m2")),
                ambient_temp_c=_coerce_float(row.get("ambient_temp_c")),
            )
        )
    return out
