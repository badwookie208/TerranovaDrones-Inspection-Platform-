# Pilot/tech newcomer assessment — 2026-06-26

**Persona**: newly hired Solar Field Tech / Drone Pilot. Knows DJI Terra +
basic PV (modules, strings, inverters). Doesn't know git, terminals, env
vars, Python, what "wizards" or "stewardship mode" mean. Got a Windows
laptop with the platform installed. Told: *"do an inspection for our
newest customer, get them a report by Friday."*

**Lens applied**: strategic-direction priority 2 (fresh-hire-with-no-
computer-experience can operate; GUI-first; no `python -m tnv` references
in operator surfaces; no "open a terminal and run" friction).

**Surface coverage**: this is the fifth fresh-hire assessment of the
operator side; #177 (2026-06-24) covered the Qt GUI from a "drone-
experienced + zero-coding" lens and closed 4 sev-2 items. This pass
applies the SAME lens but to the **entry-point surfaces** the tech sees
BEFORE they ever open the GUI: README + install.ps1 + field-reference.md +
the cross-reference docs.

**Approach**: cold walkthrough. Pretend I just got my laptop and need to
do a real inspection. Catalog every moment of friction or wrong-language
hit.

---

## Findings, ranked

### Sev 1 — blocks the workflow

**S1.1 — `templates/mission_templates/` is empty.** `README.md` Phase 4
says *"Fly the mission using `templates\mission_templates\m3t-pv-area-
route.kmz`"*. `docs/operator/field-reference.md` §2 references it for the
M3T at 40m AGL AND the M400 + H30T template at `m400-h30t-pv-area-
route.kmz`. **Neither file exists** — the directory is empty on disk.

Impact: a fresh-hire pilot reads the README, opens File Explorer to load
the KMZ into DJI Pilot 2, finds nothing, has no idea whether their
install is broken or whether they're supposed to make their own. Blocks
their first flight cold.

Fix scope: either (a) commit the canonical KMZ templates if they're not
customer-sensitive, OR (b) replace both references with `"ask the lead
pilot for the current site KMZ — they're customer-specific"`, OR
(c) document a `tnv wizard mission-template <site_dir>` generator
that emits a starter KMZ from the site's boundary geometry. Whichever
the team picks, the README + field-reference.md must agree on what to
say. 30-min docs PR if (b); proper generator is a separate arc.

### Sev 2 — major friction; fresh-hire reaches for the wrong tool

