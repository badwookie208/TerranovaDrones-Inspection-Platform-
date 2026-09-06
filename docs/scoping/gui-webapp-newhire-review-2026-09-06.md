# GUI, web app and new-hire review (2026-09-06)

Four agents: `operator-hmi` (desktop wiring), `frontend` (customer web app),
`operator-ux` (experience design), and `dumb-questions` role-playing a **brand
new employee** with no solar, electrical, drone or programming background.

Two real flights are scheduled for next month — a substation in Ohio and a
solar inverter block — so this is a pre-flight readiness review.

## The headline

**The engineering underneath is careful; almost none of it is reachable by a
new person.** The new-hire agent reached a customer PDF at step 22 — but only
by writing a Python script and setting `PYTHONPATH` by hand, which is the one
thing its brief said it could not do. Every documented command for the final
step failed.

Three defects were fixed immediately because they are live and verified.
Everything else is listed below, ordered, unfixed.

---

## Fixed today (verified, tested, mutation-checked)

### 1. The GUI downgraded substation sensitivity to a cloud-eligible class

`terranova_operator/services/intake_draft.py`

`load_submitted_site` read `[identity].vertical` and fell back to `"solar"`.
**No site.toml on disk carries that key** — 0 of them, and
`tnv.wizard.substation._project_to_toml` does not write one either. Submit then
wrote `out["identity"]["vertical"] = draft.vertical or "solar"`
unconditionally.

Measured end-to-end on a copy of `sites/example-substation-2026-05-22`:

| | old code | with fix |
|---|---|---|
| loaded vertical | `solar` | `substation` |
| written identity | `{'vertical': 'solar'}` | `{'vertical': 'substation'}` |
| **sensitivity** | **`farmer_confidential`** | **`BCSI`** |

`farmer_confidential` is in `tnv.ai.client._CLOUD_ALLOWED_CLASSES`. Opening a
substation inspection and pressing Submit — even to correct a pilot name —
made BCSI imagery cloud-eligible. Silently, with the operator doing nothing
wrong.

It is **the #610 hole reopened from the other side.** That fix added
structural inference as the safety net; `[identity].vertical` takes
PRECEDENCE over it, so writing the wrong value disables the net.

It took **three wrong harnesses** to reproduce — wrong argument
(`load_submitted_site` takes `repo_root, short_id`, not a site dir), wrong
object (`_apply_draft_to_site_dict` RETURNS a new dict rather than mutating),
and an empty draft that skipped the write. Each failure looked like "no bug".

### 2. The customer PDF bypassed the NERC CIP gate

`terranova/backend/app/reporting/view_model.py`

`classified_visibility_clause` exists because the gate was originally applied
only in `defect_service.list`/`get` while three other surfaces read the same
rows unfiltered — each marked by a "Customer-visibility gate (PR 5)" comment.
**`view_model.py:170` carries that exact comment and was never fixed.**

So a `viewer` who gets a 404 on `GET /defects/{id}` for a BCSI/CEII defect
could obtain the same defect — coordinates included, imagery inlined as data
URIs for severity >= 4 — by generating the PDF. `/reports` is gated only by
`get_current_user`.

Verified: zero occurrences of `nerc_cip`, `classification` or `user_role`
anywhere in the report path. Dormant on solar (the field is 422-rejected on
non-substation sites); **arms with the first Ohio finding.**

Fixed by adopting the shared predicate, applied **as for a customer** — the
PDF is the artifact that leaves the building, so the answer must not depend on
who clicked the button. Withheld findings are counted, not silently dropped.

### 3. `python -m tnv.report` raised NameError for every site

`tnv/report.py`

`if __name__ == "__main__": raise SystemExit(cli())` sat at line 922, above
`_emissivity_display` at line 926 — a helper `render_html` calls at line 714.
Run as `__main__`, `cli()` executed before the def was reached.

**Nothing could catch it.** `tnv run` IMPORTS the module, so the body
completes first. `tests/test_report_emissivity_row.py` also imports the
symbol. An import-based test cannot observe a module-execution-ORDER bug.

My first regression test used `--help` — which exits before `render_html` —
so it **also could not fail**. A mutation restoring the bug passed against it.
The test now renders a real site in a subprocess.

---

## Not fixed — ordered by what blocks next month's flights

### A. Nobody can start (blocks everything)

1. **Both Start Menu shortcuts point at files that do not exist** and run
   under `pythonw`, so clicking produces **no window and no error, ever**.
   `bin/` has only `launch_operator.pyw`; the shortcuts name
   `launch_workflow.pyw` and `launch_dashboard.pyw`. `install.ps1` never
   removes the stale folder, so a clean install leaves three shortcuts, two
   dead. 100% hit rate, step one of the documented GUI-first path.
2. **The DJI Thermal SDK is required by every real solar site, installed by
   nothing, documented nowhere.** `install.ps1` installs `requirements.txt`
   only; `requirements-dji` and `Thermal SDK` appear **zero times** in
   `README.md` and zero times under `docs/operator/`. Discoverable only from a
   traceback — and `pip install` alone is not sufficient (native binary).
   Worse: the run WARNS about it at line 6 of its own output, then proceeds
   and fails mid-iteration instead of stopping.
3. **README points at a repo path that does not exist**; `install.ps1` itself
   defaults to the real one.

### B. The documented path is wrong

4. **Both documented delivery commands fail.** They need `render` / `ship`
   subcommands — and `customer-pdf render` writes a PNG + GeoTIFF, not a PDF.
   The command named `customer-pdf` does not make the customer PDF.
