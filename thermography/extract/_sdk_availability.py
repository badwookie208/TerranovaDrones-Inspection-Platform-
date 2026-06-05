from __future__ import annotations

"""Vendor SDK availability probe — runtime introspection, no SDK call.

PR α' of the SDK-shim arc scoped in
`docs/scoping/sdk-shim-arc-2026-06-05.md`. This module answers the
question "do we have the Python binding for vendor X installed in
this environment?" without actually importing the vendor module
(which can have heavy side effects — SDK initialisation, native-
library loading, license-check prompts).

Used by the per-vertical extractors (`solar/rjpeg.py`,
`substation/thermal.py`) to decide between (a) calling the shim
when the binding is present, or (b) raising `NotImplementedError`
with a clear "install ``pip install dji_thermal_sdk``" message when
it isn't. Lets the platform ship in two postures simultaneously:

  * Base install (no vendor extras): the existing
    `NotImplementedError` path holds; CI base tier stays green.
  * SDK-extras install (e.g. ``pip install -e ".[dji]"``): the shim
    activates; the SDK-available CI matrix row exercises it.

Vendor → Python module name table is documented inline. Adding a new
vendor here is one line + the matching addition to
:data:`thermography.extract._vendor_dispatch.KNOWN_VENDORS`.
"""

import importlib.util
import logging

logger = logging.getLogger(__name__)

#: Per-vendor required Python binding. Used by :func:`check_sdk_available`
#: to introspect import availability via ``importlib.util.find_spec``
#: rather than actually importing — which avoids the binding's
#: initialisation side effects (native library loading, license probes).
#:
#: ``"workswell"`` maps to ``None`` because no public Python binding
#: exists today — :func:`check_sdk_available` always returns ``False``
#: for it. Defer wiring until a customer fleet uses Workswell.
_VENDOR_TO_MODULE: dict[str, str | None] = {
    "dji": "dji_thermal_sdk",
    "flir": "flirpy",
    "workswell": None,
}


def check_sdk_available(vendor: str) -> bool:
    """Return ``True`` iff the Python binding for *vendor* is importable.

    Uses :func:`importlib.util.find_spec` so the probe is side-effect-
    free — the vendor module is NOT actually imported, just looked up
    on the import path. Tests can patch :func:`_module_is_importable`
    to simulate any availability state without installing the real SDK.

    Unknown vendors (not in :data:`_VENDOR_TO_MODULE`) return ``False``;
    callers should check :data:`thermography.extract._vendor_dispatch.
    KNOWN_VENDORS` for valid vendor strings before asking, but this
    function won't crash on a typo.
    """
    module_name = _VENDOR_TO_MODULE.get(vendor)
    if module_name is None:
        return False
    return _module_is_importable(module_name)


def required_module(vendor: str) -> str | None:
    """Return the Python module name the *vendor* binding is published
    under, or ``None`` if no binding is wired today.

    Useful when the caller wants to produce a clear "install X" error
    message — :func:`thermography.extract.solar.rjpeg.extract_frame`
    and the substation parallel both want this for their
    ``NotImplementedError`` messages.
    """
    return _VENDOR_TO_MODULE.get(vendor)


def _module_is_importable(module_name: str) -> bool:
    """Lightweight ``importlib.util.find_spec`` probe.

    Lifted into its own helper so tests have a single swap point
    (same pattern as :func:`tnv.exif_nuc._read_tags` and
    :func:`thermography.extract._vendor_dispatch._read_exif_tags` —
    consolidated in the camera-calibration arc's pattern hooks).
    """
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ValueError) as exc:  # pragma: no cover
        logger.debug(
            "sdk_availability: find_spec(%s) raised: %s", module_name, exc
        )
        return False
