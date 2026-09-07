# Glossary

Plain-English meanings for the words you will meet. Written for someone with
no solar, electrical, drone or software background.

A cold read-through of this platform in September 2026 hit **40+ undefined
terms** with nowhere to look them up. This is that missing page.

---

## The photos

**Thermal photo / thermal frame**
A picture of *heat*, not light. Hot things appear bright. Filenames end
`_T.JPG`.

**Visible photo / visible frame**
An ordinary colour photograph of the same scene, taken at the same moment by a
second lens. Filenames end `_V.JPG`. Used to check whether a hot spot is a real
part or just hot ground.

**Radiometric**
A thermal photo where every pixel carries an actual temperature, not just a
brightness. It is what lets us say "that part is 18 °C hotter", rather than
"that part looks bright".

**R-JPEG**
The file format DJI uses for a radiometric thermal photo. Looks like an
ordinary `.JPG` but carries temperature data inside.

**Orthomosaic (or "ortho")**
Hundreds of overlapping photos stitched into one flat map of the whole site,
correctly positioned so you can measure distances on it. Produced by separate
software (DJI Terra) and takes hours.

**GSD — ground sample distance**
How much real ground one pixel covers. "3 cm/px" means each pixel is a 3 cm
square of the world. Smaller is more detail. Fly higher and it gets worse.

---

## Measuring temperature

**ΔT ("delta T")**
The difference in temperature between one thing and its neighbours. This is
what actually matters — a panel at 60 °C is normal on a hot day, but a panel
20 °C hotter than the ones beside it is broken.

**Emissivity**
How readily a surface gives off heat as infrared. Different materials differ,
and the camera needs the right value or its temperatures are wrong. Solar
panel glass is about 0.85–0.90. Shiny metal is much lower and much harder to
measure — which is why bare metal readings are treated with suspicion.

**Reflected temperature**
The sky's heat bouncing off the panel glass into the camera, which the camera
would otherwise mistake for the panel's own heat. We normally assume it equals
the air temperature — an accepted approximation, and the report says when it
was assumed rather than measured.

**NUC — non-uniformity correction**
A thermal camera periodically re-zeroes itself; you may hear a click. Without
it, readings drift. DJI cameras do this automatically.

**Irradiance**
How strong the sunlight is, in watts per square metre. Measured on site with an
instrument called a **pyranometer**. Panels must be working reasonably hard for
faults to show up, so the standard requires at least 600 W/m². **This one
cannot be looked up or estimated afterwards** — if it was not measured, it was
not measured.

**Sun elevation**
How high the sun is above the horizon, in degrees. Too low and the panels are
not producing enough for faults to appear. The app works this out from the
photos.

---

## Faults we look for

**Hotspot**
A small area of a panel running hot — often a single cell. Usually damage or a
manufacturing flaw.

**Bypass diode failure**
A solar panel has around three built-in bypass diodes that route power around
a shaded or damaged section. When one fails, roughly a third of the panel goes
dark and warm. A distinctive stripe in thermal.

**PID — potential induced degradation**
A slow electrical breakdown that makes a panel gradually lose output. Shows as
a broad warm area rather than a sharp spot.

**Soiling**
Dirt, dust or bird droppings. Not a fault in the panel — it just needs
cleaning — but it looks warm.

**String outage / module outage**
A whole line of panels, or a whole panel, producing nothing. Usually a
disconnected or failed connection upstream.

---

## How a solar farm is arranged

**Module**
One solar panel. The individual rectangle.

**String**
A row of modules wired in series. If one fails badly, the whole string suffers.

**Inverter block**
A large section of the farm feeding one inverter — the device converting the
panels' DC power to AC for the grid. A convenient unit to inspect at once.

---

## Substations

**Substation**
The electrical yard where voltage is stepped up or down. Full of connections
that heat up when they start to fail — which is what we look for.

**Bay**
One functional section of a substation, typically one circuit with its
switchgear. Findings are reported against a named bay so a crew can find them.

**NETA**
The industry body whose severity table we use for electrical thermography. It
grades a fault by how much hotter it is *than the equivalent part on another
phase*, and only when the equipment is carrying at least 30% of its rated load
— an idle circuit does not heat up, so a cold reading proves nothing.

**BCSI / CEII**
Two categories of restricted information about the power grid. Photographs and
layouts of a substation can fall under them. Material in these categories must
not be sent to anyone not cleared for it — which is why substation deliverables
have extra gates that solar ones do not.

**NERC CIP**
The regulatory framework covering critical infrastructure protection for the
power grid. Where BCSI and CEII come from.

---

## Positioning

**RTK**
A satellite-positioning technique giving centimetre accuracy instead of the
usual few metres. It needs a base station or a subscription. For substations it
is required — at metre accuracy you cannot tell which breaker a fault is on.

---

## Working with findings

**Detection / finding**
Something the computer thinks might be a fault. **Not** yet a real fault —
that is what review is for. "Finding" is the word to prefer.

**Adjudication / review**
A person looking at each candidate and deciding: real, not real, or unsure.

**Punchlist**
The list of faults from an inspection, in priority order — the thing a repair
crew works from.

**Publishable / unpublishable**
Whether a run is cleared to go to a customer. "Unpublishable" does not mean
broken; it usually means the detector version is not yet approved for customer
work, or a required measurement is missing. The run lands in a folder named
accordingly.

**Screening deliverable**
A narrower kind of report: a ranked list of findings a person confirmed, with
**no total count and no dollar figure**. It exists so we can deliver something
honest before the detector is approved for full census work. Its whole claim
is that a human stood behind every line.

**Holdout**
A set of findings deliberately kept aside and reviewed *without* the reviewer
seeing the computer's score, used to measure honestly how good the computer
is. If the computer's opinion were visible, the reviewer would be influenced
and the measurement would be worthless.

**False alarm rate**
Of the things the computer flags, the share that are not real faults. On one
random sample it was about 70%, and roughly 96% of those were hot ground or
sun glint.

---

## Standards

**IEC TS 62446-3**
The international standard for thermographic inspection of solar farms. It
sets the conditions a flight must meet — enough sunlight, not too much wind,
measured air temperature — and requires those to be **measured and recorded**,
not estimated. Most refusals you meet trace back to it.

**ISO 18434-1**
The general standard for thermal inspection of machinery. Source of the wind
limit used on substations.

---

## Software words

**CLI / terminal / command line**
The black window where you type commands. On Windows, PowerShell. `tnv` is our
command.

**`site_dir`**
The folder holding one inspection — its settings, photos and results. In
instructions it appears as `sites\<name>`, and you replace `<name>` with the
actual site name, without the angle brackets.

**`site.toml`**
The settings file inside a site folder. Plain text. Holds who the customer is,
when the flight happened, and the conditions measured on the day.

**Gate**
A check that stops the work when a required condition is not met. Gates are
deliberate. When one stops you, it is telling you the result would not be
trustworthy — read the message rather than looking for a way around it.

---

If you meet a word that is not here, that is a gap in this page. Say so.
