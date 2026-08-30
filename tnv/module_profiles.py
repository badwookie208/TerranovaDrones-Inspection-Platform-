"""PV module datasheet profiles, keyed by model.

Mirrors :mod:`tnv.aircraft_profiles` and :mod:`tnv.basestation_profiles`: a
best-effort TOML catalog under ``config/``, loaded into a dataclass, with a
corrupt file degrading to an empty catalog rather than stopping an inspection.

WHY IT EXISTS
-------------
Every length the platform reports traces back to one anchor. Until 2026-08-30
that anchor was a barometer: ``module_width_m`` carried **1.13 m** for block
087, inferred from that site's own imagery whose GSD was ~11% high, against a
real **1.002 m**. Wrong by 12.8% for six weeks. What settled it was the model
number on the back of a panel — a fact the customer already had.

🔑 THE CONTRADICTION RULE
-------------------------
:func:`resolve_module_dims` **raises** when ``[array]`` carries both a
``module_model`` and explicit ``module_width_m`` / ``module_length_m`` that
disagree. It does not pick a winner.

That is deliberate and it is the one place in this module that is not
fail-soft. These dimensions set the pitch that subdivides a row into modules,
so they set ``ModuleCrop.module_key`` → ``module_id`` → the re-key that 1,425
adjudications and 1,274 verdict stamps join through. Measured 2026-08-18, a
**0.088%** change re-indexed modules on 1 of 60 frames. Silently preferring one
source over the other would move labels onto different glass and report
success. A contradiction in config is an operator error with a one-line fix,
and it should say so loudly.

⚠️ No existing site can trip this: ``module_model`` is a new key, so a site
without it behaves exactly as it did.

WHAT IS NOT HERE
----------------
The inter-module gap and ``gsd_calibration``. The gap is how the installer
clamped the panels (1.7–11.8 mm across four block-087 flights) and the
calibration belongs to a sortie's altitude reference; neither is a property of
the glass. Both live per-site in ``[array]``. Same device-vs-setup split the
base-station catalog already made for antenna height.
"""
from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

PROFILES_RELATIVE_PATH = Path("config") / "module_profiles.toml"

#: How far the cell grid may fall short of the frame width before the row is
#: called self-inconsistent. ``cells_across * cell_mm`` is the GLASS the cells
#: occupy; the remainder is frame and margin, which is a few mm per side on
#: every module the platform has seen (block 087: 1002 - 996 = 6 mm total).
#: 40 mm is loose enough for any real framing and tight enough that a mistyped
#: cell size — 182 instead of 166, the exact error made on 2026-08-28 — lands
#: outside it: 6 x 182 = 1092 against a 1002 mm frame is 90 mm of overhang.
_CELL_GRID_SLACK_MM = 40.0

#: Dimensions must agree to this to be called the same module. A millimetre is
#: below the resolution of any datasheet and far below the 2 mm change already
#: measured to re-index a frame, so this refuses real disagreements without
#: tripping on rounding.
DIMS_AGREEMENT_TOLERANCE_M = 0.001


class ModuleProfileConflict(ValueError):
    """``[array]`` declares a module model AND dimensions that disagree with it.

    Raised rather than resolved: see the module docstring. Carries both
    readings so the operator does not have to go looking for them.
    """