**S2.1 — `README.md` "Per-inspection workflow" section is 100% CLI.**
Lines 36–67. Five phases, all shown as `.\bin\tnv.cmd <subcommand>`. No
GUI walkthrough in the README at all — the GUI gets a single line under
"Two ways to drive the platform" ("Desktop GUI — Start Menu →
'Terranova Operator'"), then disappears. `docs/operator/daily-
workflow.md` IS GUI-first (5-phase table with "GUI panel" as col 2, CLI
collapsed to `<details>`), but a fresh-hire reads the README first and
never gets there.

Strategic-direction priority 2 explicitly bans `python -m tnv` from
operator-facing docs (GUI-replaces-CLI arc #178–#183 swept those). The
README's CLI-only walkthrough is the same anti-pattern in `tnv X` form.

Impact: a fresh-hire who's never opened PowerShell reads the workflow
and concludes "I need to learn PowerShell to do this job."

Fix scope: refactor the README's "Per-inspection workflow" section to
match `daily-workflow.md`'s GUI-first shape — five phases with the GUI
panel column primary, the `tnv X` form collapsed in a "Power-user CLI"
sidebar (same `<details>` pattern). 30-min docs PR. The CLI examples
can stay; just need to be visually demoted.

**S2.2 — `README.md` Quick Start assumes git knowledge.** Lines 16–17:
*"# 1. Clone the repo / `git clone <internal-remote> C:\Terranova\
Inspection-Platform`"*. The fresh-hire persona doesn't know what `git`
is and isn't going to be running it.

Impact: install path stalls at step 1 unless someone has already cloned
the repo for the tech (the laptop image probably ships with it). If a
laptop image DOES ship with the repo cloned, step 1 is misleading
clutter. If it doesn't, step 1 is impossible-for-the-tech and the
process is "ask IT to clone it for me."

Fix scope: rewrite the Quick Start to assume the laptop image either
(a) has the repo already cloned + `install.ps1` is the first action, OR
(b) the operator just downloads a zip from the internal share. Decide
which one is real, then write that. 15-min docs PR. Either way, drop
the git step from the operator-facing README — git belongs in a
separate developer-onboarding doc.

**S2.3 — `install.ps1` final message tells the tech to "Review
`docs\operator\field-reference.md`" without saying HOW to open it.**
Lines 187–188. A markdown file double-clicked on Windows opens in
Notepad (or VS Code if installed) — Notepad renders raw `#` and `|`
syntax instead of formatted headings + tables. A fresh-hire sees a
wall of pipes and asterisks and assumes they did something wrong.

Fix scope: install.ps1 should either (a) print the absolute path to a
rendered PDF generated from the markdown at install time (since Pandoc
is already installed in Step 4), OR (b) print a `Start-Process` command
that opens the file in the default browser as HTML via `code` or
`Pandoc`, OR (c) print the actual content of §1's IEC table inline. 30-
min PR. (a) is the cleanest — bake a `tnv docs render-field-reference`
helper that emits `docs/operator/field-reference.pdf` and points the
installer at it.

### Sev 2 — doc inconsistency that misleads the tech

**S2.4 — `docs/operator/migration.md` surface→workflow table says
"Scaffold substation | (CLI only)"** in the GUI column (line ~35),
but `docs/operator/daily-workflow.md` Phase 2 says *"In the operator
GUI: click **New Inspection → Customer & Site** ... choose **Solar** or
**Substation** as the vertical."*

Impact: a fresh-hire who reads migration.md first concludes substation
work requires CLI; the tech who reads daily-workflow.md first goes to
the GUI for substation. They can't both be right. If the GUI does
handle substation now (which the customer-form schema parity arc #142
suggests), migration.md is stale.

Fix scope: verify which is correct, update migration.md to match.
10-min docs PR. (Bonus: add a drift-guard test that pins the surface→
workflow table against either NAV_ENTRIES or a per-screen registry so
this kind of drift fails CI.)

### Sev 3 — minor cleanup; doesn't block but bleeds dev-speak

**S3.1 — `install.ps1` final message lists deprecated PS1 wizards as
"Advanced / devops scripts"** (lines 190–191): *"bin\tnv-test.ps1 /
tnv-review.ps1 / tnv-sca-scan.ps1 / tnv-audit-tail.ps1"*. The wizard
family deprecation banner (per #144 + later sweeps) tells operators to
stop using PS1 wizards. Surfacing them in the install-completion
message resurrects the muscle memory the deprecation arc was trying to
kill. Also: `tnv-sca-scan.ps1` (software-composition-analysis) is a
developer tool, not a tech tool — it has no business in the
operator-facing install message.

Fix scope: delete those two lines from install.ps1. 5-min PR. If the
team wants to keep a pointer to internal devops scripts, route it
through `docs/dev/internal-scripts.md` and link from a dev-onboarding
doc, NOT the fresh-hire install output.

**S3.2 — `field-reference.md` line 4 references the CLI form
verbatim**: *"The IEC §6.2 acquisition checklist enforcement is
automated by `tnv wizard preflight` — this page is the **conditions you
check while still on the ground...**"*. The GUI-replaces-CLI doc audit
arc swept most operator docs to GUI-primary, but field-reference.md's
intro paragraph still leads with the CLI form. Per the established
template the CLI should be in a sidebar, not the lede.

Fix scope: rewrite line 4 as: *"The IEC §6.2 acquisition checklist
enforcement is automated by the operator GUI's **New Inspection →
Acquisition conditions** panel (or `tnv wizard preflight` from the
power-user CLI)."* 5-min docs PR.

**S3.3 — Qt nav-rail label `"Sites && Inspections"` may render as
"Sites && Inspections" literal** (per `terranova_operator/navigation.py`
line 23). `&&` is Qt mnemonic syntax for QAction/QPushButton — but
`QListWidget.setItemText()` treats `&` as literal text. **Verify in a
running GUI**: if it actually renders as `Sites && Inspections`
verbatim, that's a sev-2 visible-string bug. If Qt is somehow honoring
the mnemonic via HTML rendering in this widget, it's fine. Without
running PySide6 from this assessment I can't be certain.

Fix scope: run the GUI and screenshot the nav rail; if doubled & shows,
change to single `&` in NavEntry. 1-line code fix + 1 visual test.
5-min PR.

---

## What this assessment doesn't cover

- **Actually launching the Qt GUI** — needs running PySide6 + Windows
  desktop; couldn't exercise from this session. The 5 nav screens are
  surveyed by code-reading only. The previous #177 cycle was a real
  GUI walkthrough and closed the items findable that way (Slug →
  Short ID, MainWindow status-bar repo-path leak, Audit → Audit log
  nav, Customers footer path leak). This assessment is the *layer
  before* the GUI: docs + installer + entry-point messaging.
- **Field tablet flow** (`terranova/frontend/src/app/field/...`) —
  built for the customer's field crew, NOT the operator/pilot. Out
  of persona.
- **Customer SaaS frontend** — also out of persona. The pilot only
  knows that "the customer gets a PDF + maybe a web link"; they don't
  log into the SaaS themselves.

## Recommendation

Bundle the **Sev 1 + Sev 2 items into one polish PR**:
- Commit a canonical KMZ template (or pick fix option from S1.1)
- Refactor README's "Per-inspection workflow" to mirror daily-
  workflow.md's GUI-first shape
- Rewrite README Quick Start to drop the git step
- Make install.ps1 emit a PDF-rendered field reference + open command
- Fix migration.md substation row

Expected scope: ~400 LOC across docs + 1 install.ps1 change + maybe 1
new `tnv docs render-field-reference` helper. Fits [[feedback-small-
bite-prs]] sweet spot.

**Sev 3 cleanup** (PS1 list in install message, field-reference.md CLI
lede, Qt && label) is a separate 60-LOC trailing PR; can ship together
with the Sev 1+2 batch or be deferred.

The biggest reframe from this assessment: **the README is the first
thing every fresh-hire reads, and right now it presents the platform as
CLI-first**. The GUI-first arc swept every doc EXCEPT the front door.
Closing the README-Quick-Start gap is the highest-leverage UX move
on the operator side.
