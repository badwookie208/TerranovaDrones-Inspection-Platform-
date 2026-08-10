# Scoping — the uniform-anomaly module count fails open in the expensive direction (2026-08-10)

**Status:** SCOPED, not built. Needs an owner decision (D1) because every option
changes a customer-facing dollar figure.

**Source:** the 2026-08-10 `ml/` + `thermography/` audit. Finding 2 of 2.

## The finding

`UniformAnomaly.n_distinct_modules` (`ml/inference/solar/thermal/uniform_anomaly.py`)
is the module count that multiplies into `annual_loss_usd` for `module_outage`,
a class carrying `production_derate = 1.0`. It ends:

```python
mods = self.modules
if not mods or any(m.frame_id is None for m in mods):
    return len(mods)                                   # OBSERVATION count
return max(Counter(m.frame_id for m in mods).values()) # DISTINCT count
```

The fallback returns the observation count — one entry per (module, frame) pair.
**The module's own measurement on block 072 says that runs 2.3x higher** than
the distinct count. So when it fires, the most expensive class the platform
detects is billed at roughly 2.3x.

Three things make it worth fixing rather than noting:

1. **It contradicts the module's own stated safety principle.** The docstring
   says, of the deliberate lower-bound behaviour: *"under-stating a loss
   estimate is the safe direction"*. This fallback over-states.
2. **`any()` is all-or-nothing.** ONE observation missing `frame_id` degrades
   the whole group to the inflated count — not a graceful partial.
3. **The warning at the source names a different consequence.** When
   `_frame_key` returns `None`, `ml/inference/solar/thermal/detect.py` logs that
   *module ids cannot be namespaced* — a merge/undercount risk. It says nothing
   about the count inflating, so the log would not lead anyone here.

## Severity: LATENT, not live

`frame_key` derives from `raw_sha256` / `raw_paths`, and the production
extractor stamps `raw_sha256` (`thermography/extract/solar/rjpeg.py`). So the
normal path resolves and the fallback does not fire. Reaching it needs
provenance built some other way — a different extractor, a hand-assembled
provenance dict, or a future ortho path.

⚠️ Latent is not harmless: this is the same shape as the classify trap (#606),
which was also unreachable until a planned change would have armed it.

## Options (D1 — owner decision)

| # | Option | Effect |
|---|---|---|
| **A** | **Flag it and let `production_loss` bracket it.** Attach e.g. `count_is_observation_based` to the anomaly; the report already emits `annual_loss_usd_max` ranges, so the low end can use `n_modules_from_extent` (the independent estimate) and the high end the observation count. | Keeps the number, stops it being quoted as a point estimate. Most consistent with the existing bracket machinery. |
| **B** | **Fall back to `n_modules_from_extent`** — the independent physical estimate (`extent_m / MODULE_SHORT_M`) already implemented on the same class and validated to 1.4% in aggregate. Use the observation count only when extent is also unavailable. | Simplest correct-by-construction fix. Fails in the module's own stated safe direction. |
| **C** | **Refuse to price it.** Emit the finding without a dollar figure when the count cannot be de-duplicated, and name the omission — the pattern `-prod` scope enforcement already uses ("deliver proven findings only and name what they omit"). | Strongest integrity, but a High-severity finding with no cost attached is easy for a customer to under-prioritise. |

**Recommendation: B, with A's flag attached.** `n_modules_from_extent` already
exists, is validated, and fails in the safe direction; the flag preserves the
fact that the count was degraded, which is what a future reader needs.

## Not options

- **Silently keeping the observation count.** It is a 2.3x over-bill on a
  100%-derate class.
- **Returning 1.** Under-states by the full extent of the outage — the exact
  ~30x under-count that `affected_module_count` was introduced to fix.

## Implementation sketch (~80 LOC + tests)

1. `n_distinct_modules`: when `frame_id` is missing, prefer
   `n_modules_from_extent` where extent is known; keep the observation count as
   the last resort.
2. Add `count_basis: Literal["distinct", "extent", "observation"]` to
   `UniformAnomaly` and carry it onto the emitted detection.
3. `tnv/production_loss.py`: when `count_basis != "distinct"`, populate the
   bracket rather than a point estimate.
4. Tests: pin that an observation-count fallback can never produce a HIGHER
   point estimate than the distinct path would; pin the 2.3x relationship as a
   characterisation so a future change to the fallback is deliberate; and drive
   the `frame_id=None` path end to end, since it is currently unreachable in
   production and therefore untested.

## Cross-references

- `ml/inference/solar/thermal/uniform_anomaly.py` — `n_distinct_modules`,
  `n_modules_from_extent`
- `ml/inference/solar/thermal/detect.py` — the `_frame_key is None` warning
- `tnv/production_loss.py` — `_module_count_for`, `_module_count_max_for`, the
  existing bracket
- [[project-derived-number-audit]] — the sibling audit that found the
  performance-ratio double-discount