@dataclass
class ModuleProfile:
    """One PV module type, as its datasheet describes it."""

    #: Primary key — the manufacturer's type string, e.g. "JKM405M-72HL-V".
    model: str

    #: Manufacturer, e.g. "JinkoSolar".
    make: str

    #: SHORT side (m), frame outer edge to frame outer edge. This is the axis
    #: modules repeat along inside a row, so it is what the crop pitch is built
    #: from — but the PITCH is this plus the site's inter-module gap, and this
    #: value is NOT a pitch. Conflating the two is the defect
    #: ``derive_pitch_px`` carried until 2026-08-30.
    width_m: float

    #: LONG side (m), frame to frame. Portrait across the row on a tracker.
    length_m: float

    #: Cells along the SHORT axis. 6 for a 144-half-cell module.
    cells_across: int = 0

    #: Cell pitch (mm) along the short axis — a quantised value (156.75 M2,
    #: 158.75 G1, 166 M6, 182 M10, 210 M12).
    cell_mm: float = 0.0

    #: Nameplate DC watts. Feeds nothing here; recorded so the loss model's
    #: ``module_w_dc`` has a datasheet to be checked against.
    nameplate_w: float = 0.0

    #: "datasheet" | "measured_on_site". Kept because a measured entry is a
    #: weaker claim than a datasheet one and a consumer should be able to tell.
    dimensions_source: str = "datasheet"

    notes: str = ""

    @property
    def cell_grid_mm(self) -> float:
        """Glass the cell row occupies (mm). 0.0 when cells are not recorded."""
        return float(self.cells_across) * float(self.cell_mm)

    def cell_geometry_is_consistent(self) -> bool:
        """Does the cell grid fit inside the frame, with plausible margin?

        A row that fails this was mistyped: the cells either overhang the frame
        or leave far more margin than a frame has. Cheap, and it is exactly the
        check that would have caught reading an M6 module's grid as M10.

        ``True`` when cells are not recorded — an absent grid is not a wrong
        one, and refusing an entry for having less detail would push operators
        toward omitting the field.
        """
        if self.cells_across <= 0 or self.cell_mm <= 0:
            return True
        margin_mm = (float(self.width_m) * 1000.0) - self.cell_grid_mm
        return 0.0 <= margin_mm <= _CELL_GRID_SLACK_MM

    def display_label(self) -> str:
        """Render label for pickers + CLI output, matching the sibling catalogs."""
        return f"{self.make} {self.model} ({self.width_m:.3f} x {self.length_m:.3f} m)"


def resolve_profiles_path(repo_root: Path) -> Path:
    """Return the canonical profiles file path for *repo_root*."""
    return Path(repo_root) / PROFILES_RELATIVE_PATH


def find_catalog_root(site_dir: "Path | None") -> Path | None:
    """Walk up from *site_dir*, then from this file, looking for the catalog.

    Same resolution `tnv.detect._load_iec_thresholds` uses for
    ``config/iec_thresholds.toml``, so the two config files are found the same
    way and an operator who relocates one relocates both. ``None`` when no
    catalog exists anywhere on either path — which callers treat as an empty
    catalog, not an error.
    """
    here = Path(__file__).resolve()
    candidates: list[Path] = []
    if site_dir is not None:
        candidates.append(Path(site_dir).resolve())
    candidates.extend(here.parents)
    for p in candidates:
        if (p / PROFILES_RELATIVE_PATH).is_file():
            return p
    return None


def load_profiles(repo_root: Path) -> list[ModuleProfile]:
    """Return the profiles at ``<repo_root>/config/module_profiles.toml``.

    Best-effort, exactly like the aircraft and base-station loaders: an empty
    list when the file is missing, unreadable, malformed, or the wrong shape.
    A row missing ``model`` or a usable dimension is skipped with a warning so
    one bad entry does not drop the rest.

    🔑 A corrupt catalog must not stop an inspection. Returning ``[]`` leaves
    every caller on the behaviour it had before this file existed.
    """
    path = resolve_profiles_path(repo_root)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        logger.warning("module profile catalog at %s is unreadable (%s); "
                       "continuing with an empty catalog", path, exc)
        return []

    rows = raw.get("module")
    if not isinstance(rows, list):
        logger.warning("module profile catalog at %s has no [[module]] array; "
                       "continuing with an empty catalog", path)
        return []

    out: list[ModuleProfile] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        profile = _dict_to_profile(row)
        if profile is None:
            continue
        if not profile.cell_geometry_is_consistent():
            # Loud, but not fatal: the dimensions are still usable and they are
            # what the grid needs. The cell grid only feeds the self-check.
            logger.warning(
                "module profile %r: %d cells x %.1f mm = %.1f mm does not fit a "
                "%.1f mm frame with plausible margin - check the cell size "
                "against the datasheet",
                profile.model, profile.cells_across, profile.cell_mm,
                profile.cell_grid_mm, profile.width_m * 1000.0)
        out.append(profile)
    return out


def get_profile_by_model(model: str,
                         profiles: list[ModuleProfile]) -> ModuleProfile | None:
    """Case-insensitive, whitespace-tolerant lookup. ``None`` when absent.

    Operators type this off a sticker, so ``jkm405m-72hl-v`` and
    ``  JKM405M-72HL-V `` must both find the row.
    """
    if not model or not str(model).strip():
        return None
    want = str(model).strip().casefold()
    for p in profiles:
        if p.model.strip().casefold() == want:
            return p
    return None


