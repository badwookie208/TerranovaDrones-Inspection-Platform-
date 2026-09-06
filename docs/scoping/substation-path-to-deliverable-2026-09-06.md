# Substation: what actually stands between it and a deliverable (2026-09-06)

> **CORRECTED THE SAME DAY.** This memo first concluded "data-blocked,
> not code-blocked -- no line of code changes that". **That was wrong**,
> and wrong in the direction that stops work. I reached it from four
> checks about DATA and WEIGHTS and never once ran the pipeline. When I
> did, it failed on the first frame with an unimplemented stub. See
> "What running it actually showed" below; the original four findings
> stand and are kept verbatim.

## The question

The owner's standing goal is *"solar and substation segment operational as
soon as possible, platform should be able to find faulty parts and able to
report them in a deliverable to customer."*

Solar's half of that is met by the screening deliverable. This memo answers
what stands between substation and the same thing.

## What I measured

Four checks, all cheap and all repeatable:

1. **Real substation sites in the repo: ZERO.** No `site.toml` under `sites/`
   carries a substation vertical. No substation flight has ever been ingested.
2. **Substation imagery on the mounted drives: NONE.** A `-maxdepth 4` sweep of
   `D:`, `G:` and the user profile for `*substation*` / `*switchyard*`
   directories returned nothing outside the repo.
3. **The component classifier is trained on THIRD-PARTY data.** Both
   checkpoints (`0.1.0`, `0.2.0`, **both `-candidate`**) record
   `data_root = .../component_huggingface_andrzejdd_v1`. It has never seen a
   frame this platform captured. Its `class_weights` also zero out three
   classes (indices 0, 4, 7), so those were excluded from the loss entirely.
4. **The thermal anomaly detector has NO trained weights at all.** There is no
   checkpoint directory for it — only `checkpoints/component/` exists.

Nothing under `ml/` is `-prod` for substation.

## What running it actually showed

The four checks above are all about data and weights. **None of them runs
the pipeline**, and concluding "code cannot help" from them was exactly the
error this repo's `verify-premises` file exists to prevent: I verified the
constraints I had NAMED rather than the one that was BINDING.

Driving `tnv.substation.run()` over three real DJI M3T radiometric frames
found **two defects on the critical path, both fixable with no flight**:

1. **`_pose_at` was an unimplemented stub** — `NotImplementedError: Pose
   interpolation binding required`. It failed after yielding **0**
   extractions, so no substation run could ever complete. Its TODO said to
   mirror `methane.ogi._make_pose_interpolator`, **which is itself an
   unimplemented stub** — a dead reference.
2. **`nuc_last_done_utc` reached `_nuc_age_seconds` as an unparsed string**
   from site.toml — `TypeError: unsupported operand type(s) for -:
   'datetime.datetime' and 'str'` on the first frame of every real flight.

The chain is only **two items deep**. With both fixed, the pipeline runs
end-to-end on real radiometric frames and writes an XLSX/KML/GeoJSON
deliverable, with `total_extractions = 6` and the gates firing correctly
(it routed to `deliverable_unpublishable/` and named `nuc_stale` plus the
scaffold extractor version as its reasons).

⛔ **So substation is NOT purely data-blocked.** What remains true is that
the ORTHO extractor is still a stub (`extract_thermal_ortho` raises,
pointing at `solar.ortho.extract_tiles` as its pattern), that the anomaly
head has no weights, and that a real flight is still needed before any
substation number means anything. But the pipeline now RUNS, which it did
not this morning, and that was code.

## What is NOT broken, and should not be "fixed"

`ThermalAnomalyDetector.from_pretrained` raises `NotImplementedError` with a
pointer to the training plan. **That is correct and should be left alone.** It
is a scaffold that FAILS LOUD rather than returning an untrained model whose
outputs would look exactly like measurements. The rule-based NETA ΔT path it
falls back to is honest about being rule-based.

⚠️ The recorded symptom — *"the detector returns the centre of the frame
regardless of input; a planted 65 K fault read 25 °C and ΔT_ambient 0.0"* — is
consistent with running a classifier trained on an unrelated third-party
dataset over a synthetic frame. It is a **symptom of (3) and (4)**, not an
independent bug to chase. Chasing it as a coordinate bug would be work spent
on the wrong layer.

## What unblocks it now

A real substation flight, with the load context NETA severity requires
(`inspection_load_class` must not be `"unknown"` — the gate already refuses
without it) and an ambient reading. The difference after today is that such
a flight now has a pipeline to land in: before, it would have crashed on
frame one and the fix would have been discovered during the engagement.

⚠️ Two things to know before that flight:

* `nuc_last_done_utc` must be the ACTUAL NUC time. The example site.toml
  carries a May timestamp; against July frames that correctly raised
  `nuc_stale` and blocked the run.
* Telemetry must cover every frame's capture time. `_pose_at` deliberately
  REFUSES to extrapolate rather than clamping to the nearest end — a
  clamped pose is well-formed and wrong, and substation findings are
  reported against a named bay.

## What was fixed today, and its limit

`NETA_SEVERITY_TIERS` had non-contiguous bounds, so a ΔT landing in a gap
fell through to no tier, and an overlap could grade one fault two ways. Tiers
are now half-open and contiguous, with the fall-through returning `None` and
logging an error rather than guessing.

⚠️ **That fix improves the GRADER, not the DETECTOR.** A correct tier applied
to a detection from an untrained head is still not a finding. Do not read the
green tests on `test_substation.py` as substation being closer to operational
than this memo says.
