"""
Regenerate the sample inspection report PDF.

Reads the existing anomalies.json from the demo site, runs the post-
salvage production-loss pipeline (which populates `priority` +
`annual_loss_usd` per ANOMALY and `p1_recoverable_annual_usd` +
`by_class[i].priority` on the SUMMARY), then calls tnv.report.generate()
to produce the HTML + PDF.

Reusable: re-run any time the report template or loss-calc logic changes
to refresh the canonical sample artifact under
sites/permian-demo-block-a-2026-05-18/deliverable/.

Run:
    python scripts/regenerate_sample_report.py
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import sys
import tomllib
from pathlib import Path

# Resolve repo root + put on path so tnv.* imports work when run as a script.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from tnv.classify import ClassifiedAnomaly, severity_to_priority
from tnv.customer_portal import render_portal
from tnv.production_loss import LossModel, compute_per_anomaly_loss, summarize
from tnv.report import generate


SAMPLE_SITE = REPO_ROOT / "sites" / "permian-demo-block-a-2026-05-18"
THUMBNAIL_DIR = SAMPLE_SITE / "analysis" / "thumbnails"

# Priority → hot-spot color (matches the priority-pill colors in the report
# template so the visual story stays consistent across pages).
PRIORITY_HOT_COLOR = {
    "P0": (220, 38, 38),    # red — junction box / fire risk
    "P1": (234, 88, 12),    # orange — urgent production loss
    "P2": (202, 138, 4),    # amber — monitor + schedule
    "P3": (107, 114, 128),  # gray — defer (no real hot spot)
}


def _load_loss_model(site_cfg: dict) -> LossModel:
    lm = site_cfg["loss_model"]
    return LossModel(
        module_w_dc=lm["module_w_dc"],
        specific_yield_kwh_per_kw=lm["specific_yield_kwh_per_kw"],
        tariff_usd_per_kwh=lm["tariff_usd_per_kwh"],
        performance_ratio=lm.get("performance_ratio", 0.83),
        default_string_size=lm.get("default_string_size", 28),
    )


def _reconstitute(d: dict) -> ClassifiedAnomaly:
    """Reconstitute a ClassifiedAnomaly from a pre-salvage JSON dict.

    Pre-salvage JSON lacks `priority` and `annual_loss_usd`. We derive
    `priority` from `severity` via the new SEVERITY_TO_PRIORITY map;
    `annual_loss_usd` is filled in downstream by compute_per_anomaly_loss.
    """
    return ClassifiedAnomaly(
        id=d["id"],
        lat=d["lat"],
        lon=d["lon"],
        delta_t_c=d["delta_t_c"],
        class_slug=d["class_slug"],
        class_name=d["class_name"],
        severity=d["severity"],
        confidence=d["confidence"],
        recommended_action=d["recommended_action"],
        production_derate=d["production_derate"],
        address=d["address"],
        rgb_thumbnail=d.get("rgb_thumbnail"),
        thermal_thumbnail=d.get("thermal_thumbnail"),
        kw_affected=d.get("kw_affected", 0.0),
        priority=severity_to_priority(d["severity"]),
    )


def _draw_panel_grid(img: Image.Image, panel_color: tuple, grid_color: tuple) -> None:
    """Draw a 6×4 grid of panel-like rectangles on the image."""
    draw = ImageDraw.Draw(img)
    w, h = img.size
    cols, rows = 6, 4
    cell_w = w / cols
    cell_h = h / rows
    for c in range(cols):
        for r in range(rows):
            x1 = int(c * cell_w) + 2
            y1 = int(r * cell_h) + 2
            x2 = int((c + 1) * cell_w) - 2
            y2 = int((r + 1) * cell_h) - 2
            draw.rectangle([x1, y1, x2, y2], fill=panel_color, outline=grid_color, width=1)


def _generate_rgb_thumbnail(anomaly: ClassifiedAnomaly, output_path: Path) -> None:
    """Synthetic RGB orthomosaic crop — solar panel array from above."""
    img = Image.new("RGB", (300, 200), color=(150, 160, 170))  # gravel/dirt background
    _draw_panel_grid(img, panel_color=(30, 50, 90), grid_color=(70, 90, 130))
    # Subtle JPEG-like compression noise via gaussian blur on a noise overlay.
    rng = random.Random(_stable_hash(anomaly.id) & 0xFFFF)
    noise = Image.new("RGB", (300, 200))
    noise_arr = np.array(noise)
    noise_arr += rng.randint(0, 15)
    noise_arr = noise_arr.clip(0, 255).astype(np.uint8)
    img = Image.blend(img, Image.fromarray(noise_arr), 0.05).filter(ImageFilter.GaussianBlur(0.5))

    # Mark the suspect module with a thin red box (so it matches the thermal).
    if anomaly.priority in ("P0", "P1", "P2"):
        center_col, center_row = _spot_position(anomaly)
        cell_w, cell_h = 300 / 6, 200 / 4
        x1 = int(center_col * cell_w) + 2
        y1 = int(center_row * cell_h) + 2
        x2 = int((center_col + 1) * cell_w) - 2
        y2 = int((center_row + 1) * cell_h) - 2
        draw = ImageDraw.Draw(img)
        draw.rectangle([x1, y1, x2, y2], outline=PRIORITY_HOT_COLOR[anomaly.priority], width=2)

    img.save(output_path, format="PNG", optimize=True)


def _generate_thermal_thumbnail(anomaly: ClassifiedAnomaly, output_path: Path) -> None:
    """Synthetic thermal IR thumbnail — heatmap-style with a hot spot per priority."""
    # Start with a cool blue-purple base (cold panels).
    arr = np.zeros((200, 300, 3), dtype=np.uint8)
    arr[:, :, 0] = 30   # R
    arr[:, :, 1] = 40   # G
    arr[:, :, 2] = 110  # B (cool blue)

    # Add panel-grid texture (slightly hotter at panel centers, cooler at gaps).
    cols, rows = 6, 4
    cell_w, cell_h = 300 / cols, 200 / rows
    for c in range(cols):
        for r in range(rows):
            cx = int((c + 0.5) * cell_w)
            cy = int((r + 0.5) * cell_h)
            # Mild warming at panel center
            for dy in range(-8, 9):
                for dx in range(-15, 16):
                    y, x = cy + dy, cx + dx
                    if 0 <= y < 200 and 0 <= x < 300:
                        d = math.sqrt(dx * dx + dy * dy) / 12.0
                        warmth = max(0, 1 - d) * 0.3
                        arr[y, x, 0] = min(255, int(arr[y, x, 0] + warmth * 50))
                        arr[y, x, 1] = min(255, int(arr[y, x, 1] + warmth * 30))

    # Add the priority-driven hot spot.
    center_col, center_row = _spot_position(anomaly)
    cx = int((center_col + 0.5) * cell_w)
    cy = int((center_row + 0.5) * cell_h)
    hot_color = np.array(PRIORITY_HOT_COLOR[anomaly.priority], dtype=np.float64)

    # Hot-spot radius + intensity scale with priority.
    radius_by_priority = {"P0": 35, "P1": 28, "P2": 18, "P3": 10}
    radius = radius_by_priority.get(anomaly.priority, 12)
    # P3 is intentionally subtle (defer-to-maintenance class).
    intensity_scale = 1.0 if anomaly.priority in ("P0", "P1") else 0.7

    # Module-outage / string-outage are COLD spots (delta_t negative). Render
    # accordingly so the visual matches the severity story.
    is_cold = anomaly.delta_t_c < 0
    cold_color = np.array([20, 40, 200], dtype=np.float64)  # deep cold blue
    spot_color = cold_color if is_cold else hot_color

    yy, xx = np.ogrid[:200, :300]
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
    mask = dist < radius
    # Smooth radial falloff
    blend = np.clip(1.0 - (dist / radius), 0, 1) ** 1.5 * intensity_scale
    blend = blend[:, :, None]  # broadcast for channels
    arr_float = arr.astype(np.float64)
    arr_float = arr_float * (1 - blend) + spot_color[None, None, :] * blend
    arr_float[~mask] = arr[~mask]  # keep outside-spot pixels untouched
    arr = arr_float.clip(0, 255).astype(np.uint8)

    img = Image.fromarray(arr).filter(ImageFilter.GaussianBlur(1.2))
    img.save(output_path, format="PNG", optimize=True)


def _stable_hash(text: str) -> int:
    """A hash that is identical in EVERY process. Not `hash()`.

    🔴 Python randomises `hash()` for str per process via PYTHONHASHSEED, so
    seeding anything from it makes the output non-deterministic across runs.
    This script seeded BOTH the RGB noise and the hotspot position from it, so
    every regeneration rewrote all 27 thumbnails with visually different
    content — 27 tracked binaries churning for no reason, which is why #607 had
    to restore them and re-render the PDF against the restored images.

    ⚠️ `_spot_position`'s docstring CLAIMED determinism while doing this. The
    hotspot moved to a different grid cell on every run, under a comment
    asserting it did not.

    sha256 is not for security here — any stable digest would do. It is for the
    one property `hash()` lacks: the same answer tomorrow.
    """
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")


def _spot_position(anomaly: ClassifiedAnomaly) -> tuple[int, int]:
    """Deterministic 'where on the array is this anomaly' from the anomaly id.

    Returns (column, row) in a 6×4 grid.
    """
    h = _stable_hash(anomaly.id)
    col = abs(h >> 4) % 6
    row = abs(h >> 12) % 4
    return col, row


def _generate_thumbnails(anomalies: list[ClassifiedAnomaly]) -> None:
    """Generate thermal + RGB thumbnails for every anomaly + set the paths
    on the dataclass instances so the template renders them."""
    THUMBNAIL_DIR.mkdir(parents=True, exist_ok=True)
    for a in anomalies:
        thermal_path = THUMBNAIL_DIR / f"{a.id}_thermal.png"
        rgb_path = THUMBNAIL_DIR / f"{a.id}_rgb.png"
        _generate_thermal_thumbnail(a, thermal_path)
        _generate_rgb_thumbnail(a, rgb_path)
        # Template references via file:// URL (works in Edge headless).
        a.thermal_thumbnail = f"file:///{thermal_path.as_posix()}"
        a.rgb_thumbnail = f"file:///{rgb_path.as_posix()}"


def main() -> int:
    if not SAMPLE_SITE.is_dir():
        print(f"ERROR: sample site not found at {SAMPLE_SITE}", file=sys.stderr)
        return 1

    site_toml = SAMPLE_SITE / "site.toml"
    anomalies_json = SAMPLE_SITE / "analysis" / "anomalies.json"

    with open(site_toml, "rb") as f:
        site_cfg = tomllib.load(f)
    with open(anomalies_json, encoding="utf-8") as f:
        raw_records = json.load(f)

    model = _load_loss_model(site_cfg)
    anomalies = [_reconstitute(d) for d in raw_records]
    print(f"Loaded {len(anomalies)} anomalies from {anomalies_json}")

    # Populate kw_affected + annual_loss_usd per anomaly (post-salvage).
    compute_per_anomaly_loss(anomalies, model)

    # Generate synthetic thermal + RGB thumbnails so the per-anomaly detail
    # section of the report renders with images.
    _generate_thumbnails(anomalies)
    print(f"Generated thumbnails under: {THUMBNAIL_DIR}")

    # Build the executive summary (now includes p1_recoverable_annual_usd +
    # priority per by_class row).
    # 🔴 The SAMPLE must look like a real report. This called `summarize()`
    # bare, so `summary.coverage` was absent and the demo report had NO "Scope
    # of this inspection" section at all -- the one artefact a prospect reads
    # was the one that disclosed nothing. Build the same coverage block the
    # real pipeline builds, and declare the inspection complete, because for a
    # synthetic bundle it is: every class here was produced deliberately.
    from tnv.analyze import _coverage_statement
    from tnv.classify import _load_thresholds

    coverage = _coverage_statement(
        anomalies, [],
        class_config=(_load_thresholds() or {}).get("anomaly_classes", {}))
    summary = summarize(anomalies, model, inspection_complete=True)
    summary["coverage"] = coverage
    summary["inspection_complete"] = True
    summary["heads_not_run"] = []
    print(f"P0+P1 recoverable: ${summary['p1_recoverable_annual_usd']:,.0f}")
    print(f"Total annual loss: ${summary['annual_revenue_loss_usd']:,.0f}")

    # Write back to the analysis directory.
    out_anomalies = [a.to_dict() for a in anomalies]
    with open(anomalies_json, "w", encoding="utf-8") as f:
        json.dump(out_anomalies, f, indent=2)
    summary_json = SAMPLE_SITE / "analysis" / "summary.json"
    with open(summary_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"Wrote: {anomalies_json}")
    print(f"Wrote: {summary_json}")

    # Render HTML + PDF with a deterministic generated_at stamp so
    # successive regenerations diff cleanly on real content changes
    # rather than the embedded timestamp. The stamp is overridable via
    # the TNV_GENERATED_AT env var for ad-hoc renders (e.g. customer-
    # facing one-offs that need a real "rendered today" date).
    import os
    generated_at = os.environ.get(
        "TNV_GENERATED_AT", "2026-06-07 12:00",
    )

    pdf_path = generate(SAMPLE_SITE, generated_at=generated_at)
    print(f"PDF: {pdf_path}  (generated_at={generated_at})")

    # Render standalone offline customer portal (single-file HTML with
    # embedded thumbnails as base64 data URIs).
    portal_path = render_portal(SAMPLE_SITE, generated_at=generated_at)
    portal_size_kb = portal_path.stat().st_size // 1024
    print(f"Portal: {portal_path} ({portal_size_kb} KB)")
    # The page previews are rendered FROM the PDF just written, so they are now
    # stale. Said here rather than left to memory: previews that silently lag
    # the report are exactly the drift tests/test_demo_bundle_is_fresh.py
    # exists to catch, and this is the moment someone can act on it.
    print("\nNEXT: python scripts/regenerate_report_previews.py"
          "  (previews are rendered from the PDF above)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
