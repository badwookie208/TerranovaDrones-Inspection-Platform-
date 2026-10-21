"""The module nameplate (W DC per module): required, no default, one gate.

Every kW, MWh and $ figure in a report multiplies by ``[loss_model].module_w_dc``,
and a default of 550 W sat silently behind Permian's 405 W modules. From
2026-10-20 there is no default anywhere; this module is the ONE place that
decides whether a site has a usable nameplate, so the worker (before an hour
of Detect), Analyze and the Submit panel agree to the letter.
"""
from __future__ import annotations

from typing import Optional

from tnv.errors import OperatorFacingError

MODULE_NAMEPLATE_FIELD = "module_w_dc"

MISSING_NAMEPLATE_MESSAGE = (
    "This site has no module nameplate: [loss_model].module_w_dc is missing "
    "from site.toml, or is not a number above 0. Set it to the W DC per module "
    "from the module datasheet — in the app: open the customer record, fill "
    "'Module nameplate (W DC)', save, and Submit the inspection again; or edit "
    "site.toml by hand — then run again. There is no default: every MW and $ "
    "figure in the report multiplies by it."
)


def nameplate_from(cfg: dict) -> Optional[float]:
    """The site's usable nameplate, or ``None``: a number above 0 under
    ``[loss_model].module_w_dc``. Strings, bools, 0 and negatives are not
    usable — never coerced, never defaulted."""
    block = cfg.get("loss_model") if isinstance(cfg, dict) else None
    value = block.get(MODULE_NAMEPLATE_FIELD) if isinstance(block, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return float(value)


def require_module_nameplate(cfg: dict) -> float:
    """The nameplate, or :class:`OperatorFacingError` naming the field."""
    value = nameplate_from(cfg)
    if value is None:
        raise OperatorFacingError(MISSING_NAMEPLATE_MESSAGE)
    return value
