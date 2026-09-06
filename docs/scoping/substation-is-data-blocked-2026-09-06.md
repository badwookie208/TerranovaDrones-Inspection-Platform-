# Substation is DATA-blocked, not code-blocked (2026-09-06)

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

## What that means

The remaining substation training data is `synthetic_v1` and
`thermal_anomaly_synthetic_v1` — both synthetic. So every substation number
the platform can currently produce rests on either synthetic data or a
third-party dataset, and **no line of code changes that**.

⛔ **Substation cannot reach a customer deliverable without a real substation
flight.** This is the same shape as the solar census: a DATA blocker wearing
the costume of a model blocker. It is worth stating plainly because it is the
kind of gap that invites months of coding against synthetic fixtures.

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

## The one thing that unblocks it

A real substation flight, with the load context NETA severity requires
(`inspection_load_class` must not be `"unknown"` — the gate already refuses
without it) and an ambient reading. Everything downstream of that already
exists in scaffold form and is gated honestly.

## What was fixed today, and its limit

`NETA_SEVERITY_TIERS` had non-contiguous bounds, so a ΔT landing in a gap
fell through to no tier, and an overlap could grade one fault two ways. Tiers
are now half-open and contiguous, with the fall-through returning `None` and
logging an error rather than guessing.

⚠️ **That fix improves the GRADER, not the DETECTOR.** A correct tier applied
to a detection from an untrained head is still not a finding. Do not read the
green tests on `test_substation.py` as substation being closer to operational
than this memo says.
