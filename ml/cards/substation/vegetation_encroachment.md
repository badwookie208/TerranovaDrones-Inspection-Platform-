# Model card: `vegetation_encroachment`

Model version (current stage): `vegetation_encroachment-0.1.0-scaffold`

## Intended use

Detection of vegetation regions within a substation's right-of-way (ROW)
from a visual-RGB drone or handheld capture. Consumes the `(H, W, 3)`
uint8 (or float32 linear) RGB payload from
`thermography.extract.substation.extract_rgb_frame`.

Emits `SubstationDetection` records with `head_key="vegetation"`,
WGS84-projected polygon geometry around each vegetation region, and a
scaffold severity slug (`monitor` / `minor` / `major`) computed from
bounding-box area only.

Primary use cases:

- Identifying brush, grass, and small-tree encroachment into the
  substation fenceline and switchyard.
- Pre-flagging vegetation that may require trimming before the next
  inspection cycle.
- Operator situational awareness during walk-around inspections.

## Out-of-scope use

- Clearance-distance computation to live conductors. The detector emits
  `vegetation_height_estimate_m = None` ALWAYS in the scaffold; clearance
  distance requires structure-from-motion or LiDAR-derived heights from
  the `geo/` photogrammetry pipeline (not yet shipped).
- Tree-species classification.
- Wildfire-risk grading (would require fuel-load + dryness signals).
- Inspections under poor lighting (low sun angle, deep shadow over the
  switchyard) where the ExGreen index loses discriminative power.
- **Any quantitative regulatory or warranty reporting** while the
  version stage is `-scaffold`. Vegetation severity here is a bbox-area
  proxy; real severity is a function of clearance distance per
  NESC §232 / OSHA 1910.269 minimum-approach-distance tables.

## Training data

TODO — the scaffold is statistical (ExGreen index threshold), not
learned. A learned semantic-segmentation variant (DeepLab-style or a
fine-tuned segment-anything checkpoint) is on the candidate-stage
roadmap; data acquisition requires:

- Operator-drawn vegetation polygons on substation ROW imagery.
- Diverse seasonal / lighting coverage (dormant winter grasses look
  brown but still encroach; summer foliage saturates the green channel
  and confuses simple thresholds).
- Negative examples (gravel, painted concrete, shadow-on-gravel) that
  the scaffold thresholds confuse with vegetation.

NERC CIP classification of substation ROW imagery is typically `public`
or `unknown` (depending on whether the captures include energised
bay equipment in the background); confirm before any commit.

## Eval data

Documented benchmark target: **IEEE PES Substation Inspection
benchmarks**, vegetation-encroachment subset. The harness at
`ml/eval/substation/evaluate.py` is the only sanctioned way to populate
the metrics table below.

## Metrics

| Metric                       | Value              | Notes                                                |
|------------------------------|--------------------|------------------------------------------------------|
| Instance F1 @ IoU 0.3        | TODO post-training | Hungarian-matched polygon F1 over vegetation records |
| Bbox-area severity agreement | TODO post-training | scaffold-only; replaced by clearance-based severity  |
| Clearance MAE (m)            | TODO post-training | requires `geo/` photogrammetry; not yet computable   |

## Known failure modes

- **Cast shadows mistaken for shrubs.** Dark areas on the ground (cast
  shadows of substation structure, shaded gravel under transformers)
  can read as low-saturation green to the ExGreen index when combined
  with subtle blue-channel imbalance from atmospheric scattering. The
  detector emits these as false-positive vegetation regions; operators
  should cross-check against a midday capture without strong shadows.
- **Dry-grass yellow vs vegetation confusion.** Dormant winter grass
  and dry summer grass are yellow-brown — ExGreen is near zero — and
  the detector misses them entirely. Real encroachment risk does NOT
  disappear when grass goes dormant (dormant fuels are a fire risk),
  so the scaffold is operationally inadequate for this case. A learned
  segmenter trained on dormant-season imagery is required.
- **No height estimate (stub).** `vegetation_height_estimate_m` is
  ALWAYS `None`. Real encroachment severity is clearance distance to
  live conductors; without heights we cannot compute clearance. Severity
  tiers from the scaffold are a bbox-area proxy and MUST NOT be cited
  as regulatory evidence.
- **Through-fence vegetation outside the ROW.** Encroachment OUTSIDE
  the substation fence is not necessarily a substation concern but
  WILL appear in the detector's output. Operators must filter against
  the substation footprint polygon (handled by the review-UI overlay).

## Regulatory note

- **ANSI/IEEE C2 (National Electric Safety Code) Rule 232** defines
  minimum clearance distances between vegetation and energised
  conductors, keyed by voltage class. The scaffold detector does NOT
  compute clearance and therefore cannot certify NESC compliance.
  Clearance computation requires structure-from-motion or LiDAR-derived
  heights from `geo/` (not yet shipped).
- **29 CFR § 1910.269 Table R-6** (OSHA minimum approach distance for
  live-line work) is the relevant standard for operator-encroachment
  scenarios; not directly relevant to vegetation, but mentioned because
  severity framing for "vegetation in the approach corridor" derives
  from it.
- **NERC FAC-003-5** (Transmission Vegetation Management Standard) —
  applies to applicable transmission lines (200 kV and above per the
  standard's Applicability section, plus certain interconnections), not
  strictly to substations, but utilities with integrated VM programs
  use the same risk language for substation ROW. False-negative
  consequences scale with the connected transmission asset.
- **NERC CIP-011-3 / 18 CFR § 388.113 (CEII)** — vegetation-
  encroachment captures often include energised bay equipment in the
  background, which can pull the imagery's classification up to `BCSI`
  / `CEII`. The operator must set the classification explicitly in
  `site.toml`; the platform-wide publishability gate refuses to publish
  anything but `"public"`.
- **Consequences of false negatives** (utility legal-team language):
  A missed encroachment can lead to a vegetation-induced fault (arcing
  to ground through wet foliage) or a wildfire ignition during dry
  season. The 2018 Camp Fire originated from a transmission-line /
  vegetation-adjacent failure; the post-event liability landscape (PG&E
  bankruptcy, AB-1054 California wildfire fund) is the operative
  context for utility customers in fire-prone jurisdictions. Bias the
  detector toward recall, but recognise that the scaffold is
  structurally recall-weak (no dormant-season recall, no height-based
  severity). Scaffold-stage records MUST NOT be surfaced to customers
  — the `tnv/substation.py` publishability gate enforces this.

## Maintainer / contact

TODO — assign on candidate-stage promotion.
