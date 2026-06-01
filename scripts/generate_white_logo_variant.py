"""Generate ``assets/terranova_logo_white.png`` from
``assets/terranova_logo.png``.

The source asset is the canonical brand mark — navy ``Terranova`` /
``DRONES`` wordmark + a deep-navy drone silhouette with a brighter-
blue accent in its centre, all on a white background. For the
operator HMI's navy nav rail (PRs #49 / #50) we need a high-contrast
variant — same composition but white text + transparent background,
with the brighter-blue accent preserved so the drone still has its
hint of colour.

Strategy
--------

Walk pixels and bucket each into one of three categories by
``brightness`` (mean RGB) and ``saturation`` (max-min RGB):

  * Bright + low-saturation (white background)
      -> alpha = 0
  * Dim + low-saturation (deep-navy text + silhouette)
      -> rewrite to white, keep alpha
  * Anything else (the brighter-blue drone accent + antialiased
    edges between navy and the accent)
      -> keep colour, keep alpha

Antialiased halos along the navy / white boundary fall into the
first bucket if they're bright enough, the second bucket if they're
dim enough, or stay coloured (rare). The boundary is smooth enough
on a 1024-px source that the result reads cleanly when the variant
is later scaled down to 180 px for the rail plaque.

Reproducibility
---------------

This script is checked in so a future brand-asset refresh re-runs
it rather than hand-editing the PNG in an external editor. Run
from the repo root:

    venv\\Scripts\\python.exe scripts\\generate_white_logo_variant.py

It overwrites ``assets/terranova_logo_white.png`` unconditionally.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image


# Tuned against the 1024×1024 source. The navy text and drone
# silhouette read around RGB 30–50 each → brightness ≤ ~50,
# saturation ≤ ~30. The brighter-blue drone accent reads around
# RGB (46, 111, 203) → brightness ~120, saturation ~155.
WHITE_BACKGROUND_BRIGHTNESS_MIN = 240
NAVY_BRIGHTNESS_MAX = 110
LOW_SATURATION_MAX = 80


def _classify_pixel(r: int, g: int, b: int) -> tuple[int, int, int, int]:
    """Map a source RGB triple to the target RGBA quadruple.

    Returns ``(R, G, B, A)`` — alpha 0 for the white background,
    alpha 255 for kept content. The chosen palette is white for the
    text/silhouette and the original colour for the brighter-blue
    accent."""
    brightness = (r + g + b) // 3
    saturation = max(r, g, b) - min(r, g, b)

    # White background → fully transparent.
    if brightness >= WHITE_BACKGROUND_BRIGHTNESS_MIN and saturation <= LOW_SATURATION_MAX:
        return (255, 255, 255, 0)

    # Deep-navy text / silhouette → white.
    if brightness <= NAVY_BRIGHTNESS_MAX and saturation <= LOW_SATURATION_MAX:
        return (255, 255, 255, 255)

    # Antialiased mid-tones between navy and white: scale alpha by
    # how dark the source pixel is so the white text edges fade
    # smoothly into the transparent background rather than leaving
    # a sharp jaggy.
    if saturation <= LOW_SATURATION_MAX:
        # brightness in (NAVY_BRIGHTNESS_MAX, WHITE_BACKGROUND_BRIGHTNESS_MIN)
        # Map brightness ∈ [110, 240] linearly to alpha ∈ [255, 0].
        ramp = WHITE_BACKGROUND_BRIGHTNESS_MIN - NAVY_BRIGHTNESS_MAX
        alpha = max(
            0, min(255, 255 - ((brightness - NAVY_BRIGHTNESS_MAX) * 255) // ramp)
        )
        return (255, 255, 255, alpha)

    # Coloured pixels (the brighter-blue accent + any teal antialiasing
    # between the navy and the accent) → keep as-is.
    return (r, g, b, 255)


def generate(source: Path, target: Path) -> Path:
    src = Image.open(source).convert("RGBA")
    width, height = src.size
    out = Image.new("RGBA", (width, height))
    src_pixels = src.load()
    out_pixels = out.load()
    for y in range(height):
        for x in range(width):
            r, g, b, _a = src_pixels[x, y]
            out_pixels[x, y] = _classify_pixel(r, g, b)
    target.parent.mkdir(parents=True, exist_ok=True)
    out.save(target, format="PNG", optimize=True)
    return target


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents]:
        if (parent / "DESIGN.md").exists() and (parent / "assets").is_dir():
            return parent
    raise RuntimeError(f"Could not locate repo root from {here}")


def main() -> int:
    root = _repo_root()
    source = root / "assets" / "terranova_logo.png"
    target = root / "assets" / "terranova_logo_white.png"
    if not source.is_file():
        print(f"missing source: {source}")
        return 1
    generate(source, target)
    print(f"wrote {target} ({target.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
