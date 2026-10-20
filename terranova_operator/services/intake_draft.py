from __future__ import annotations

import re

"""Persistent draft for the inspection-intake form.

When the operator enters intake data, the screen auto-saves a draft
TOML at ``<repo_root>/sites/<short_id>/.intake-draft.toml``. The
hidden-prefix keeps it off the active surface
(:func:`terranova_operator.services.customers.load_sites` will skip
it since it lives under an existing site dir, not as a sibling).

Schema mirrors the operator-supplied subset of ``site.toml``:

  [identity]                  -- short_id, vertical
  [customer]                  -- slug, name (snapshot, for display)
  [site]                      -- name, capacity_mw, location
  [operator]                  -- pilot, pilot_credential, aircraft
  [terra_exports]             -- radiometric_tif, rgb_tif, at_report_pdf
                                 On promote, radiometric_tif is ALSO mirrored to
                                 ``[detect.validated_ortho].ortho_path`` — the key
                                 detect actually reads. Writing only
                                 ``[terra_exports]`` left the panel's output
                                 invisible to the pipeline until 2026-08-03.
  [acquisition]               -- ambient C, wind, reflected, plus
                                 irradiance_readings table (list of
                                 ``{time: "HH:MM", w_per_m2: int}``)

On submit the draft is merged into ``<site>/site.toml`` and then the
draft file is removed. Unknown top-level TOML keys in the existing
``site.toml`` (e.g. operator-managed ``[notes]`` or ``[branding]``)
are preserved verbatim — same pattern customer_write.py uses.
"""

import logging
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import tomli_w

logger = logging.getLogger(__name__)

DRAFT_FILENAME = ".intake-draft.toml"

# Aligned with config/iec_thresholds.toml: emissivity_pv_glass = 0.88
# (AR-coated soda-lime glass; IEC TS 62446-3 gives 0.85-0.90 perpendicular).
# detect.py's 0.85 fallback
# is intentionally not aligned in this PR; PR β reconciles by reading the
# IEC threshold directly.
DEFAULT_EMISSIVITY_PV_GLASS = 0.88
EMISSIVITY_VALID_MIN = 0.80
EMISSIVITY_VALID_MAX = 0.95


@dataclass
class IrradianceReading:
    time: str  # "HH:MM"
    w_per_m2: int


@dataclass
class IntakeDraft:
    # identity + selection
    short_id: str = ""
    vertical: str = "solar"

    # customer (snapshot of picked slug + display name)
    customer_slug: str = ""
    customer_name: str = ""

    # site
    site_name: str = ""
    capacity_mw: float = 0.0
    location: str = ""

    # operator (maps to site.toml [flight] block on promote)
    pilot: str = ""
    pilot_credential: str = ""
    aircraft: str = ""
    flight_date: str = ""

    # Flight data — where this flight's photos came from.
    #
    # ⛔ THIS DID NOT EXIST. The draft carried three Terra export paths and
    # NOTHING for an SD card, so `[detect.rjpeg_frame].frames_dir` could only
    # ever be hand-written into site.toml — an SD-card inspection could not be
    # created through the app at all, while `tnv/detect.py` told the operator
    # to "go to Flight data", a panel that did not exist.
    frames_dir: str = ""

    # DJI Terra exports
    radiometric_tif_path: str = ""
    rgb_tif_path: str = ""
    at_report_pdf_path: str = ""

    # Acquisition conditions
    irradiance_readings: list[IrradianceReading] = field(default_factory=list)
    # 🔴 THE PYRANOMETER'S IDENTITY. The camera has carried a
    # `sensor_calibration_id` + `calibration_date_utc` pair since the beginning;
    # the instrument that measures irradiance had NONE, anywhere, and a number
    # without an instrument is not a measurement. #791 added the three fields to
    # `site.toml` and taught `check_acquisition` to report their absence -- but
    # only the CLI wizard could write them, so every GUI intake produced a
    # warning the operator had no field to answer. A check nobody can satisfy is
    # a check that gets clicked through, which is worse than no check.
    #
    # Strings, not floats: there is no sentinel problem here, "" IS "not
    # recorded", and `irradiance_traceability` refuses on any blank.
    irradiance_instrument: str = ""
    irradiance_cal_cert_id: str = ""
    irradiance_cal_date: str = ""
    ambient_c_takeoff: float = 0.0
    ambient_c_landing: float = 0.0
    wind_avg_m_per_s: float = 0.0
    wind_gust_m_per_s: float = 0.0
    reflected_temp_c: float = 0.0
    # ⚠️ OPTIONAL, unlike its neighbours: `None` means "not captured", and it is
    # written to site.toml only when set. The 0.0 sentinel the other acquisition
    # fields use would be WRONG here — 0° is a real sun elevation (horizon), and the
    # IEC gate floors at 30°, so a 0.0 default would fail every GUI-created site for
    # a reason that has nothing to do with the flight.
    sun_elevation_deg: float | None = None
    # True when the value was DERIVED from the frames' GPS + UTCAtExposure rather
    # than typed. Mirrors the CLI wizard's flag of the same name (#514): compliance
    # needs to tell a computed IEC gate value from an estimated one.
    sun_elevation_from_frames: bool = False
    #: 🔴 THE OPERATOR ACCEPTED AMBIENT AS THE REFLECTED TEMPERATURE.
    #:
    #: `tnv/report.py` prints "(assumed = ambient; sky not measured)" beside
    #: the value ONLY when this reaches `[acquisition]`, and until 2026-09-06
    #: it was set exclusively by the CLI wizard -- 0 occurrences anywhere in
    #: `terranova_operator/`. So a GUI-created site that used ambient printed a
    #: bare "33.9 C", which reads as a MEASUREMENT of the sky.
    #:
    #: ⛔ That is the fabrication pattern this repo has already fixed four
    #: times (#590/#591 emissivity, #608 a stabilization row asserting PASS on
    #: a BYPASSED record, #612 "0 m/s - PASS" for a wind reading IEC requires).
    #: Fifth instance of the named GUI/CLI parity gap.
    #:
    #: ⚠️ Set only by the explicit "Same as ambient" action, never inferred
    #: from `reflected_temp_c == ambient_c_takeoff`. The sky genuinely can read
    #: at ambient under overcast, and a provenance claim derived from a
    #: coincidence is a wrong claim about where a number came from.
    reflected_temp_from_ambient: bool = False

    # ------------------------------------------------------------------
    # Ground-truth reference reading
    # ------------------------------------------------------------------
    # An INDEPENDENT temperature measurement taken on a named module during the
    # flight. There is no independent absolute-temperature reference anywhere in
    # this repo today, and that is precisely why the rjpeg extractor is pinned at
    # `-candidate`: the reflected-apparent-temperature input shifts every
    # absolute °C, so absolute temperatures are not something to stand behind
    # (thermography/extract/solar/rjpeg.py:87-90). ΔT — and therefore every
    # severity call — is near-independent of it, which is why the platform can
    # ship at all while this stays open.
    #
    # ⚠️ `ground_truth_method` is the load-bearing field, NOT the temperature.
    # An IR spot thermometer applies the SAME emissivity and reflected-temperature
    # assumptions the extractor does, so agreeing with it proves nothing — it is
    # the same measurement taken twice, and would manufacture false confidence in
    # exactly the number under suspicion. A contact probe reads the module itself
    # and is the only genuinely independent reference of the two.
    ground_truth_temp_c: float | None = None   # None = not captured; 0 °C is real
    ground_truth_target: str = ""              # which module — "row 12, module 8"
    ground_truth_time_local: str = ""          # "HH:MM", as the irradiance log
    ground_truth_instrument: str = ""          # make/model, for traceability
    ground_truth_method: str = ""              # see tnv.ground_truth.METHODS
    # ...and equally load-bearing: WHICH SURFACE. A backsheet reading is the
    # standard T_mod and reads ~13 K cooler than the front glass this camera
    # images (measured 2026-08-12 — 49.44 vs 62.76 °C, one probe, one module).
    # Without it the record cannot distinguish a camera-checkable reading from
    # one that merely looks like it.
    ground_truth_surface: str = ""             # see tnv.ground_truth.SURFACES

    # --- RTK setup (G8 β3b) — how this flight was POSITIONED ------------------
    # ⚠️ Distinct from [rtk_gate], which records the ABSENCE of RTK. These record
    # its presence and provenance, and land in [rtk_setup]; see tnv.rtk_setup.
    #
    # 🔑 `rtk_antenna_height_confirmed` is the load-bearing field, NOT the height.
    # The base-station catalog offers a `typical_antenna_height_m` PREFILL; this
    # flag is what separates a number the operator affirmed for THIS setup from
    # one that was merely displayed to them. Without it the prefill would become
    # a measurement by default — #571's exact shape.
    rtk_basestation_serial: str = ""
    rtk_antenna_height_m: float | None = None   # None = not captured; 0 m is not a height
    rtk_antenna_height_confirmed: bool = False
    rtk_correction_source: str = ""             # see tnv.rtk_setup.CORRECTION_SOURCES
    rtk_survey_method: str = ""

    acquisition_notes: str = ""

    # Camera calibration (PR α of the camera-calibration arc).
    # rh_percent / pressure_hpa / distance_to_target_m use 0.0 as the
    # "not entered" sentinel — matches the existing acquisition-field
    # convention. emissivity defaults to the IEC PV-glass value.
    emissivity: float = DEFAULT_EMISSIVITY_PV_GLASS
    rh_percent: float = 0.0
    pressure_hpa: float = 0.0
    sensor_calibration_id: str = ""
    calibration_date_utc: str = ""
    nuc_last_done_utc: str = ""
    distance_to_target_m: float = 0.0

    # Bookkeeping
    last_saved_utc: str = ""


