"""Per-vertical asset plugins for the customer-PDF rendering layer.

Each plugin knows how to draw the right marker shape for the
components it cares about (panel / module squares for solar,
bay rectangles for substation, KP markers for oil-field pipelines,
pole circles for utilities). PR D ships solar; the others land in
follow-up PRs as the platform expands those verticals.
"""

from tnv.customer_pdf.rendering.asset_plugins._base import AssetPlugin
from tnv.customer_pdf.rendering.asset_plugins.solar import SolarPlugin
from tnv.customer_pdf.rendering.asset_plugins.substation import SubstationPlugin

__all__ = [
    "AssetPlugin",
    "SolarPlugin",
    "SubstationPlugin",
    "default_plugin",
    "plugin_for_vertical",
]


def default_plugin() -> AssetPlugin:
    """Return the solar plugin — the platform's first-class vertical."""
    return SolarPlugin()


_PLUGINS: dict[str, type[AssetPlugin]] = {
    "solar": SolarPlugin,
    "substation": SubstationPlugin,
}


def plugin_for_vertical(vertical: str) -> AssetPlugin:
    """Look up the plugin by vertical name; falls back to the solar
    plugin for any vertical we haven't added a plugin for yet (the
    generic marker still draws something useful)."""
    cls = _PLUGINS.get((vertical or "").lower(), SolarPlugin)
    return cls()
