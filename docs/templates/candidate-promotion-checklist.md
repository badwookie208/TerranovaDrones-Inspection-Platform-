# Candidate-promotion checklist

Any commit that ships a new `*-0.X.0-candidate.pt` (or analogous candidate artifact) MUST satisfy this checklist before merge. Established as workstream C of the 66th-follow-up scorecard, codified per the 70th audit-doc follow-up.

The checklist's purpose is to prevent recurrence of the systemic gaps surfaced by retroactive reviews in workstream A: missing `from_pretrained()` wiring in `detect.py`, hardcoded magic-int class tuples, eval-vs-training σ mismatches, selection-vs-promotion-gate inconsistency, documentation drift, post-hoc trainer-variant selection.

## The checklist

### Code
- [ ] **`reviewer` agent run on the diff** before merge. Findings either zero-Critical OR all Critical fixed. Reviewer output archived EITHER at `docs/reviews/<domain>-promotion-review-<YYYY-MM-DD>.md` (preferred for forward-looking work) OR inline in the audit-doc follow-up series (the established pattern for retroactive reviews — see 65th + 67th + 68th + 69th follow-ups). Either convention is acceptable; the 2026-06-15 scorecard gap-#2 closure formalized this dual-path discipline after surfacing that the standalone-file convention had been aspirational while the inline-in-audit-doc convention was the actual practice for the four retroactive reviews. The downstream ADRs (ADR-0013/0014/0015/0016) reference the standalone-file path verbatim; they document the design intent at their authoring moment and are NOT rewritten — this checklist (the canonical operational artifact) supersedes for future decisions.
- [ ] **`detect.py` wiring** — the head's `_construct_head()` calls `Head.from_pretrained()` (with FileNotFoundError fallback for scaffold-mode safety), NOT `Head()` with random init. Verified by weight-diff smoke test vs fresh random init.
- [ ] **`_version.py` row updated** to point at the new stage+version. Stale block comments above the row don't contradict it.
- [ ] **Promotion gate** in trainer: ex-ante threshold(s) AND logic; selection metric MATCHES the promotion criterion (no "linear best then filter" mismatches).
- [ ] **No hardcoded duplicate constants**: class lists, label tuples, σ/threshold values, etc. — imported from the adapter as single source of truth.
- [ ] **Scaffold methods pre-validate inputs BEFORE `NotImplementedError`** (per the 2026-06-30 reviewer-agent findings on the post-pivot 7-day arc; see `docs/reviews/post-pivot-7-day-arc-review-2026-06-30.md` §D1). Any method on a scaffold-stage class that raises `NotImplementedError` MUST also raise `ValueError` / `TypeError` on bad inputs (tenant isolation; type mismatch; range violation) BEFORE the `NotImplementedError`. Rationale: at candidate-stage promotion, bad inputs that previously raised `NotImplementedError` would silently pass into a real implementation — a tenant-isolation regression risk. Precedent: `TilePyramidPipeline.generate()` pre-validates; `StubLaancLookup.max_altitude_ft_agl()` pre-validates. The pattern was applied uniformly to the 7-day-arc scaffolds (geo orthomosaic stitchers; `FaaUasFacilityMapLookup`; 3 vendor adapters' `serialize` + `parse_telemetry`) in commit landing the M1/M2/M3 fixes — this clause is the discipline-architecture-leverage codification + grep-enforceable gate for FUTURE scaffolds.

### Data
- [ ] **MANIFEST.json present** at `ml/training/<domain>/data/<corpus>_v<n>/MANIFEST.json` documenting seed, n_target, schema, license, attribution, honest scope caveats.
- [ ] **Adapter constants by SYMBOL not by VALUE**: any downstream script importing adapter constants does so by name, not by duplicate literal. (Specifically tested: eval scripts that compute ground-truth must import the same σ/threshold/tile-size used at training time.)
- [ ] **`-candidate` filename suffix is unambiguous**: exactly one `*-candidate.pt` per head. Diagnostic siblings carry `-diagnostic-*.pt` suffix, not `-candidate-*.pt`.

### Evaluation
- [ ] **Held-out evaluation script run** at promotion time. Output JSON committed at `ml/training/<domain>/checkpoints/eval_*.json`.
- [ ] **Held-out is cross-distribution** at the team/site/instrument level where possible. If only same-corpus held-out is available, this MUST be documented as a `-candidate` (not `-shadow`) restriction in the model card.
- [ ] **Honest scope caveats** documented in model card + MANIFEST: what the held-out does and does NOT prove; class-coverage gaps; label-derivation circularity; etc.
- [ ] **E2E smoke test produces ZERO candidate-stage orchestrator-caught exceptions** on canonical inputs (added 73rd-follow-up; refined 75th-follow-up). Run `scripts/smoke_test_detect_e2e.py` for the domain; verify the summary shows `SILENT_EXC (candidate): 0`. The silent `try/except Exception` branches in `detect.py` exist for graceful degradation but MUST NOT fire on canonical-input smoke tests for **candidate-stage** dispatch paths — if they do, the orchestrator is wired incorrectly to its trained head (precedent: 70th-follow-up `from_pretrained` gap; 72nd-follow-up channel-mismatch gap). `PASS_WITH_SCAFFOLD_GAP` records are EXPECTED for scaffold-mode heads that haven't been wired yet; future promotion to candidate must close those gaps as part of the promotion commit (precedent: 75th-follow-up TDLAS gap is the documented placeholder).

### Documentation
- [ ] **Model card top-of-card** describes the current canonical state. Lower sections that describe predecessor / scaffold state are clearly marked as historical (`SUPERSEDED <date>`, `historical reference`, etc.).
- [ ] **Synthetic-only `-candidate` convention** (when applicable): the platform permits a `scaffold` → synthetic-only `-candidate` promotion as a deliberate stepping stone, with the honesty discipline encoded per-card via (a) a top-of-card "Training-data caveat — read before any deployment decision" block explicitly stating "The current `-candidate` checkpoint was trained on synthetic data only", and (b) a "Note on synthetic-data candidate" footer in the §Stage promotion criteria that explicitly documents the departure from the strict reading of "`-candidate` = trained on real data". Heads currently at synthetic-only `-candidate` per this convention: `ogi_plume_unet-0.1.0-candidate` + `crop_stress_segmenter-0.1.0-candidate`. The path to `-shadow` STRICTLY REQUIRES a subsequent real-data Stage 1 step per the head's ADR roster; synthetic-only `-candidate` does not advance beyond that stage. This convention is established at the per-card level (precedent: 2026-05-22 onboarding cards) and recognized at the platform level by this checklist amendment (2026-06-15 gap-#4 closure).
- [ ] **Metrics in the card match the committed JSON exactly**. No fabricated numbers; no "TODO post-training" rows remaining when the training is done.
- [ ] **IP framework §4.2 row** updated when a new license class is introduced; verbatim license/attribution string preserved.
- [ ] **Audit-doc follow-up entry** appended to `docs/compliance/regulatory-threshold-audit-2026-05-22.md` referencing the commit, the ADR, the metrics, and the honest scope caveats.

### Compliance posture
- [ ] **Tenant isolation** working agreement #2 — N/A at training-time but the inference path that consumes the new weights MUST enforce it.
- [ ] **NERC CIP** (substation) / **CIPSEA / 7 U.S.C. § 2276** (agriculture) / **NASA / OEM data policy** (other) — license-verbatim verified on host page at commit time.
- [ ] **`-shadow` advancement path** documented in the model card with concrete gating items (e.g., per-tenant operator imagery, cross-instrument held-out, customer-site flight). `-candidate` is NOT a deployment posture.

## When to skip an item

If an item is genuinely not applicable (e.g., a head with zero coverage of one of its taxonomy classes — the model card should EXPLAIN the gap rather than complete the row), document the skip in the audit-doc follow-up with the WHY.

If an item cannot be satisfied at commit time (e.g., reviewer agent is unavailable in the session), the commit must include a follow-up task pointing at the missing item. The retroactive reviews of workstream A (65th / 67th / 68th / 69th follow-ups) are the precedent for how to close such gaps responsibly.

## Where the checklist isn't enforced by tooling

This is a documentation discipline, not a CI gate. The platform's current single-developer / human-in-loop pattern means a pre-push hook would create more friction than it prevents. The 5-pattern honesty framework + per-follow-up audit discipline is the load-bearing control. If the workstream transitions to multi-developer flow, this checklist becomes a PR template + a `.github/PULL_REQUEST_TEMPLATE.md` (out of scope today; flagged for future).

## Related discipline patterns

- Honest withdrawal (ADR-0009 → ADR-0011 precedent).
- Phase A inspection BEFORE bulk download (Stanford lesson).
- License verbatim verification on host page (Roboflow rejection precedent).
- No-fabricated-metrics qualitative-only eval (Mendeley precedent).
- Honest-negative + diagnostic-retention (solar 0.3.0a precedent).
- Take-stock-after-N meta-discipline (66th-follow-up scorecard precedent).

This checklist is the **operationalised** form of those patterns at the moment of a `-candidate` promotion. Use it as a self-check; the audit-doc series is the corrective record when items are missed.