@dataclass
class DraftSummary:
    """Lightweight identity of a saved-but-unsubmitted intake draft, for the
    "Continue a draft" list on the Sites screen. A draft file exists only while an
    inspection is unfinished — ``promote_to_site_toml`` deletes it on Submit."""

    short_id: str
    customer_name: str
    customer_slug: str
    site_name: str
    last_saved_utc: str
    #: True when a ``site.toml`` sits beside the draft, i.e. this inspection was
    #: already SUBMITTED and the draft holds edits made afterwards that have not
    #: been applied. Those two states look identical on disk (a draft file is a
    #: draft file) but mean opposite things to an operator: "unfinished work" vs
    #: "finished work with a correction the pipeline cannot see yet".
    has_site_toml: bool = False


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------


#: A site short id is a DIRECTORY NAME. Anything else is a path — and this value
#: arrives over HTTP from the field tablet.
SHORT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class UnsafeShortId(ValueError):
    """Raised when a short id could escape the sites/ directory."""


def validate_short_id(short_id: str) -> str:
    """Return *short_id* if it is a safe single directory name, else raise.

    THIS IS A SECURITY BOUNDARY. `short_id` is joined straight into
    ``repo_root / "sites" / short_id`` and reaches that join from an HTTP POST on
    the office LAN (the field-tablet server, guarded only by a 6-digit code).

    On Windows the join does not merely traverse UPWARD — it can be REPLACED
    outright, because an absolute or UNC component discards everything before it:

        "../../../../Users/x"   ->  climbs out of the repo
        "C:/Windows/Temp/x"     ->  drive-absolute wins, lands anywhere
        "//attacker/share/x"    ->  UNC wins, lands on a REMOTE host

    `save_draft` then calls `mkdir(parents=True)`. The UNC case therefore makes
    the operator workstation authenticate outbound to an attacker-controlled SMB
    server, leaking a NetNTLMv2 hash — credential theft from one POST.

    Belt AND braces: the pattern rejects the obvious shapes, and the resolved-
    prefix check in `draft_path` catches anything the pattern missed on a
    platform-specific quirk. Neither alone is worth trusting here.
    """
    if not isinstance(short_id, str) or not SHORT_ID_RE.match(short_id):
        raise UnsafeShortId(
            f"short_id {short_id!r} is not a plain site directory name")
    return short_id


def draft_path(repo_root: Path, short_id: str) -> Path:
    """Path to a site draft. Validates, so every caller inherits the check."""
    validate_short_id(short_id)
    sites = (Path(repo_root) / "sites").resolve()
    candidate = (sites / short_id / DRAFT_FILENAME).resolve()
    if not candidate.is_relative_to(sites):
        raise UnsafeShortId(f"short_id {short_id!r} escapes the sites directory")
    return Path(repo_root) / "sites" / short_id / DRAFT_FILENAME


def has_draft(repo_root: Path, short_id: str) -> bool:
    return draft_path(repo_root, short_id).is_file()


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------


