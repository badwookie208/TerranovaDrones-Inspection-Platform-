"""Regenerate `terranova-mark.png` by cropping the master logo to its ink.

WHY THIS FILE EXISTS. `terranova-mark.png` is a TRACKED artifact that reaches
customers on every invoice and quote. An artifact produced by no script cannot
be kept in step with its source -- the same trap `regenerate_report_previews.py`
was written to close. Committing the generator makes the crop reproducible and
lets a test assert the committed file still equals what the master produces.

The master, `terranova-drones-logo.png`, is a 1024x1024 square whose artwork
occupies a horizontal band roughly a fifth of the height. Laid out at
`width: 200pt` that rendered a ~39pt wordmark inside a 200pt box, and the
stylesheet carried a negative bottom margin to claw back some of the dead
space underneath. Cropping to the ink makes the box the wordmark.

IMPORTANT -- the surround is OPAQUE WHITE, not transparent, so the bounding box
has to be found by luminance against white rather than by alpha. `Image.
getbbox()` keys off alpha (or off zero-valued pixels) and returns the FULL
1024x1024 frame here: a crop that silently does nothing, which is exactly the
shape of failure that renders fine and looks wrong.

Run:
    python scripts/regenerate_brand_mark.py
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageChops

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = REPO_ROOT / "terranova" / "backend" / "app" / "reporting" / "templates"
MASTER = TEMPLATES / "terranova-drones-logo.png"
MARK = TEMPLATES / "terranova-mark.png"

# Pixels at or above this luminance count as background. The wordmark is navy
# on white, so anything meaningfully darker than pure white is ink.
WHITE_THRESHOLD = 250


def ink_bbox(img: Image.Image) -> tuple[int, int, int, int]:
    """Bounding box of the non-white pixels, composited onto white first.

    Compositing matters: a transparent master would otherwise present its
    transparent surround as black (= ink) and the bbox would be the whole frame.
    """
    flat = Image.new("RGB", img.size, (255, 255, 255))
    rgba = img.convert("RGBA")
    flat.paste(rgba, mask=rgba.split()[3])

    grey = flat.convert("L")
    # Difference against pure white; ink becomes non-zero, background zero.
    diff = ImageChops.invert(grey).point(
        lambda v: 255 if v > (255 - WHITE_THRESHOLD) else 0
    )
    bbox = diff.getbbox()
    if bbox is None:
        raise SystemExit(f"{MASTER.name}: no ink found -- is it blank?")
    return bbox


def build() -> Image.Image:
    master = Image.open(MASTER)
    return master.convert("RGBA").crop(ink_bbox(master))


def main() -> int:
    mark = build()
    mark.save(MARK, optimize=True)
    w, h = mark.size
    print(f"Wrote: {MARK}  ({w}x{h}, aspect {w / h:.2f}:1)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