def resolve_module_dims(array_cfg: dict | None,
                        site_dir: "Path | None" = None,
                        ) -> tuple[float, float] | None:
    """``(width_m, length_m)`` for an ``[array]`` block, or ``None``.

    Resolution order:

    1. no ``module_model`` -> explicit dims if usable, else ``None``
       (exactly today's behaviour);
    2. ``module_model`` that resolves and NO explicit dims -> the catalog;
    3. both present and AGREEING within
       :data:`DIMS_AGREEMENT_TOLERANCE_M` -> the catalog;
    4. both present and DISAGREEING -> :class:`ModuleProfileConflict`.

    ⚠️ An unknown ``module_model`` does NOT raise. A model absent from the
    catalog is an incomplete catalog, not a contradiction, and the explicit
    dims (or ``None``) still carry the run — but it warns, because a
    silently-ignored model number would let an operator believe the datasheet
    was in use when it was not.
    """
    if not isinstance(array_cfg, dict):
        return None

    explicit = _explicit_dims(array_cfg)
    model = array_cfg.get("module_model")
    if not model or not str(model).strip():
        return explicit

    root = find_catalog_root(site_dir)
    profile = (get_profile_by_model(str(model), load_profiles(root))
               if root is not None else None)
    if profile is None:
        logger.warning(
            "site declares module_model=%r, which is not in the module catalog "
            "(%s). Falling back to the site's explicit dimensions (%s). Add the "
            "model to the catalog so the dimensions come from its datasheet.",
            model, PROFILES_RELATIVE_PATH,
            "present" if explicit else "absent")
        return explicit

    catalog = (float(profile.width_m), float(profile.length_m))
    if explicit is None:
        return catalog

    dw = abs(catalog[0] - explicit[0])
    dl = abs(catalog[1] - explicit[1])
    if dw > DIMS_AGREEMENT_TOLERANCE_M or dl > DIMS_AGREEMENT_TOLERANCE_M:
        raise ModuleProfileConflict(
            f"[array] declares module_model={model!r}, whose datasheet is "
            f"{catalog[0]:.4f} x {catalog[1]:.4f} m, but also "
            f"module_width_m={explicit[0]:.4f} / module_length_m={explicit[1]:.4f}. "
            f"They differ by {dw * 1000:.1f} mm / {dl * 1000:.1f} mm. "
            f"These dimensions set the crop pitch that produces module_id, which "
            f"adjudications join through, so this is not resolved by preferring "
            f"one - delete whichever is wrong.")
    return catalog


def _explicit_dims(array_cfg: dict) -> tuple[float, float] | None:
    """``module_width_m`` / ``module_length_m`` when both are usable."""
    w, l = array_cfg.get("module_width_m"), array_cfg.get("module_length_m")
    ok = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0
    return (float(w), float(l)) if (ok(w) and ok(l)) else None


def _dict_to_profile(row: dict) -> ModuleProfile | None:
    """One TOML row -> profile, or ``None`` when it cannot be one."""
    model = str(row.get("model") or "").strip()
    if not model:
        logger.warning("module profile row without a model, skipped: %r", row)
        return None
    w = _coerce_float(row.get("width_m"), default=0.0)
    l = _coerce_float(row.get("length_m"), default=0.0)
    if w <= 0 or l <= 0:
        logger.warning("module profile %r has unusable dimensions "
                       "(width_m=%r, length_m=%r), skipped",
                       model, row.get("width_m"), row.get("length_m"))
        return None
    return ModuleProfile(
        model=model,
        make=str(row.get("make") or "").strip(),
        width_m=w,
        length_m=l,
        cells_across=int(_coerce_float(row.get("cells_across"), default=0.0)),
        cell_mm=_coerce_float(row.get("cell_mm"), default=0.0),
        nameplate_w=_coerce_float(row.get("nameplate_w"), default=0.0),
        dimensions_source=str(row.get("dimensions_source") or "datasheet").strip(),
        notes=str(row.get("notes") or ""),
    )


def _coerce_float(value, *, default: float) -> float:
    """Numbers only. ``True`` is a Python ``int`` and would become 1.0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return float(value)


__all__ = [
    "DIMS_AGREEMENT_TOLERANCE_M",
    "ModuleProfile",
    "ModuleProfileConflict",
    "PROFILES_RELATIVE_PATH",
    "find_catalog_root",
    "get_profile_by_model",
    "load_profiles",
    "resolve_module_dims",
    "resolve_profiles_path",
]