5. **Every scaffolded site's README names commands that do not exist**
   (`tnv.validate` / `tnv.analyze` / `tnv.report`); the committed demo's names
   four, three with no file in `bin/`.
6. **`--help` is parsed as a filename** by `tnv.validate`, `tnv.analyze` and
   `tnv.report`, printing a formatted FAIL report with
   "File does not exist: --help". The universal newcomer move produces a fake
   analysis result.
7. **`docs/operator/substation-bootstrap.md` walks through GUI fields that do
   not exist** — bay ID, voltage, modality, a NERC CIP gate panel. This is the
   doc a week-one operator opens for Ohio.

### C. The substation flight has no GUI path at all

8. **A GUI-created site cannot run — even for solar.** `tnv/detect.py:236`
   requires `source_type`, `tenant_id`, `site_id`, `mission_id`; the intake
   writes at most the first, and **there is no field for the photo folder
   anywhere in the app** (`frames_dir` appears only as a read). The intake is
   really a merge-onto-an-existing-scaffold flow and nothing says so.
9. **"Run inspection" runs the SOLAR chain on substation sites** —
   `tnv/run_pipeline.py` contains zero occurrences of `vertical` — and it is
   the panel the operator is LANDED on when reopening an inspection.
10. **Punchlist shows zeros over a completed substation run with a critical
    finding.** It reads `analysis/anomalies.json`; substation writes
    `analysis/substation_detections.json`. Not blank, not a crash — **zeros**,
    which read as "nothing wrong".
11. **Deliver tells the operator to re-run a pipeline that already
    succeeded**, and re-running raises `FileExistsError` because the GUI never
    passes `force`. It knows only `deliverable/`, never
    `deliverable_unpublishable/`, where every substation run lands.
12. **The new quality flags reach the operator nowhere** —
    `grep -rn "quality_flag" terranova_operator/` returns zero hits.
    `wind_not_measured` is the "absent is not calm" distinction and it is
    dropped.

### D. Every failure says the same thing

13. **`workers/base.py:89` emits `type(exc).__name__` and the traceback, but
    never `str(exc)`.** `present_failure` maps four types and drops everything
    else to "This step didn't finish. Try again." — so `KeyError`,
    `ValueError` and `FileExistsError`, the three `tnv` uses to carry
    deliberately operator-readable text, all collapse to advice to retry an
    operation that can never succeed. `tnv/detect.py` had raised a perfect
    sentence: `[detect].tenant_id is missing from site.toml.`

    **This is the cheapest high-value fix in the review: one extra argument on
    a signal.**

### E. Web app

14. **Substation screening output has no path into the web app.**
    `grep -rn "deliverable_unpublishable" terranova/backend` returns zero hits.
    The substation pages read the generic defects endpoint, populated only by
    an edge sender whose own docstring says substation has none. The Ohio
    findings would render as a correct-looking empty state indistinguishable
    from a clean substation.
15. **Substation defect rows have no imagery and no click-through** — no
    `Link` in the detail table, and the frontend type does not carry the image
    URLs the backend already returns.
16. **Next.js middleware protects 7 of 15 route prefixes** — the substation,
    defects, audit and invoices routes are not among them. Not a live leak
    (the API independently validates the token) but fail-open the moment
    anyone adds a server component.
17. **Report generation checks org membership but not per-site assignment**,
    unlike every other per-site read.

### F. Ease of use

18. **~930 interactions for one solar inspection**, of which ~860 are
    adjudication clicks. **Zero keyboard shortcuts exist anywhere in the app**
    — `set_verdict` even carries a comment saying it could back keyboard
    shortcuts.
19. **Substation adjudication is a data-entry protocol, not a review
    interface**: copy a pipe-delimited composite key into a terminal, one
    process launch per verdict. The pipe starts a pipeline in PowerShell if
    pasted unquoted. **Built today; it does not survive contact with a
    non-technical reviewer.**
20. **The GUI creates a directory per keystroke of the site name.** Seven of
    35 entries under `sites/` are keystroke debris. `sites/` is gitignored, so
    nothing flags or cleans them.
21. **40+ undefined terms and no glossary** — zero files matching
    `*glossar*`. `LBD` and `combiner` appear zero times in `docs/operator/`
    yet appear in the config files the operator is told to edit.
22. **`--sensitivity` defaults to `farmer_confidential` on the solar path** —
    an agriculture class whose controlling regulation is a farm-data statute.

---

## Recommended order

Before either flight, in this order. The first is hours, not days, and turns
the substation path from silently wrong into loudly, readably blocked — a
shippable state for a first flight:

1. **#13** — carry `str(exc)` on the failed signal. One argument.
2. **#1, #2, #3** — done today.
3. **#8** — a Flight-data intake panel, so a GUI site can actually run.
4. **#9** — stop offering the solar one-click on substation sites.
5. **#10, #11, #12** — one vertical-aware results reader.
6. **#14** — or accept that Ohio's deliverable is a file rather than a portal
   page, and say so to the customer up front.

**#4, #5, #6, #7** are documentation edits that should follow #8, or they will
be fiction in the other direction.

## What was verified as genuinely fine

`MainWindow` constructs in 1.92 s headless; all 78 operator modules import;
**36 of 36 buttons have live handlers** — no dead controls. `tests/operator`:
902 passed. S3 signing is comprehensive, including the untyped-JSON recursion
that closed #672. Org scoping is consistent across every API route checked.
`detect.py:1493` refuses to overwrite a prior run without `force`;
`review_queue.py:1204` merges rather than replaces human verdicts. The
publishability gate genuinely fires and routes correctly — it just never says
which folder it chose.
