# 420MW Pilot → Paid Conversion: Report-Delivery-Day Script

Pre-scripted talking points for the conversation that happens **when you hand
over the pilot report**. The goal of the pilot was never the free flight — it
was to earn the right to this conversation. Don't wing it; the ask lands
better when the number is on the table clearly and calmly.

**Target ask: $7,320/yr recurring.** See the math in the [pricing recap](#pricing-recap) below.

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

> "So here's what the flight found. [Point to the map.] We flew all [~420 MW],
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
> degradation before it costs you — plus **$1,200 per inspection**. Most utility
> sites this size fly **quarterly**, so all-in you're looking at about
> **$7,320 a year**. That's a fraction of what one of these string outages
> costs you in a season. I'd love to make [Site name] our first paid site.
> Can we get that started?"

Then **stop and let them respond.** Silence after the ask is your friend.

## Pricing recap

Current pricing (per `docs/scoping/quote-system-arc-2026-06-30.md`, D9 revised):

| Component | Rate | 420 MW site |
|---|---|---|
| Platform | $6 / MW / yr | 420 × $6 = **$2,520 / yr** |
| Per-inspection (250+ MW tier) | $1,200 / insp | — |
| Quarterly cadence | × 4 / yr | 4 × $1,200 = **$4,800 / yr** |
| **Total recurring** | | **$7,320 / yr** |

- If they only want **annual** (1 flight/yr): $2,520 + $1,200 = **$3,720/yr**. Use quarterly as the anchor; annual is the fallback, not the opener.
- If they push on the platform fee, the per-inspection number is the floor you protect — that's the flight cost. The platform fee is where you have room.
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
