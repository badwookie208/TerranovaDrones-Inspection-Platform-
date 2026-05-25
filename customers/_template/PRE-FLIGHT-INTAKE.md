# Pre/Post-Flight Intake — {{SITE_NAME}}

Flight date: {{FLIGHT_DATE}}   Customer: {{CUSTOMER_NAME}}

> Print this page and bring it to the field. Fill in by hand on site. After
> landing, transcribe the values into `site.toml` (sections `[flight]` and
> `[acquisition]`) before running `tnv.analyze`. This page becomes part of the
> audit trail per IEC TS 62446-3.

---

## A. Pre-flight (filled before take-off)

### A.1 Pilot + crew

- Pilot in command: ______________________________
- Credential (ITC Level / Part 107 cert #): ______________________________
- Visual observer: ______________________________
- Aircraft serial: ______________________________  (M3T / M400+H30T)
- SD card formatted in-aircraft? [ ] Yes  [ ] No
- Battery count + state: ______________________________

### A.2 Mission template loaded

- DJI Pilot 2 template name: ______________________________
- Payload Settings → both **Wide AND Infrared** ticked? [ ] Yes  [ ] No  ← **STOP IF NO**
- Photo Mode → Infrared = Single, R-JPEG = ON? [ ] Yes  [ ] No  ← **STOP IF NO**
- Palette: ______________________________ (White Hot recommended)
- Isotherm = OFF? [ ] Yes  [ ] No  ← **STOP IF NO**
- Gain Mode: [ ] High  [ ] Low (use High for PV)
- Capture Mode = Timed Shot? [ ] Yes  [ ] No  ← STOP IF NO
- Photo interval: __________ s (≥ 2.0 s for M3T thermal)
- Side / front overlap: ______ / ______ %  (target 80 / 80)
- Flight altitude AGL: __________ m  (M3T: 40 m default, M400+H30T: 60 m)
- Gimbal pitch: [ ] -90° nadir  [ ] -60° for cell-level PID
- Course angle: ______________________________

### A.3 Site notifications confirmed

- Customer site contact notified ≥ 24 h before? [ ] Yes  [ ] No
- Person notified: ______________________________  Time: __________
- LAANC / airspace authorization (if applicable): ______________________________
- COI sent if required: [ ] Yes / on file  [ ] N/A

### A.4 Pre-flight thermal payload setup

- IR sensor stabilized 10 min on ground with gimbal at -90°? [ ] Yes
- Manual FFC performed (two clicks)? [ ] Yes
- Emissivity set in-camera: __________  (target 0.88 for PV glass)
- Reflected apparent temperature set: __________ °C
  (NOT the 25 °C factory default — measure sky temp with IR thermometer at zenith)
- Distance setting: __________ m

---

## B. Acquisition conditions at takeoff (per IEC TS 62446-3 §6.2)

Record measured values. **Bold thresholds must be met or defer the flight.**

| Parameter | Required | Measured | Pass? |
|---|---|---|---|
| **Irradiance** (plane of array, pyranometer) | **≥ 600 W/m²** (700+ for diode/PID) | __________ W/m² | [ ] Y [ ] N |
| **Wind average** | **≤ 4 m/s** | __________ m/s | [ ] Y [ ] N |
| **Wind gust** | **≤ 8 m/s** | __________ m/s | [ ] Y [ ] N |
| **Sun elevation** | **≥ 30°** | __________ ° | [ ] Y [ ] N |
| **Sky** | Clear or thin uniform cirrus | __________ | [ ] Y [ ] N |
| **Time vs solar noon** | within ± 3 h | __________ | [ ] Y [ ] N |
| Ambient air temperature | record | __________ °C | n/a |
| Soiling visually uniform | yes / no — note any unusual | __________ | [ ] Y [ ] N |
| Modules energized at MPP ≥ 15 min | confirmed by site contact | __________ | [ ] Y [ ] N |
| All inverters online, no curtailment | per SCADA / customer | __________ | [ ] Y [ ] N |

**If any bold row fails: do not fly. Reschedule. Notify customer.**

Time of takeoff: __________   Time of landing: __________
Total flight duration: __________ min

---

## C. Post-flight (filled after landing, before leaving site)

### C.1 Coverage check on the controller

- Mission progress shown 100 %? [ ] Yes  [ ] No
- Photos captured: _______ V + _______ T  (expect roughly equal counts)
- Any gaps or aborted segments? [ ] No  [ ] Yes — note: ______________________________

### C.2 SD card ingest

- Run `tnv-ingest.ps1 -SitePath <site> -SdPath <SD>` from the laptop now
- Ingest exit code: [ ] 0 = PROCEED  [ ] 1 = STOP, re-fly required
- Camera detected: ______________________________
- _V count / _T count: __________ / __________
- Parity OK? [ ] Yes  [ ] No
- Issues raised by audit (transcribe verbatim from console):

```


```

### C.3 Landing conditions

- Ambient temperature at landing: __________ °C
- Wind average at landing: __________ m/s
- Any conditions changed during flight (cloud cover, wind shift)? [ ] No  [ ] Yes — note:

```


```

### C.4 Free-form notes

> Anything that affects interpretation of the data downstream: birds, drones in
> vicinity, smoke, partial cloud, vehicle on array, recent rain visible, etc.

```




```

### C.5 Sign-off

- Pilot signature: ______________________________  Date: __________
- Customer site contact (if observing): ______________________________

---

## D. Office transcription (filled by inspection engineer)

After returning to office, before running `tnv.analyze`:

- [ ] Transcribed measured values into `site.toml [acquisition]`
- [ ] Transcribed flight parameters into `site.toml [flight]`
- [ ] Filed scanned/photographed copy of this completed form in `sites/<id>/logs/preflight-intake.pdf`
- [ ] Ran `tnv.validate` against the Terra ortho — passed
- [ ] Ready to run `tnv.analyze`

Engineer initial: __________   Date: __________
