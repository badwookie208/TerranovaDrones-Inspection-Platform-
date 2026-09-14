# Start here

**Who this is for:** you started this week. You have not flown a drone, used a
terminal, or worked with solar panels or substations before.

**What you will have at the end:** one inspection processed and one report you
could send a customer.

**How long:** about half a day of your time, plus roughly an hour where the
computer works on its own.

Every command below was run and checked on 2026-09-06. Where something is
broken today, this document says so instead of pretending.

---

## 1. What this platform does

We fly a drone with a **thermal camera** over a solar farm or an electrical
substation. Broken parts run hotter than working ones, so they show up as
bright spots in a thermal photo.

This platform takes the photos off the drone's memory card, finds the hot
spots, lets a person check each one, and produces a report the customer can
act on.

The one idea that governs everything here: **the platform never claims to have
measured something it did not measure.** You will meet that rule repeatedly.
It is why some steps refuse to continue.

---

## 2. Open the app

⛔ **Do not use the Start Menu shortcuts.** There are two — "TerranovaDrones
Workflow" and "TerranovaDrones Dashboard" — and both point at files that do
not exist. Because of how they are launched, clicking them shows **no window
and no error at all**. Nothing happens, forever. This is a known defect, not
something you did.

The real launcher is:

```
bin\launch_operator.pyw
```

Double-click that file in the repository folder.

**What you should see:** a window with a list down the left — Customers,
Aircraft, Base stations, Sites & Inspections, New Inspection, Dashboard, Audit
log.

If nothing appears, you are missing Python or the dependencies. Ask whoever
set up the laptop; this document cannot fix a machine that was never set up.

### Where this document lives inside the app

The **Learn** entry at the bottom of the left-hand list opens this document,
the glossary, the pre-flight form, and an eighteen-slide training deck with
screenshots of the app. If a button there is greyed out, the file is missing
from this checkout and the screen says where it looked — ask for it rather
than working around it.

---

## 3. Before you can process a real flight

### The thermal camera library (do this once, and expect help)

⛔ **Every real solar inspection needs the DJI Thermal SDK, and nothing
installs it for you.** The setup script installs the ordinary dependencies
only. If it is missing, processing fails part-way through with a message about
`dji_thermal_sdk`.

```
pip install -r requirements-dji.txt
```

⚠️ **That alone is not enough.** The package is a thin wrapper around a native
DJI binary that must be present separately. If processing still fails after
installing it, this is not something you can fix from the documentation — ask
for the SDK binary and where it should live.

This is the single most common way a new person gets stuck. It is a known gap.

### A customer, and a site

An inspection belongs to a **customer** (who is paying) and a **site** (the
solar farm or substation). Both must exist before you can process a flight.

If they already exist, skip to section 4.

To create them, in the app: **Customers → New**, then **New Inspection**.

⛔ **One thing to know before you type a site name.** The app creates a folder
on disk for *every keystroke* as you type. Typing "Sparta" leaves behind
folders called `s`, `sp`, `spa` and `sparta`. They are harmless but they clutter
the site list, and the name cannot be changed afterwards. **Decide the name
before you start typing, then type it once.**

---

## 4. Create the inspection

In the app: **New Inspection**, then work down the left-hand list.

You will be asked for the weather and light conditions at the time of the
flight — air temperature, wind, and how strong the sunlight was. These are not
bureaucracy: the inspection standard requires them, and the platform will
refuse to produce a customer report without them.

Two fields you will not know how to answer, and what to do:

* **Reflected temp** — press the **Same as ambient** button. The sky reflects
  off the panel glass and affects the reading. Using the air temperature is an
  accepted approximation, and pressing that button records that you assumed it
  rather than measured it, so the report says so honestly.
* **Sun elevation** — press **Derive from frames**. The app works it out from
  the photos.

⛔ **Where the app cannot help you today.** If your photos come straight off
the drone's memory card, **there is no field in the app for the photo folder**,
so you cannot finish setting up this kind of inspection in the GUI. You need a
terminal:

```
python -m tnv wizard site
```

Answer its questions. It will ask where the photos are. This is a known gap —
the app can only fully set up an inspection whose photos came from DJI Terra.

---

## 5. Flying

The paper form `customers\_template\PRE-FLIGHT-INTAKE.md` is filled in at the
site. Print it and take it with you.

Some of its rows are marked **STOP IF NO**. They mean what they say — if the
answer is no, do not fly, because the flight will be worthless.

The one that has actually cost a flight:

> **Payload settings — both Wide AND Infrared ticked.**

In December a substation was flown with the payload set to visible-only. It
came back with 220 ordinary photos and **zero thermal photos**. Nobody noticed
until the card was back at the desk. The whole trip was wasted.