def _draft_to_toml_dict(draft: IntakeDraft) -> dict:
    """Project the dataclass into a TOML-friendly dict."""
    return {
        "identity": {
            "short_id": draft.short_id,
            "vertical": draft.vertical,
        },
        "customer": {
            "slug": draft.customer_slug,
            "name": draft.customer_name,
        },
        "site": {
            "name": draft.site_name,
            "capacity_mw": float(draft.capacity_mw),
            "location": draft.location,
        },
        "operator": {
            "pilot": draft.pilot,
            "pilot_credential": draft.pilot_credential,
            "aircraft": draft.aircraft,
            "flight_date": draft.flight_date,
        },
        "flight_data": {
            "frames_dir": draft.frames_dir,
        },
        "terra_exports": {
            "radiometric_tif": draft.radiometric_tif_path,
            "rgb_tif": draft.rgb_tif_path,
            "at_report_pdf": draft.at_report_pdf_path,
        },
        "acquisition": {
            "ambient_c_takeoff": float(draft.ambient_c_takeoff),
            "ambient_c_landing": float(draft.ambient_c_landing),
            "wind_avg_m_per_s": float(draft.wind_avg_m_per_s),
            "wind_gust_m_per_s": float(draft.wind_gust_m_per_s),
            "reflected_temp_c": float(draft.reflected_temp_c),
            "notes": draft.acquisition_notes,
            "irradiance_readings": [
                {"time": r.time, "w_per_m2": int(r.w_per_m2)}
                for r in draft.irradiance_readings
            ],
            "emissivity": float(draft.emissivity),
            "rh_percent": float(draft.rh_percent),
            "pressure_hpa": float(draft.pressure_hpa),
            "sensor_calibration_id": draft.sensor_calibration_id,
            "calibration_date_utc": draft.calibration_date_utc,
            "irradiance_instrument": draft.irradiance_instrument,
            "irradiance_cal_cert_id": draft.irradiance_cal_cert_id,
            "irradiance_cal_date": draft.irradiance_cal_date,
            "nuc_last_done_utc": draft.nuc_last_done_utc,
            "distance_to_target_m": float(draft.distance_to_target_m),
            # Optional: omitted when not captured, so a saved-and-reloaded draft
            # does not gain a 0.0 that claims the sun was on the horizon. tomli_w
            # cannot serialise None, so the key is simply absent.
            **({"sun_elevation_deg": float(draft.sun_elevation_deg)}
               if draft.sun_elevation_deg is not None else {}),
            **({"sun_elevation_from_frames": True}
               if draft.sun_elevation_deg is not None
               and draft.sun_elevation_from_frames else {}),
            # Only when a value actually exists -- a provenance flag with no
            # number to describe would outlive its subject.
            **({"reflected_temp_from_ambient": True}
               if draft.reflected_temp_c != 0.0
               and draft.reflected_temp_from_ambient else {}),
        },
        # Omitted ENTIRELY when nothing was captured: an empty [rtk_setup]
        # would assert "RTK was used, everything unrecorded", and
        # tnv.rtk_setup.load_rtk_setup treats an empty block as absent for
        # exactly that reason. A non-RTK flight declares itself via [rtk_gate].
        **({"rtk_setup": {
            **({"basestation_serial": draft.rtk_basestation_serial}
               if draft.rtk_basestation_serial else {}),
            # tomli_w cannot serialise None, and a 0.0 here would claim the
            # antenna sat at its own ground point.
            **({"antenna_height_m": float(draft.rtk_antenna_height_m)}
               if draft.rtk_antenna_height_m is not None else {}),
            # Written only when TRUE, and only when there is a height for it to
            # qualify — a confirmation of nothing is noise in the record.
            **({"antenna_height_confirmed": True}
               if draft.rtk_antenna_height_m is not None
               and draft.rtk_antenna_height_confirmed else {}),
            **({"correction_source": draft.rtk_correction_source}
               if draft.rtk_correction_source else {}),
            **({"survey_method": draft.rtk_survey_method}
               if draft.rtk_survey_method else {}),
        }} if _has_rtk_setup(draft) else {}),
        "_meta": {
            "last_saved_utc": draft.last_saved_utc,
        },
    }


def _has_rtk_setup(draft: "IntakeDraft") -> bool:
    """True when the operator recorded anything about the RTK setup.

    The confirmation flag alone does NOT count: a tick with no height behind it
    describes nothing, and writing the table for it would turn an empty record
    into an apparent RTK claim.
    """
    return bool(
        draft.rtk_basestation_serial
        or draft.rtk_antenna_height_m is not None
        or draft.rtk_correction_source
        or draft.rtk_survey_method
    )


def _str(d: dict, key: str, default: str = "") -> str:
    v = d.get(key, default)
    return v if isinstance(v, str) else default


def _rtk(data: dict) -> dict:
    """The ``[rtk_setup]`` table, or an empty dict.

    Its own table rather than a prefix inside ``[acquisition]``: the block
    describes POSITIONING provenance, and tnv.rtk_setup reads it from there.
    Two surfaces each doing their own ``.get()`` under different keys is how the
    pyranometer reading got stranded (#555).
    """
    block = data.get("rtk_setup")
    return block if isinstance(block, dict) else {}


def _float(d: dict, key: str, default: float = 0.0) -> float:
    v = d.get(key, default)
    return float(v) if isinstance(v, (int, float)) else default


