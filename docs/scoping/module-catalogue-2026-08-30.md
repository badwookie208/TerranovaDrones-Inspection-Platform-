# Name the module; stop inferring its size

**Status:** ✅ **SHIPPED** 2026-08-30 (data layer + site key). The lattice
self-check is the follow-on PR.
**Date:** 2026-08-30
**Domain:** `config/module_profiles.toml`, `tnv/module_profiles.py`,
`tnv/detect.py::_module_dims_from_cfg`
**Owner decisions 2026-08-30:** data layer + intake field only (no GUI screen
yet); the self-check warns and records, and never auto-applies.

## Why

Every length the platform reports traces back to one anchor, and until
2026-08-30 that anchor was a barometer. `module_width_m` carried **1.13 m** for
block 087 — inferred from that site's own imagery, whose GSD turned out to be
~11% high — against a real **1.002 m**. Wrong by 12.8% for six weeks, and
"confirmed" once by an RGB cross-check that shared the same error. See
[`gsd-per-sortie-calibration-2026-08-30.md`](gsd-per-sortie-calibration-2026-08-30.md).

What settled it was the owner reading the sticker on the back of a panel.

⇒ **A model number is a fact the customer already has** — nameplate, as-built,
O&M binder. Recording it turns a per-site inference into a per-site lookup.

## ⛔ Checked first: this is catalog-shaped, and the G8 arc nearly rebuilt one

`config/aircraft_profiles.toml` + `tnv/aircraft_profiles.py` (G7) and
`basestation_profiles` (G8 β1) already exist. This mirrors them rather than
inventing a shape: best-effort TOML under `config/`, a dataclass, a corrupt
file degrading to an empty catalog. Nothing module-shaped existed — verified by
grep across `tnv/`, `ml/`, `config/`, `terranova_operator/`.

## 🔑 What is NOT in the catalogue, and why

**The inter-module gap.** The row pitch is `width_m + gap`, but the gap is how
the installer clamped the panels to the rail — measured 1.7–11.8 mm across four
block-087 flights, and two sites with identical modules will not share it.
**`gsd_calibration`** likewise belongs to a sortie's altitude reference, not to
the glass.

This is the same device-vs-setup split the base-station catalog already made:
antenna height is measured at the tripod every setup, so it lives in the flight
record, not in `basestation_profiles.toml`. Both stay per-site in `[array]`.

## 🔴 The contradiction rule

`resolve_module_dims` **raises** `ModuleProfileConflict` when `[array]` carries
both a `module_model` and explicit dimensions that disagree by more than 1 mm.
It does not pick a winner.

These dimensions set the pitch that subdivides a row into modules ⇒
`module_key` ⇒ `module_id` ⇒ the re-key that **1,425 adjudications** and 1,274
verdict stamps join through. Measured 2026-08-18, a **0.088%** change
re-indexed modules on 1 of 60 frames; a contradiction here would be a 12.8%
one. Silently preferring either source would move labels onto different glass
and report success.

⚠️ No existing site can trip it — `module_model` is a new key. An **unknown**
model warns and falls back: an incomplete catalogue is not a contradiction.

## The cell-grid guard

`cells_across x cell_mm` must fit inside the frame with plausible margin
(block 087: 1002 − 996 = 6 mm). A mistyped row is then caught by its own
arithmetic: 6 × 182 = 1092 mm of cells in a 1002 mm frame is 90 mm of overhang.

⭐ That is precisely the 2026-08-28 error — an M6 module's grid read as M10.
**182 mm IS a manufactured size, which is why it was believed. So is 166 mm.**
A quantised value matching a catalogue entry is weak evidence when the
catalogue has several entries inside your error bar.

## Tests

22, seven of them verified RED by mutation: silently preferring the catalog on
a contradiction, raising on an unknown model, ignoring explicit dims, accepting
a boolean dimension, a cell guard that always passes, a case-sensitive lookup,
and a corrupt catalog that raises instead of degrading.

The back-compat property is pinned directly: a site with no `module_model`
resolves exactly as it did.

## ⏭️ Next: the lattice self-check

With the model known, the module lattice is a free ruler in every frame. Each
flight can measure its own along-row pitch and compare it to the datasheet —
the measurement done by hand on 2026-08-30, automated.

Owner decision: **warn and record, never auto-apply.** A mismatch means EITHER
a wrong model OR a wrong altitude and the check cannot tell which; and a check
that writes the calibration it validates can never disagree again.

⚠️ Threshold must clear the measured per-flight scatter: a good sortie ranged
−0.2% to **+6.3%**, while the bad one sat at +10.3 to +11.2%.

## Related

- [`gsd-per-sortie-calibration-2026-08-30.md`](gsd-per-sortie-calibration-2026-08-30.md) — why this exists.
- [`equipment-catalog-arc-2026-08-09.md`](equipment-catalog-arc-2026-08-09.md) — the catalog pattern, and the device-vs-setup split.
- [`crop-registration-2026-08-12.md`](crop-registration-2026-08-12.md) — what the dimensions feed.