The platform now checks this for you. If your mission file says the drone will
not record thermal, processing **stops before it starts** and says:

> the KMZ mission captures 'wide,zoom' — no thermal/IR component. Flying it
> produces visible frames only, and a thermal inspection cannot be built from
> them. Set the payload to record IR in DJI Pilot, re-export the mission, and
> try again.

**What to do:** open the mission in DJI Pilot, set the payload to record
infrared, export it again, and use the new file.

---

## 6. Get the photos off the card and process them

Copy the photos from the memory card into the folder you told the app about.

Then, in the app: open the inspection and press **Run inspection**.

**What you should see:** a checklist of stages ticking off — Card check,
Detect, Analyze, Report — with a progress bar and a time estimate.

⚠️ **Detect takes roughly an hour** on a full flight of about 1,500 photos.
That is normal. The progress bar tells you it is alive. Do not restart it.

If you prefer the terminal, the same thing is:

```
python -m tnv run sites\<your-site-name>
```

For example:

```
python -m tnv run sites\permian-demo-block-a-2026-05-18
```

### If it stops

The app will tell you what happened and what to do. Read the message — since
today it names the actual problem instead of saying "try again".

The most common stop is the **card check**: the number of ordinary photos and
thermal photos do not match, which usually means the thermal camera stopped
part-way through the flight. That is a re-fly, and it is much cheaper to
discover in the field than at the desk — so run the card check before you
leave site if you can.

---

## 7. Review the findings

The computer's job is to find *candidates*. Your job is to decide which are
real.

In the app: **Review queue**. Each item shows a thermal image and a visible
image of the same spot. You decide:

* **Confirmed** — a real fault
* **Rejected** — not a fault. Usually hot ground showing between panels, or
  sunlight glinting off the glass. Those two account for about 96% of the
  false alarms.
* **Not sure** — say so. It is a real answer and it is better than a guess.

⚠️ Expect to reject more than you confirm. On a random sample of one real
flight, about 70% of candidates were not real faults. That is the detector
being cautious, not broken.

**Only findings you confirm reach the customer.** Nothing is sent on the
computer's say-so alone.

---

## 8. Produce the deliverable

### The report

```
python -m tnv.report sites\<your-site-name>
```

**What you should see:** one line — `Report generated: ...\deliverable\...pdf`

⛔ **The README and the daily-workflow document are wrong about this.** They
tell you to run `tnv customer-pdf <site>`. That command does not make the
customer PDF — it writes a labelled image file — and it needs extra arguments.
There is no `tnv report` subcommand either. The line above is the one that
works.

### Which folder it lands in tells you whether you may send it

* `deliverable\` — cleared to send.
* `deliverable_unpublishable\` — **not** cleared. Something about the run does
  not meet the standard yet. The folder contains a `README.txt` saying which
  reason.

Nothing prints this distinction, so **check which folder the file is in**
before sending anything.

### Sending it

```
python -m tnv delivery ship --site sites\<your-site-name> --customer customers\<customer-slug>
```

⛔ **This sends to the customer. There is no confirmation prompt and no undo.**
Check the folder first.

---

## 9. When something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| Start Menu shortcut does nothing at all | Both shortcuts point at missing files — known defect | Use `bin\launch_operator.pyw` |
| `No module named 'dji_thermal_sdk'` | The thermal camera library is missing | `pip install -r requirements-dji.txt`, then ask for the native binary — the package alone is not enough |
| "This inspection is missing a setting the pipeline needs" | The inspection was not fully set up | Open it and press Submit once on Review & Submit |
| "This site is not set up as a substation inspection yet" | No substation details on the site | See `substation-bootstrap.md`, or ask for `tnv wizard substation` |
| "no thermal/IR component" | The mission would not record thermal | Fix the payload in DJI Pilot, re-export, re-run |
| Card check fails on photo counts | The thermal camera stopped mid-flight | Re-copy the card; if the counts are still wrong, re-fly |
| A `**FAIL**` report saying `File does not exist: --help` | Some commands read `--help` as a filename | Known defect. Use `python -m tnv <command> --help` instead |
| Detect looks frozen | It takes about an hour | Check the progress bar is moving; leave it |
| Report is in `deliverable_unpublishable\` | The run is not cleared to send | Read the `README.txt` in that folder for the reason |

---

## What this document does not cover

* **Substations** — see `substation-bootstrap.md`. The review and delivery
  steps are terminal-only today (`tnv substation-adjudicate`, then
  `tnv substation-screening`).
* **Flying itself** — you need a Part 107 certificate and training. This is
  about the software.
* **Words you do not recognise** — see `GLOSSARY.md`.

If you get stuck somewhere this document does not cover, that is a gap in the
document. Say so, so it can be fixed for the next person.