def _toml_dict_to_draft(data: dict, short_id: str) -> IntakeDraft:
    identity = data.get("identity", {}) if isinstance(data.get("identity"), dict) else {}
    customer = data.get("customer", {}) if isinstance(data.get("customer"), dict) else {}
    site = data.get("site", {}) if isinstance(data.get("site"), dict) else {}
    operator = data.get("operator", {}) if isinstance(data.get("operator"), dict) else {}
    terra = data.get("terra_exports", {}) if isinstance(data.get("terra_exports"), dict) else {}
    flight_data = (
        data.get("flight_data", {}) if isinstance(data.get("flight_data"), dict) else {}
    )
    acq = data.get("acquisition", {}) if isinstance(data.get("acquisition"), dict) else {}
    meta = data.get("_meta", {}) if isinstance(data.get("_meta"), dict) else {}

    raw_readings = acq.get("irradiance_readings") or []
    readings: list[IrradianceReading] = []
    if isinstance(raw_readings, list):
        for entry in raw_readings:
            if not isinstance(entry, dict):
                continue
            time = _str(entry, "time")
            value = entry.get("w_per_m2", 0)
            if not time:
                continue
            try:
                value_int = int(value)
            except (TypeError, ValueError):
                continue
            readings.append(IrradianceReading(time=time, w_per_m2=value_int))

    return IntakeDraft(
        short_id=_str(identity, "short_id", short_id),
        vertical=_str(identity, "vertical", "solar"),
        customer_slug=_str(customer, "slug"),
        customer_name=_str(customer, "name"),
        site_name=_str(site, "name"),
        capacity_mw=_float(site, "capacity_mw"),
        location=_str(site, "location"),
        pilot=_str(operator, "pilot"),
        pilot_credential=_str(operator, "pilot_credential"),
        aircraft=_str(operator, "aircraft"),
        flight_date=_str(operator, "flight_date"),
        frames_dir=_str(flight_data, "frames_dir"),
        radiometric_tif_path=_str(terra, "radiometric_tif"),
        rgb_tif_path=_str(terra, "rgb_tif"),
        at_report_pdf_path=_str(terra, "at_report_pdf"),
        irradiance_readings=readings,
        ambient_c_takeoff=_float(acq, "ambient_c_takeoff"),
        ambient_c_landing=_float(acq, "ambient_c_landing"),
        wind_avg_m_per_s=_float(acq, "wind_avg_m_per_s"),
        wind_gust_m_per_s=_float(acq, "wind_gust_m_per_s"),
        reflected_temp_c=_float(acq, "reflected_temp_c"),
        # Round-tripped as OPTIONAL: `_float` would coerce a missing key to 0.0 and
        # silently claim the sun was on the horizon. A reload must preserve "not
        # captured" as absent, or every load-edit-save cycle would invent a value.
        sun_elevation_deg=(
            float(acq["sun_elevation_deg"])
            if isinstance(acq.get("sun_elevation_deg"), (int, float))
            else None
        ),
        sun_elevation_from_frames=bool(acq.get("sun_elevation_from_frames", False)),
        reflected_temp_from_ambient=bool(
            acq.get("reflected_temp_from_ambient", False)),
        # Optional for the same reason as sun_elevation_deg: a missing reading
        # must survive a load-edit-save cycle as missing, not become 0 °C.
        ground_truth_temp_c=(
            float(acq["ground_truth_temp_c"])
            if isinstance(acq.get("ground_truth_temp_c"), (int, float))
            and not isinstance(acq.get("ground_truth_temp_c"), bool)
            else None
        ),
        ground_truth_target=_str(acq, "ground_truth_target"),
        ground_truth_time_local=_str(acq, "ground_truth_time_local"),
        ground_truth_instrument=_str(acq, "ground_truth_instrument"),
        ground_truth_method=_str(acq, "ground_truth_method"),
        ground_truth_surface=_str(acq, "ground_truth_surface"),
        # --- RTK setup: read back from its own table, not from [acquisition] ---
        # Mirrors the ground-truth optionality above: a missing height must
        # survive load-edit-save as MISSING, not become 0 m. And the
        # confirmation only survives if it was a real boolean True — a truthy
        # string must not re-enter the draft as an affirmation nobody made.
        rtk_basestation_serial=_str(_rtk(data), "basestation_serial"),
        rtk_antenna_height_m=(
            float(_rtk(data)["antenna_height_m"])
            if isinstance(_rtk(data).get("antenna_height_m"), (int, float))
            and not isinstance(_rtk(data).get("antenna_height_m"), bool)
            else None
        ),
        rtk_antenna_height_confirmed=(
            _rtk(data).get("antenna_height_confirmed") is True
        ),
        rtk_correction_source=_str(_rtk(data), "correction_source"),
        rtk_survey_method=_str(_rtk(data), "survey_method"),
        acquisition_notes=_str(acq, "notes"),
        emissivity=_float(acq, "emissivity", DEFAULT_EMISSIVITY_PV_GLASS),
        rh_percent=_float(acq, "rh_percent"),
        pressure_hpa=_float(acq, "pressure_hpa"),
        sensor_calibration_id=_str(acq, "sensor_calibration_id"),
        calibration_date_utc=_str(acq, "calibration_date_utc"),
        irradiance_instrument=_str(acq, "irradiance_instrument"),
        irradiance_cal_cert_id=_str(acq, "irradiance_cal_cert_id"),
        irradiance_cal_date=_str(acq, "irradiance_cal_date"),
        nuc_last_done_utc=_str(acq, "nuc_last_done_utc"),
        distance_to_target_m=_float(acq, "distance_to_target_m"),
        last_saved_utc=_str(meta, "last_saved_utc"),
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def load_draft(repo_root: Path, short_id: str) -> IntakeDraft | None:
    """Return the persisted draft or ``None`` if no draft exists."""
    path = draft_path(repo_root, short_id)
    if not path.is_file():
        return None
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.warning("intake_draft: could not read %s: %s", path, exc)
        return None
    return _toml_dict_to_draft(data, short_id)


class UnreadableSiteToml(Exception):
    """``site.toml`` exists but could not be parsed.

    Distinct from "no such site" ON PURPOSE. Treating the two the same is what
    lets a corrupt file be silently replaced by defaults — see
    ``_read_site_toml``, which returns ``{}`` on a decode error, and the
    PowerShell-BOM class of breakage that produces exactly that error.
    """


#: The four values `tnv.analyze` needs, and where each lives in customer.toml.
#: Mirrors the CLI cascade in `tnv/wizard/site.py` rather than inventing a
#: second mapping — two readers of the same file that disagree about what it
#: means is how one of them ends up wrong.
_LOSS_MODEL_SOURCES = (
    ("module_w_dc", "technical_defaults", None),      # REQUIRED: no fallback
    ("specific_yield_kwh_per_kw", "economics_defaults", 1800.0),
    ("tariff_usd_per_kwh", "economics_defaults", 0.05),
    ("performance_ratio", "economics_defaults", 0.83),
)


def _customer_loss_model(repo_root: "Path | None", slug: str) -> dict:
    """Build a `[loss_model]` block from `customers/<slug>/customer.toml`.

    🔴 WHY THIS EXISTS. `tnv.analyze` reads `cfg["loss_model"]["module_w_dc"]`
    by DIRECT SUBSCRIPT — no `.get`, no default. The GUI intake never wrote a
    `[loss_model]` block at all (0 occurrences of `loss_model`, `tariff` or
    `performance_ratio` in this file before 2026-09-06), so a site created
    entirely in the app ran Detect for ~an hour on ~1,455 frames and then died
    at Analyze with `KeyError: 'loss_model'`.

    ⛔ And the operator could not tell why: the worker discarded `str(exc)`, so
    it surfaced as "This step didn't finish. Try again." They retry. It dies
    again, an hour later.

    The CLI wizard has always cascaded these (`tnv/wizard/site.py`), and
    `docs/operator/daily-workflow.md` Phase 2 asserts the form "cascades
    [technical_defaults] and [economics_defaults] out of customer.toml
    automatically" — TRUE of the CLI, FALSE of the GUI, which is the surface
    the sentence describes. Fourth instance of the named GUI/CLI parity gap.

    ⚠️ Returns ``{}`` when the customer file is missing or unreadable, so the
    caller can tell "no customer defaults" from "defaults that happen to equal
    the fallbacks". The values are only defaulted when the file EXISTS and
    omits a key -- an absent file is not a set of zeros. The module
    nameplate has NO fallback (2026-10-20): a customer without one yields a
    block without the key, and `tnv analyze` then refuses to run the loss
    model and names the field — never 550 W behind the customer's back.
    """
    import tomllib

    if repo_root is None or not slug:
        return {}
    path = Path(repo_root) / "customers" / str(slug).strip() / "customer.toml"
    try:
        with open(path, "rb") as fh:
            cfg = tomllib.load(fh)
    except (OSError, ValueError):
        # A missing or unparseable customer file is not an error here -- the
        # operator may not have onboarded them yet. Returning {} lets Submit
        # proceed and leaves the gap visible rather than inventing economics.
        return {}

    out: dict = {}
    for key, block, fallback in _LOSS_MODEL_SOURCES:
        raw = (cfg.get(block) or {}).get(key)
        try:
            value = float(raw) if raw is not None and not isinstance(raw, bool) else None
        except (TypeError, ValueError):
            value = None
        if value is not None and (fallback is not None or value > 0):
            out[key] = value
        elif fallback is not None:
            out[key] = float(fallback)
        # else: required and absent — leave the key out, visibly
    # ⚠️ Provenance, because #601 was a pricing error nobody could trace: every
    # dollar figure in every delivered report was ~17% low from a
    # double-applied performance ratio. A later dispute has to be able to tell
    # an inherited portfolio tariff from a site-negotiated one.
    out["source"] = "customer_defaults"
    out["source_customer_slug"] = str(slug).strip()
    return out


#: Set by :func:`load_submitted_site` so the cascade can find
#: `customers/` without threading a root through every caller.
_REPO_ROOT_FOR_DRAFT: "Path | None" = None


def _resolved_vertical(site_cfg: dict) -> "str | None":
    """The vertical a site.toml declares, or the one its STRUCTURE implies.

    Explicit `[identity].vertical` wins; otherwise the presence of a
    vertical-specific block decides. Returns None when neither is available, so
    the caller can tell "unknown" from "solar" — they are not the same, and
    conflating them is what made a substation site cloud-eligible.
    """
    identity = site_cfg.get("identity")
    if isinstance(identity, dict):
        v = identity.get("vertical")
        if isinstance(v, str) and v.strip():
            return v.strip().lower()
    try:
        from tnv.delivery.sensitivity import infer_vertical_from_structure
    except Exception:
        # The GUI must still open a site if the tnv import fails; returning
        # None keeps the caller's existing default rather than guessing.
        return None
    inferred = infer_vertical_from_structure(site_cfg)
    return inferred.strip().lower() if isinstance(inferred, str) else None


def load_submitted_site(repo_root: Path, short_id: str) -> IntakeDraft | None:
    """Rehydrate a SUBMITTED inspection from ``sites/<short_id>/site.toml``.

    Submit promotes the draft to ``site.toml`` and deletes the draft, so from
    the next launch onward this file is the only record of the inspection. This
    is the read side of that promotion: it lets the shell reopen a site — and
    the pipeline panels bound to it — without asking the operator to retype an
    intake they already completed.

    Returns ``None`` when the site has no ``site.toml`` (never submitted).
    Raises :class:`UnreadableSiteToml` when the file is there but unparseable,
    so the caller can say which of the two happened.
    """
    global _REPO_ROOT_FOR_DRAFT
    _REPO_ROOT_FOR_DRAFT = Path(repo_root)

    site_toml = draft_path(repo_root, short_id).parent / "site.toml"
    if not site_toml.is_file():
        return None
    # Shares `_read_site_toml` with the merge path rather than keeping its own
    # copy of the try/except: two readers of the same file that disagree about
    # what "unreadable" means is how one of them ends up overwriting it.
    data = _read_site_toml(site_toml.parent)
    return _toml_dict_to_draft(_site_shape_to_draft_shape(data, short_id), short_id)


def _site_shape_to_draft_shape(data: dict, short_id: str) -> dict:
    """Re-key a ``site.toml`` dict into the ``.intake-draft.toml`` shape.

    ⚠️ THE TWO FILES ARE NOT THE SAME SHAPE, and reading one with the other's
    parser loses fields silently. ``_apply_draft_to_site_dict`` writes the
    identifier under ``[site].short_id`` and the crew under ``[flight]``
    (``pilot`` / ``pilot_credential`` / ``aircraft`` / ``date``); the draft
    reader looks for ``[identity].short_id`` and ``[operator].*`` with
    ``flight_date``. Everything else — ``[customer]``, ``[terra_exports]`` and
    the whole of ``[acquisition]`` — already shares key names, which is exactly
    what makes the mismatch easy to miss: the round-trip mostly works, and just
    drops the pilot, their credential, the aircraft and the flight date.

    Only the differing blocks are translated here; ``_toml_dict_to_draft`` then
    does the real parsing, so the sentinel handling (0.0-means-unset,
    ``sun_elevation_deg`` staying optional, the irradiance readings) has one
    implementation rather than a second copy that can drift.
    """
    def _block(key: str) -> dict:
        value = data.get(key)
        return value if isinstance(value, dict) else {}

    site = _block("site")
    flight = _block("flight")
    out = dict(data)
    out["identity"] = {
        "short_id": site.get("short_id", short_id),
        # ⚠️ Nothing writes [identity].vertical to site.toml today — the GUI
        # captures it at intake and `promote_to_site_toml` drops it (an open
        # owner decision, since it also drives the sensitivity class). Read it
        # anyway: when that is settled this path needs no change, and until
        # then the caller's "solar" default is the same assumption the rest of
        # the app already makes for a site.toml with no vertical.
        # 🔴 INFER FROM STRUCTURE BEFORE DEFAULTING. `[identity].vertical` is
        # absent from EVERY site.toml on disk (checked: 0 of them have it, and
        # `tnv.wizard.substation._project_to_toml` does not write one either),
        # so falling back to the caller's "solar" default meant loading a
        # substation site as solar and then STAMPING that on Submit.
        #
        # ⛔ Measured consequence: a site with a `[substation]` block resolves
        # to sensitivity BCSI; the same site with `identity.vertical = "solar"`
        # resolves to `farmer_confidential`, which is in
        # `tnv.ai.client._CLOUD_ALLOWED_CLASSES`. Opening a substation site and
        # pressing Submit — with no other edit — made BCSI imagery
        # cloud-eligible, silently.
        #
        # This is the #610 hole re-opened from the other side: that fix added
        # structural inference as the safety net, and `[identity].vertical`
        # takes PRECEDENCE over it, so writing the wrong value disables the net.
        # The inferrer is reused rather than reimplemented — a second copy of
        # "what makes a site a substation" would drift from the first.
        **({"vertical": _resolved_vertical(data)}
           if _resolved_vertical(data) else {}),
    }
    out["operator"] = {
        "pilot": flight.get("pilot", ""),
        "pilot_credential": flight.get("pilot_credential", ""),
        "aircraft": flight.get("aircraft", ""),
        "flight_date": flight.get("date", ""),
    }
    # [rtk_setup] already shares its key names between the two files, so
    # `dict(data)` above carries it through untranslated — the same as
    # [acquisition]. Named here so a reader looking for it finds the reason
    # rather than assuming it was forgotten.
    return out


def list_drafts(repo_root: Path) -> list[DraftSummary]:
    """Every unfinished intake draft (``sites/*/.intake-draft.toml``), newest-saved
    first. Skips unreadable/malformed draft files (best-effort).

    ⚠️ "A submitted inspection has no draft file" WAS the assumption here, and it is
    false: editing any field after Submit re-arms the autosave and recreates one.
    Such a draft is not unfinished work — it is a correction that has not reached
    ``site.toml``, and the pipeline still runs the old value. ``has_site_toml``
    distinguishes them so the Sites screen can stop calling both "a draft"."""
    sites_dir = repo_root / "sites"
    if not sites_dir.is_dir():
        return []
    summaries: list[DraftSummary] = []
    for child in sites_dir.iterdir():
        if not child.is_dir() or not (child / DRAFT_FILENAME).is_file():
            continue
        draft = load_draft(repo_root, child.name)
        if draft is None:
            continue
        summaries.append(
            DraftSummary(
                short_id=draft.short_id or child.name,
                customer_name=draft.customer_name,
                customer_slug=draft.customer_slug,
                site_name=draft.site_name,
                last_saved_utc=draft.last_saved_utc,
                has_site_toml=(child / "site.toml").is_file(),
            )
        )
    summaries.sort(key=lambda d: d.last_saved_utc, reverse=True)
    return summaries


def save_draft(repo_root: Path, draft: IntakeDraft) -> Path:
    """Write the draft to ``<repo>/sites/<short_id>/.intake-draft.toml``.

    Stamps :attr:`IntakeDraft.last_saved_utc` so the screen can show
    "Draft saved HH:MM". Requires a non-empty ``short_id`` so the
    persistence path is well-defined.
    """
    if not draft.short_id:
        raise ValueError("save_draft: draft.short_id is required")
    draft.last_saved_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    path = draft_path(repo_root, draft.short_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        tomli_w.dump(_draft_to_toml_dict(draft), f)
    return path


def delete_draft(repo_root: Path, short_id: str) -> bool:
    """Remove the draft file. Returns True if the file existed."""
    path = draft_path(repo_root, short_id)
    if path.is_file():
        path.unlink()
        return True
    return False


# ---------------------------------------------------------------------------
# Promote draft to site.toml
# ---------------------------------------------------------------------------


def _read_site_toml(site_dir: Path) -> dict:
    """The existing site.toml, as the base for a merge.

    🔴 THIS USED TO RETURN ``{}`` ON A PARSE ERROR, AND THAT DESTROYED CONFIG.

    ``{}`` means "there is nothing here yet". A file that fails to parse is not
    nothing — it is a file whose contents could not be read. Conflating the two
    made the next Submit merge the draft onto an empty base and write the result
    straight over the unreadable original. Driven 2026-08-08:

        [notes]    -> gone
        [branding] -> gone
        [detect]   -> gone      <- source_type + frames_dir

    ``[detect]`` is the serious loss: the site is left unable to run at all,
    silently, and the operator-authored blocks this merge was specifically
    written to preserve are exactly what disappears.

    ⚠️ The trigger is not hypothetical here. A PowerShell-written BOM breaks
    ``tomllib`` and has done so TWICE on this machine
    (``reference-powershell-bom-breaks-toml``): one stray ``Set-Content`` turns a
    good site.toml into an unparseable one, and the next Submit then replaced it.

    ABSENT still returns ``{}`` — a first Submit for a new site has no file yet,
    and that is a normal state rather than an error.
    """
    path = site_dir / "site.toml"
    if not path.is_file():
        return {}
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as exc:
        logger.warning("intake_draft: %s could not be parsed: %s", path, exc)
        raise UnreadableSiteToml(
            f"{path} exists but could not be parsed: {exc}") from exc
    except OSError as exc:
        # Unreadable for a filesystem reason (locked, permissions, a failing
        # drive) is likewise NOT "no file"; overwriting would be just as lossy.
        logger.warning("intake_draft: %s could not be opened: %s", path, exc)
        raise UnreadableSiteToml(
            f"{path} exists but could not be opened: {exc}") from exc


def _apply_draft_to_site_dict(existing: dict, draft: IntakeDraft) -> dict:
    """Merge the form payload onto an existing site.toml dict; unknown
    top-level sections (notes, branding, etc.) survive."""
    out = dict(existing)
    out.setdefault("site", {})
    out.setdefault("customer", {})
    out.setdefault("flight", {})
    out.setdefault("acquisition", {})
    out.setdefault("terra_exports", {})

    # 🔴 REGULATORY. The GUI captures the vertical and this function used to
    # DROP it, so every site.toml the operator app has ever written lacks
    # `[identity].vertical`. `resolve_sensitivity_class_for_site` then falls
    # through to DEFAULT_SENSITIVITY_CLASS = "farmer_confidential", which IS in
    # `_CLOUD_ALLOWED_CLASSES` — so a SUBSTATION job was classified non-BCSI and
    # its context became eligible to route to the cloud API. Substation imagery
    # is BCSI under NERC CIP; methane is CEII. Both must be refused.
    #
    # Fourth instance of the write/read asymmetry after #555/#563/#564: one side
    # captures a value and the other reads a different key, or none at all.
    #
    # ⚠️ Written UNCONDITIONALLY, not `if draft.vertical`. The dataclass default
    # is "solar", so a falsy guard could not distinguish "operator chose solar"
    # from "nothing set" — and the absent case is exactly the hole being closed.
    out.setdefault("identity", {})
    # ⛔ DO NOT STAMP A VERTICAL THE OPERATOR DID NOT CHOOSE. Writing
    # `draft.vertical or "solar"` unconditionally is what converted a
    # substation site to solar on any Submit — including a Submit that only
    # corrected a pilot name. When the draft carries no explicit vertical, fall
    # back to what the file's own structure says rather than to "solar".
    _chosen = (draft.vertical or "").strip().lower()
    _structural = _resolved_vertical(out)
    out["identity"]["vertical"] = _chosen or _structural or "solar"

    # 🔴 WRITE THE [detect] IDENTITY KEYS. `tnv.detect._require_detect_cfg`
    # demands source_type / tenant_id / site_id / mission_id, and the GUI wrote
    # none of them -- so a GUI-created site raised
    # `KeyError: '[detect] section is missing from site.toml'` before Detect
    # even started. Fixing the [loss_model] gap moved the failure one stage
    # EARLIER, from Analyze to Detect; it did not make the site runnable.
    #
    # ⛔ Every one of these is DERIVED from something the operator already
    # typed -- customer slug, site short_id, flight date -- using the same
    # rules as `tnv/wizard/site.py`. None of them is a decision a week-one
    # operator could make, which is why the GUI must never show them.
    #
    # ⚠️ `source_type` is NOT guessed. It follows what the operator actually
    # supplied: a Terra ortho path means `validated_ortho`, otherwise the
    # frames path means `rjpeg_frame`. With neither, the block is written
    # WITHOUT a source_type so the existing error still names the missing
    # piece rather than this code inventing a path that does not exist.
    _tenant = (out.get("customer") or {}).get("slug") or draft.customer_slug
    _short = (out.get("site") or {}).get("short_id") or draft.short_id
    _flight_date = (out.get("flight") or {}).get("date") or getattr(
        draft, "flight_date", "") or ""
    # ⛔ Only when a SOURCE exists. Identity keys on a site with no ortho and
    # no frames serve no purpose -- it cannot run either way -- and writing a
    # partial `[detect]` would make a source-less site look configured.
    # `test_no_tif_leaves_the_detect_block_untouched` pins that, and it is
    # right: absent is clearer than half-present.
    _has_source = bool(
        (out.get("detect") or {}).get("source_type")
        or ((out.get("detect") or {}).get("validated_ortho") or {}).get("ortho_path")
        or ((out.get("detect") or {}).get("rjpeg_frame") or {}).get("frames_dir")
        or (draft.radiometric_tif_path or "").strip()
        or (draft.frames_dir or "").strip()
    )
    if _short and _has_source:
        detect = dict(out.get("detect") or {})
        detect.setdefault("tenant_id", str(_tenant or "_ad_hoc"))
        detect.setdefault("site_id", str(_short))
        if "mission_id" not in detect and _flight_date:
            try:
                from tnv.wizard._common import derive_mission_id
                detect["mission_id"] = derive_mission_id(str(_flight_date))
            except Exception:
                # A mission id we cannot derive is left ABSENT, so the existing
                # error names it. Inventing one would satisfy the check while
                # mislabelling every audit record for the flight.
                pass
        # The Terra radiometric TIF is already mirrored to
        # `[detect.validated_ortho].ortho_path` on promote (2026-08-03); read
        # it from there or from the draft field it comes from.
        ortho = ((detect.get("validated_ortho") or {}).get("ortho_path")
                 or draft.radiometric_tif_path or "")
        # The Flight-data panel's folder, or one already in site.toml. Until
        # that panel existed this could ONLY find a hand-written value, so an
        # SD-card inspection could not be created in the app at all.
        #
        # `source_type` is still never GUESSED: with neither an ortho nor a
        # frames folder the block is written without one, so the existing error
        # names the missing piece instead of this code inventing a path.
        frames = ((detect.get("rjpeg_frame") or {}).get("frames_dir")
                  or draft.frames_dir or "")
        if "source_type" not in detect:
            if str(ortho).strip():
                detect["source_type"] = "validated_ortho"
                detect.setdefault("validated_ortho",
                                  {"ortho_path": str(ortho).strip()})
            elif str(frames).strip():
                detect["source_type"] = "rjpeg_frame"
                detect.setdefault("rjpeg_frame",
                                  {"frames_dir": str(frames).strip()})
        if detect:
            out["detect"] = detect

    # 🔴 CASCADE THE CUSTOMER'S LOSS MODEL. Without it Analyze raises
    # `KeyError: 'loss_model'` after a full Detect -- see
    # `_customer_loss_model`.
    #
    # ⛔ NEVER OVERWRITE AN EXISTING BLOCK. A site may have negotiated its own
    # tariff, and silently replacing it with the portfolio default would move
    # every dollar figure in its report with nothing on screen to show it
    # happened. Inheritance fills a gap; it does not win an argument.
    existing = out.get("loss_model")
    nameplate = (existing or {}).get("module_w_dc") if isinstance(existing, dict) else None
    nameplate_missing = (not isinstance(nameplate, (int, float)) or isinstance(nameplate, bool)
                         or nameplate <= 0)
    if not existing or nameplate_missing:
        inherited = _customer_loss_model(
            getattr(draft, "repo_root", None) or _REPO_ROOT_FOR_DRAFT,
            (out.get("customer") or {}).get("slug") or draft.customer_slug,
        )
        if inherited and not existing:
            out["loss_model"] = inherited
        elif inherited and nameplate_missing and inherited.get("module_w_dc"):
            # Gap-filling ONE missing key is not the overwrite guarded
            # against above: a block written before the customer record had
            # a nameplate (or before the field was required) stays stuck
            # otherwise — Analyze refuses to run, the operator sets the
            # nameplate on the customer form, Submit again, same error
            # (code review 2026-10-20). Only the nameplate, only when absent.
            existing["module_w_dc"] = inherited["module_w_dc"]

    if draft.short_id:
        out["site"]["short_id"] = draft.short_id
    if draft.site_name:
        out["site"]["name"] = draft.site_name
    if draft.capacity_mw:
        out["site"]["capacity_mw"] = float(draft.capacity_mw)
    if draft.location:
        out["site"]["location"] = draft.location

    if draft.customer_slug:
        out["customer"]["slug"] = draft.customer_slug
    if draft.customer_name:
        out["customer"]["name"] = draft.customer_name

    if draft.pilot:
        out["flight"]["pilot"] = draft.pilot
    if draft.pilot_credential:
        out["flight"]["pilot_credential"] = draft.pilot_credential
    if draft.aircraft:
        out["flight"]["aircraft"] = draft.aircraft
    if draft.flight_date:
        out["flight"]["date"] = draft.flight_date

    out["terra_exports"].update(
        {
            "radiometric_tif": draft.radiometric_tif_path,
            "rgb_tif": draft.rgb_tif_path,
            "at_report_pdf": draft.at_report_pdf_path,
        }
    )

    # Bridge the Terra panel to the key detect actually reads.
    #
    # Until 2026-08-03 these three paths were written to [terra_exports] and stopped
    # there: detect's ortho branch requires ``[detect.validated_ortho].ortho_path``
    # (tnv/detect.py:176) and NOTHING wrote it, so an operator could fill in the
    # Terra Exports panel and have the pipeline never see the file. The intake
    # never touched the [detect] block at all.
    #
    # Two deliberate limits on how far this goes:
    #   * ``ortho_path`` is mirrored whenever a radiometric TIF is supplied. That is
    #     harmless on its own — the table is only consulted when ``source_type``
    #     selects the ortho branch.
    #   * ``source_type`` is set ONLY when the operator has not already chosen one.
    #     Overwriting an explicit ``rjpeg_frame`` because a stale TIF path lingered
    #     in the draft would silently redirect the whole run to a different source.
    if draft.frames_dir:
        out.setdefault("detect", {}).setdefault("rjpeg_frame", {})
        out["detect"]["rjpeg_frame"]["frames_dir"] = draft.frames_dir

    if draft.radiometric_tif_path:
        out.setdefault("detect", {})
        out["detect"].setdefault("validated_ortho", {})
        out["detect"]["validated_ortho"]["ortho_path"] = draft.radiometric_tif_path
        out["detect"].setdefault("source_type", "validated_ortho")

    # 🔴 THESE WRITES USED TO BE UNCONDITIONAL, AND THAT DESTROYED REAL DATA.
    #
    # Nothing hydrates an IntakeDraft from an existing site.toml — `load_draft` reads
    # only `.intake-draft.toml`. So an operator who picked an existing site from the
    # Customer & Site picker to fix a typo, never opened the Acquisition panel, and
    # pressed Submit wrote a draft full of 0.0 sentinels straight over the flight's
    # measured radiometry:
    #
    #     ambient 33.9 -> 0.0 · reflected_temp 33.9 -> 0.0 · rh 25.0 -> 0.0
    #     pressure 1010.0 -> 0.0 · irradiance_readings [1012] -> []
    #
    # `reflected_temp_c = 0.0` is exactly the value that makes 100% of a flight's
    # frames read implausible, and an empty readings list fails the IEC irradiance
    # gate closed — on a flight where irradiance WAS measured. Silent, and only
    # detectable at detect time, after the drive home.
    #
    # 🔑 The fix is possible because this function already receives `existing`: a
    # draft that has nothing to say about a field must not overwrite what is on disk.
    # `0.0` is this app's "not entered" sentinel for these fields (see IntakeDraft),
    # so a 0.0 draft value carries no information — it is silence, not a measurement.
    # An operator who genuinely means to change a value types a real one, and that
    # still writes through.
    #
    # ⚠️ NOT a general "skip falsy" rule: `sun_elevation_deg` is optional-with-None
    # precisely because 0 degrees is a REAL elevation, and that field is handled
    # separately below. The sentinel is per-field, not a blanket truth.
    def _keep(key: str, value: float) -> None:
        """Write `value`, unless it is the unset sentinel and disk has something."""
        if value == 0.0 and out["acquisition"].get(key) not in (None, 0.0):
            return
        out["acquisition"][key] = float(value)

    _keep("ambient_c_takeoff", draft.ambient_c_takeoff)
    _keep("ambient_c_landing", draft.ambient_c_landing)
    _keep("wind_avg_m_per_s", draft.wind_avg_m_per_s)
    _keep("wind_gust_m_per_s", draft.wind_gust_m_per_s)
    _keep("reflected_temp_c", draft.reflected_temp_c)
    if draft.acquisition_notes:
        out["acquisition"]["notes"] = draft.acquisition_notes
    # Same reasoning: an EMPTY readings list is "the draft never loaded them", not
    # "the operator deleted every reading". Deleting the last reading deliberately is
    # possible from the panel but vanishingly rare next to the silent-wipe path, and
    # a lost pyranometer log costs a flight.
    if draft.irradiance_readings or not out["acquisition"].get("irradiance_readings"):
        out["acquisition"]["irradiance_readings"] = [
            {"time": r.time, "w_per_m2": int(r.w_per_m2)}
            for r in draft.irradiance_readings
        ]
    # Written only when captured — see the field comment. Absent is honest; 0.0
    # would be a false claim that the sun was on the horizon.
    if draft.sun_elevation_deg is not None:
        out["acquisition"]["sun_elevation_deg"] = float(draft.sun_elevation_deg)
    # 🔴 THIS provenance flag IS written, unlike sun_elevation_from_frames
    # below, and the difference is the whole rule: `tnv/report.py` READS
    # `reflected_temp_from_ambient` and prints "(assumed = ambient; sky not
    # measured)" beside the value. It has a consumer, so it is not a stranded
    # key -- and without it a GUI-created site prints a bare figure that reads
    # as a MEASUREMENT of the sky.
    #
    # ⛔ Until 2026-09-06 only the CLI wizard could set it (0 occurrences in
    # terranova_operator/), which is the fifth instance of the named GUI/CLI
    # parity gap and the fifth instance of the report-fabrication pattern
    # (#590/#591 emissivity, #608 a stabilization row asserting PASS on a
    # BYPASSED record, #612 "0 m/s - PASS" for a wind reading IEC requires).
    #
    # Written only alongside a value, and only when the operator used the
    # explicit "Same as ambient" action -- never inferred from
    # `reflected_temp_c == ambient_c_takeoff`, because the sky genuinely reads
    # at ambient under overcast and a claim derived from a coincidence is a
    # wrong claim about where the number came from.
    # ⚠️ `reflected_temp_c` is a float with a 0.0 UNSET sentinel, not an
    # Optional -- so the guard is the sentinel, not `is not None`. Getting
    # that wrong would stamp 'assumed = ambient' onto a flight that never
    # recorded a reflected temperature at all.
    if draft.reflected_temp_from_ambient and draft.reflected_temp_c != 0.0:
        out["acquisition"]["reflected_temp_from_ambient"] = True
    else:
        out["acquisition"].pop("reflected_temp_from_ambient", None)
    # ⚠️ The `sun_elevation_from_frames` PROVENANCE is deliberately NOT written to
    # site.toml. The CLI wizard does not write it either — it carries the flag to
    # the confirm-before-write echo and the audit event only, and nothing in
    # tnv/ reads it back. Persisting it here would invent a key no consumer
    # reads, which is precisely the stranded-key bug #555 fixed (and the guard in
    # tests/test_site_toml_keys_are_consumed.py caught this on the first attempt).
    # It IS kept in the draft, so the panel can restore it across a save/reload.
    # emissivity defaults to the IEC PV-glass value, not 0.0, so it always carries
    # information and writes unconditionally.
    # Ground-truth reference reading. Written only when a temperature was
    # actually captured — same reasoning as sun_elevation_deg above: absent is
    # honest, and 0.0 would be a fabricated measurement in the deliverable. The
    # descriptive fields ride with it rather than standing alone, because a
    # target or an instrument without a reading describes nothing.
    if draft.ground_truth_temp_c is not None:
        out["acquisition"]["ground_truth_temp_c"] = float(draft.ground_truth_temp_c)
        out["acquisition"]["ground_truth_target"] = draft.ground_truth_target
        out["acquisition"]["ground_truth_time_local"] = draft.ground_truth_time_local
        out["acquisition"]["ground_truth_instrument"] = draft.ground_truth_instrument
        # ⚠️ Always written, even blank. `tnv.ground_truth` treats an unrecorded
        # method as NOT independent, so a missing key fails closed — but a
        # present, empty key makes the omission visible in the file rather than
        # leaving a reader to wonder whether it was dropped in transit.
        out["acquisition"]["ground_truth_method"] = draft.ground_truth_method
        # Same rule, same reason: unrecorded fails closed via
        # is_camera_comparable, and writing the empty key makes that visible.
        out["acquisition"]["ground_truth_surface"] = draft.ground_truth_surface

    out["acquisition"]["emissivity"] = float(draft.emissivity)
    _keep("rh_percent", draft.rh_percent)
    _keep("pressure_hpa", draft.pressure_hpa)
    if draft.sensor_calibration_id:
        out["acquisition"]["sensor_calibration_id"] = draft.sensor_calibration_id
    if draft.calibration_date_utc:
        out["acquisition"]["calibration_date_utc"] = draft.calibration_date_utc
    # The pyranometer's three, written on the same terms as the camera's above:
    # present only when recorded, so an unfilled field stays visibly unfilled
    # rather than becoming an empty string that `irradiance_traceability` has to
    # re-detect. It refuses on both, but a key that is absent reads as "never
    # asked" and an empty one reads as "asked and skipped" -- and those are
    # different conversations to have with an operator.
    if draft.irradiance_instrument:
        out["acquisition"]["irradiance_instrument"] = draft.irradiance_instrument
    if draft.irradiance_cal_cert_id:
        out["acquisition"]["irradiance_cal_cert_id"] = draft.irradiance_cal_cert_id
    if draft.irradiance_cal_date:
        out["acquisition"]["irradiance_cal_date"] = draft.irradiance_cal_date
    if draft.nuc_last_done_utc:
        out["acquisition"]["nuc_last_done_utc"] = draft.nuc_last_done_utc
    _keep("distance_to_target_m", draft.distance_to_target_m)

    # RTK setup — its OWN table, because it describes positioning provenance
    # rather than radiometric conditions, and `tnv.rtk_setup` reads it there.
    #
    # ⚠️ Written only when the operator recorded something. An empty
    # [rtk_setup] would assert "RTK was used, everything unrecorded"; a non-RTK
    # flight declares itself through [rtk_gate] instead.
    #
    # 🔑 `antenna_height_confirmed` rides ONLY with a height. The catalog offers
    # a prefill so the operator does not retype a familiar number, and this flag
    # is the whole difference between a number they affirmed for THIS setup and
    # one that was merely shown to them. A confirmation with nothing behind it
    # would launder the prefill into a measurement — #571's shape.
    if _has_rtk_setup(draft):
        rtk = out.setdefault("rtk_setup", {})
        if draft.rtk_basestation_serial:
            rtk["basestation_serial"] = draft.rtk_basestation_serial
        if draft.rtk_antenna_height_m is not None:
            rtk["antenna_height_m"] = float(draft.rtk_antenna_height_m)
            rtk["antenna_height_confirmed"] = bool(
                draft.rtk_antenna_height_confirmed
            )
        if draft.rtk_correction_source:
            rtk["correction_source"] = draft.rtk_correction_source
        if draft.rtk_survey_method:
            rtk["survey_method"] = draft.rtk_survey_method
    return out


def preview_site_toml(repo_root: Path, draft: IntakeDraft) -> dict:
    """The EXACT document :func:`promote_to_site_toml` would write, without writing it.

    Exists so a caller can validate what is about to reach disk — the
    confirm-before-write screen runs ``tnv.acquisition_check`` against this.

    🔑 ``promote_to_site_toml`` calls this rather than rebuilding the merge itself.
    Two code paths constructing "the document" separately would drift, and the check
    would then be validating a document that is not the one written — a guard passing
    on the wrong artifact, which is worse than no guard at all.
    """
    if not draft.short_id:
        raise ValueError("preview_site_toml: draft.short_id is required")
    site_dir = repo_root / "sites" / draft.short_id
    return _apply_draft_to_site_dict(_read_site_toml(site_dir), draft)


def promote_to_site_toml(
    repo_root: Path, draft: IntakeDraft, *, delete_after: bool = True
) -> Path:
    """Merge the draft into ``<site>/site.toml`` and optionally remove
    the draft file. Returns the path of the written site.toml."""
    if not draft.short_id:
        raise ValueError("promote_to_site_toml: draft.short_id is required")
    site_dir = repo_root / "sites" / draft.short_id
    site_dir.mkdir(parents=True, exist_ok=True)
    merged = preview_site_toml(repo_root, draft)

    path = site_dir / "site.toml"
    with open(path, "wb") as f:
        tomli_w.dump(merged, f)

    if delete_after:
        delete_draft(repo_root, draft.short_id)
    return path
