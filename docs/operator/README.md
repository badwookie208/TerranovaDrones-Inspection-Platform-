# Start here

**New? Read this page first, then work down the list.**

`docs/operator/` holds sixteen files in no order. Opening the folder shows
them alphabetically — `audit-dashboard.md` first, `START-HERE.md`
eleventh — so the one document written for your first day is the one you
are least likely to find. The order below is the real one.

> Generated from `LEARN_RESOURCES` in
> `terranova_operator/screens/learn.py` — the same list the app's **Learn**
> screen renders — so this page and the app cannot drift apart. A test
> checks they still match.

## The path

### 1. Training deck — your first inspection

`docs/operator/training/first-inspection.html`

Eighteen slides, with real screenshots of this app. Start here on day one. Opens in your browser; arrow keys move between slides.

### 2. Start here — the written procedure

`docs/operator/START-HERE.md`

The same journey as the deck, with every command you can copy. Half a day, plus about an hour where the computer works alone.

### 3. Glossary

`docs/operator/GLOSSARY.md`

Plain-English meanings for every term you will meet — ΔT, emissivity, irradiance, bypass diode, publishable.

### 4. Pre-flight intake form

`customers/_template/PRE-FLIGHT-INTAKE.md`

The paper form filled in at the site. Print it and take it with you. The rows marked STOP IF NO mean it.

### 5. Substations

`docs/operator/substation-bootstrap.md`

Substation review and delivery are terminal-only today. This explains what the app cannot yet do for you, and what to run instead.

### 6. Substation first-flight checklist

`docs/operator/substation-first-flight-checklist.md`

Read this before planning a substation flight, not on the day. Several items are phone calls to the utility that cannot be made from site, and one of them decides whether the imagery can be processed at all.

## Not on this path

Reference, not training. These assume you already know the job, and
several describe screens that have since changed:

- `daily-workflow.md`, `how-to-run.md` — long-form reference. Useful once
  you have run an inspection; misleading as a first read.
- `runbooks/` — **founder audience, not operator.** One opens "founder, at
  3am". Nothing in there belongs to your first week.
- `migration.md`, `stewardship-mode.md`, `shadow-comparison.md`,
  `audit-dashboard.md`, `wizard-family.md`, `customer-onboarding.md`.

## If a command here does not work

Say so rather than working around it. Stale instructions are worse than
missing ones because they are followed confidently — several commands in
the reference documents named subcommands that did not exist
(`tnv analyze`, `tnv customer-pdf <site>`, `tnv delivery <site>`). Those
are corrected, `tnv validate` has been registered as a real subcommand,
and every command on this path is checked against the launcher by a test.

