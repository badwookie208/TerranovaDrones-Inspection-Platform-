"""
Asset-driven mission planners.

Per ADR-0026 §"Forward work", target planners under this package take a
real-world asset (solar array boundary, substation bay layout, pipeline
segment, field boundary) and produce a vendor-agnostic Mission suitable
for any ``flight_ops.adapters.*`` exporter.

First target: solar arrays — ``flight_ops.targets.solar_array``.

Per ADR-0025 (platform-focus strategic pivot), this package serves the
two IN-FOCUS domains. Substation target planner (``substation.py``) is
forward work; methane + agriculture target planners are STEWARDSHIP per
ADR-0025 — would land only if those domains are reactivated.
"""

from __future__ import annotations

__all__: list[str] = []
