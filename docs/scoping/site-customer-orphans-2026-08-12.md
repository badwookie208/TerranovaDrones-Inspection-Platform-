# Sites that display a customer name but belong to no customer

**Status:** **SCOPED, not started.** Two owner decisions below (D-ORPH1, D-ORPH2)
before any code or any backfill.
**Date:** 2026-08-12
**Domain:** `terranova_operator/services/customers.py`,
`terranova_operator/screens/sites.py`, `terranova_operator/screens/intake_panels/
review_submit.py`, `bin/tnv-new-site.ps1`.
**Found by:** trying to open block 087's review queue in the operator GUI. The
site was not under Acme Energy or Orsted; it was in `[Unassigned / Demo]`, and
finding that took a code read rather than a look.

## The measurement

`customers.py` states the contract plainly: *"A site is associated with a customer
when its `[customer].slug` exactly matches a customer's `[identity].slug`. Sites
with a missing slug, an empty slug, or a slug that points at no on-disk customer
are surfaced as orphans."*

**16 of 25 sites on this disk are orphans**, and they share one shape:

| `[customer]` keys | count | grouped under a customer? |
|---|---|---|
| `logo_path`, `name` | 15 | ❌ no |
| *(empty)* | 1 | ❌ no |
| `logo_path`, `name`, `slug` | 6 | ✅ yes |
| `name`, `slug` | 3 | ✅ yes |

The orphans include **every real Permian validation flight**: blocks 066, 072
(×3), 085 (×3), 086, 087 (×4), and `permian-r1-full` — alongside genuine fixtures
(`example-methane`, `example-agriculture`, `permian-demo-block-a`).

⇒ The bucket labelled `[Unassigned / Demo]` currently holds **real customer flight
data and demo fixtures in the same list**, with nothing distinguishing them.

## Two writers produce this, and neither is doing anything wrong

1. **`bin/tnv-new-site.ps1` ad-hoc mode.** Its own docs: mode 1 takes
   `-CustomerSlug` and cascades from a profile; mode 2 takes `-CustomerName`
   alone and "creates an ad-hoc site without a customer profile. Used for
   prospect demos or one-off pilots." Slug is `"Optional but preferred"` — i.e.
   the guardrail is a docstring.
2. **The GUI intake.** `intake_draft.py:251-254` *does* write
   `{"slug": draft.customer_slug, "name": draft.customer_name}`, so a GUI site
   with a picked customer is fine. But `review_submit.py::_on_submit` validates
   **only `short_id`**. An unset slug submits silently, and the Review panel
   prints `customer slug:  (unset)` in a summary block the operator scrolls past.

⇒ Not a broken writer. **A missing link that no surface treats as a problem.**

## 🔑 The underlying shape

`[customer].name` and `[customer].slug` are two representations of one fact, and
**everything the operator READS uses the name while the only thing that GROUPS
uses the slug.** Block 087 displays "Permian Validation (Test Tenant)" on its
site row, in the report, and in the assistant context — while being unreachable
under any customer. The two cannot be reconciled by looking at the screen, which
is why this survived until someone needed the pipeline panels.

Same family as the recurring lesson in [[feedback-verify-premises-before-building]]:
one quantity derived in two places drifts, and the drift is invisible from the
surface that shows only one of them.

## ⛔ What NOT to do

**Do not bulk-write slugs into the 16 files.** Three separate reasons:

* Several are **real customer records**, and `sites/` is gitignored (#557) — an
  on-disk edit to a real flight's `site.toml` is not reviewable in a PR.
* `permian-demo-block-a-2026-05-18` is a **committed fixture**; editing it drifts
  the demo bundle (see [[feedback-demo-drift-restore]]).
* The name→slug mapping is **a claim about who the customer is**, not a
  formatting fix. "Permian Validation (Test Tenant)" is not self-evidently
  Orsted/`permian` — that is D-ORPH2 below.

⚠️ And any edit must write bytes from Python and verify by re-parsing: PowerShell
has corrupted `site.toml` twice on this box (BOM) and a source file once
(mojibake) — see [[reference-powershell-bom-breaks-toml]].

## Proposed shape

**PR-1 — make the orphan state visible at the moment it is created.** GUI Submit
warns when `customer_slug` is unset, naming the consequence in operator language:
*"This inspection will not appear under any customer on the Sites screen."*
Warn, not block, until D-ORPH1 is decided. Cheap, no migration, and it stops the
population growing.

**PR-2 — make it visible where it is discovered.** Split the `[Unassigned / Demo]`
bucket, or at minimum show the orphan rows' `customer.name` in the list so a site
claiming a customer it is not linked to is legible. Today the label implies
"demo", which is wrong for 11 of its 16 members.

**PR-3 — an "Assign to customer" action on the Sites screen.** Fixing one site
should be a click, not a TOML edit — the fresh-hire-operator bar in the strategic
direction rules out "open site.toml and add a line". This is also what makes any
backfill safe, because it goes through one validated writer.

**PR-4 — backfill, per-site and deliberate**, only after D-ORPH2, and only for
sites whose customer is unambiguous.

## Decisions owed

**D-ORPH1 — should a customer be REQUIRED to submit an inspection?**
Blocking is the stronger guarantee, but `tnv-new-site.ps1` mode 2 exists
deliberately for prospects with no profile yet, and the GUI should not be
stricter than the documented workflow without that being a decision. A middle
option: require either a picked customer OR an explicit "no customer yet" tick,
so the state is chosen rather than defaulted — the same shape as the reflected-
temperature assumption capture in #563.

**D-ORPH2 — what is "Permian Validation (Test Tenant)"?**
Is it Orsted (`permian`), or is it deliberately a separate internal test tenant
that should get its own `customers/` profile? This decides whether 11 sites join
Orsted or a new slug, and it is a business fact this repo does not contain.
⚠️ Note the backend already carries a distinct tenant for this work
(`001199be-…`, org slug `permian-validation`), which is evidence for "separate
tenant" — but the operator-side `customers/` directory is a different registry
and the two have never been reconciled.

## Not affected

* **Adjudication is not blocked.** Block 087 is reachable today via
  `[Unassigned / Demo]`; this is a findability and data-hygiene problem, not a
  functional one.
* **`detect` / `analyze` / `report` do not read `[customer].slug` for anything
  load-bearing** — the `-prod` scope gate keys off `[site].location_id`
  (`tnv/detect.py`), not the customer. So no run has been mis-gated by this.
* **Report branding still works** on orphan sites; it falls back to
  `[customer].name` + the repo logo.
