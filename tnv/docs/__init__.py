"""Operator-facing docs + mission-template helpers.

`tnv docs mission-template <site_dir>` emits a starter KML the pilot
imports into DJI Pilot 2 → Edit Mission to configure waypoints,
overlap, and payload toggles. The KML carries the site boundary
polygon (if available) + an inline description quoting the
recommended altitude / overlap / payload from `site.toml`'s
`[flight]` block, mirroring `docs/operator/field-reference.md` §2.

Scope is deliberately narrow: capture what we know (boundary +
recommended params), leave airframe-specific WPML to the pilot in
DJI Pilot 2 where they can verify in-app that Wide + Infrared
payloads are both ticked. A full WPML generator would need to track
each airframe's schema variants — that's a separate arc, not a
fresh-hire-polish item.
"""
