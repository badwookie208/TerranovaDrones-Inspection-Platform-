# 420MW Pilot → Paid Conversion: Report-Delivery-Day Script

Pre-scripted talking points for the conversation that happens **when you hand
over the pilot report**. The goal of the pilot was never the free flight — it
was to earn the right to this conversation. Don't wing it; the ask lands
better when the number is on the table clearly and calmly.

**Target ask: ~$111,500/yr recurring** (420 MW, quarterly; census figures — see the 2026-10-19 note in the pricing recap). See the math in the [pricing recap](#pricing-recap) below.

---

## The arc of the conversation

1. **Deliver value first, in person.** Walk the report. Show the anomalies you
   found, what they mean for generation/revenue, and which ones are actionable
   now. Let the work speak before any pricing comes up.
2. **Anchor on what the findings are worth.** Tie a couple of the real defects
   to lost production or fire/O&M risk. "These [N] hotspots on strings [X] are
   costing you roughly [$Y/yr] in lost generation, and this bypass-diode
   failure is the kind that escalates."
3. **Make the ask.** Clear, specific, one number. (Script below.)
4. **Handle the objection.** (Playbook below.)
5. **Get a next step, not just a nod.** A signed MSA, a scheduled Q3 flight, or
   a named decision-maker + date. A "this is great, we'll be in touch" is a
   soft no — convert it to a concrete next action before you leave.

---

## The value recap (say this while walking the report)

> "So here's what the flight found. [Point to the map.] We flew [the blocks
> named on the report's flown-area page — say which, never "all"],
> and the thermal picked up [N] anomalies — [X] of them critical. The top ones
> are here: [string outage / bypass-diode failures / PID / hotspots]. Each of
> these is either lost generation you're paying for right now, or a fault
> that's going to get worse. This is the whole array, in one flight, with every
> finding geolocated so your O&M crew can drive straight to it."

Keep it concrete and about **their** money, not your technology.

## The ask (say this next, then stop talking)

> "This is exactly what we'd do for you on an ongoing basis. For a site this
> size, that's **$2,520 a year** for the platform — that's your team logging in,
> tracking every defect over time, watching year-over-year so you catch
> degradation before it costs you — plus **$27,250 per inspection**. Most
> utility sites this size fly **quarterly**, so all-in you're looking at about
> **$111,500 a year**. That's a fraction of what one of these string outages
> costs you in a season. I'd love to make [Site name] our first paid site.
> Can we get that started?"

Then **stop and let them respond.** Silence after the ask is your friend.

## Pricing recap

🔴 **CORRECTED 2026-09-06. THIS PAGE WAS 12.4x UNDER THE ENGINE THAT BILLS.**
It quoted `$1,200 / insp` and `$7,320 / yr` all-in. The live engine
(`app/services/pricing.py`) returns **$27,250** and **$111,520** for the same
420 MW site. `$1,200` is `_SOLAR_MOBILIZATION` — the FIXED half of a two-part
tariff — and this page printed it as the whole per-inspection price, so the
error grew with site size and was worst on the largest prospect.

⚠️ The runbook has the founder read these numbers aloud and then generate the
real quote at `/admin/quotes/new` **in the same meeting**. A 12.4x correction
between the verbal ask and the PDF is not a pricing error, it is a credibility
event.

🔑 This is the SECOND time this exact drift has shipped. `terranova/backend/
app/api/v1/quotes.py` already records the first: *"The quote form used to
compute this in TypeScript from its own copy of [the rates] … displayed $1,200
against a backend that bills $17,050."* That copy was deleted from the app and
left standing in this human-facing document. **The numbers below are now pinned
against the engine by `terranova/backend/tests/test_pilot_script_pricing.py`** — a table here that
drifts from `pricing.py` fails CI.

| Component | Rate | 420 MW site |
|---|---|---|
| Platform | $6 / MW / yr | 420 × $6 = **$2,520 / yr** |
| Per-inspection | two-part: $1,200 mobilization + marginal $/MW (250+ held at $60 since 2026-10-19) | **$27,250 / insp** |
| Quarterly cadence | × 4 / yr | 4 × $27,250 = **$109,000 / yr** |
| **Total recurring** | | **$111,520 / yr** |

The per-inspection rate by site size, straight from the engine:

| site | per inspection | platform / yr | quarterly all-in | annual all-in |
|---|---|---|---|---|
| 5 MW | $2,800 (the floor) | $30 | $11,230 | $2,830 |
| 50 MW | $6,800 | $300 | $27,500 | $7,100 |
| 100 MW | $10,300 | $600 | $41,800 | $10,900 |
| 250 MW | $17,050 | $1,500 | $69,700 | $18,550 |
| **420 MW** | **$27,250** | **$2,520** | **$111,520** | **$29,770** |

⚠️ 2026-10-19: these are CENSUS figures and the census cannot ship until the detector earns `-prod` (`docs/scoping/platform-functionality-readiness-2026-10-19.md` §3). The product that can ship is **thermal screening at $60 / MW flown per scan, minimum $2,800, no platform fee** — quoted per block, on the MW actually flown, never on site nameplate (`docs/scoping/screening-price-2026-10-19.md`). Also note the site's capacity is stated as 420 MW here and differently in the customer's own vendor paperwork; name the source of any MW figure you say aloud.

- If they only want **annual** (1 flight/yr): $2,520 + $27,250 = **$29,770/yr**. Use quarterly as the anchor; annual is the fallback, not the opener.
- If they push on the platform fee, the per-inspection number is the floor you protect — that's the flight cost. The platform fee is where you have room.
- ⛔ **Do not quote a number that is not in the table above.** Read it, or generate the quote first and read from the PDF. Anything else is how this drifted the first two times.
- Generate the actual quote on the tablet in front of them: **`/admin/quotes/new`** → solar → their inputs → hand them the PDF. Closing with a real document beats a verbal number.

## Objection playbook

| They say | You say |
|---|---|
| "It's not in this year's budget." | "Understood — most of our conversations start there. What if we lock the rate now and schedule the first paid flight for [next quarter / start of your next budget cycle]? I'll send an MSA so it's ready when the budget opens." |
| "We can do this in-house / we already have a thermographer." | "Totally fair. What we add is the platform — every defect tracked over time, YoY degradation, geolocated so your crew isn't hunting. The flight is the easy part; the system of record is the value. Want me to show you the dashboard side?" |
| "Raptor Maps quoted us less / more." | "We're deliberately priced under the big platforms for a site this size, and you've now seen our actual work product. What did they find that we didn't — or is it the same findings for more money?" *(Only if true — don't bluff on competitors.)* |
| "Send me something and I'll review it." | "Happy to — I've got the quote on my tablet right now, let me hand you the PDF before I go. Who else needs to see it, and can I follow up with you [specific date]?" |
| "We need to see a few of these findings confirmed on the ground first." | "Smart — that's the right way to validate. Let's pick [2–3] of the critical ones, your crew confirms them this week, and we talk again [date]. If they check out, are we go?" |

## Guardrails

- **Don't discount on the spot.** If pressed, trade — longer term, multi-site,
  or faster start — for a lower number. Never just drop the price.
- **The MSA is a prerequisite to paid work**, not this conversation. Have the
  interim engagement letter's successor (the real MSA) in motion; don't let
  "we need contracts sorted" become the stall. See
  `docs/pilot-420mw/interim-engagement-letter-DRAFT.md` and the MSA arc.
- **Leave with a date.** The single most important output of this meeting is a
  named next step with a calendar date on it.

## After the meeting (same day)

- [ ] Log the outcome + next step + date somewhere you'll see it.
- [ ] If they said yes: kick off MSA signature; create the paid quote in
      `/admin/quotes` and mark it sent.
- [ ] If soft-no: note the specific objection; schedule the follow-up you agreed.
- [ ] Either way: send a thank-you + the report recap within 24h while it's warm.
