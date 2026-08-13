from __future__ import annotations

"""Run the crop-registration pitch measurement over a flight (PR-1).

    python scripts/measure_crop_registration.py <site_dir> <frames_dir> [n_frames]

Reads real R-JPEGs through the PRODUCTION extractor (`rjpeg.extract_frame` with
the site's own ambient/calibration), segments with the shipped ModuleSegmenter,
and reports the mapping scale error per axis with its control beside it.

⚠️ Read the control before the answer. `across_row_control` must sit near 1.000;
it is the same estimator run where the geometry is already known. A k without a
passing control is not a measurement.

⚠️ This measures SCALE only. Pitch is offset-blind by construction.
"""

import glob
import logging
import pathlib
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

logger = logging.getLogger(__name__)


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    site_dir = pathlib.Path(argv[1])
    frames_dir = argv[2]
    n = int(argv[3]) if len(argv) > 3 else 40

    import cv2
    import numpy as np

    from ml.eval.solar.thermal.crop_registration import measure_frame, summarize
    from ml.inference.solar.thermal.models.module_segmenter import ModuleSegmenter
    from ml.inference.solar.thermal.module_crops import module_crops_from_mask
    from thermography.extract.solar import rjpeg
    from tnv.detect import _build_ambient, _build_calibration, _load_site_cfg

    cfg = _load_site_cfg(site_dir)
    dcfg = cfg.get("detect", {})
    ambient = _build_ambient(cfg, dcfg)
    calibration = _build_calibration(cfg, dcfg, site_dir)
    seg = ModuleSegmenter.from_pretrained()

    thermal = sorted(glob.glob(f"{frames_dir}/*_T.JPG"))
    if not thermal:
        print(f"no *_T.JPG under {frames_dir}")
        return 1
    picked = thermal[:: max(1, len(thermal) // n)][:n]
    print(f"{frames_dir}: {len(thermal)} thermal frames, sampling {len(picked)}")

    frames = []
    for tp in picked:
        vp = tp.replace("_T.JPG", "_V.JPG")
        try:
            ex = next(rjpeg.extract_frame(
                image_paths=[tp], ambient=ambient, calibration=calibration,
                tenant_id="eval", site_id="eval", mission_id="crop-registration"))
            vis = cv2.imread(vp)
            if vis is None:
                continue
            mask = (seg.segment(ex.data) > 0).astype(np.float32)
            crops = module_crops_from_mask(mask, gsd_m_per_px=ex.gsd_m_per_px)
        except Exception as exc:            # a bad frame must not sink the run
            logger.warning("skipping %s: %s", pathlib.Path(tp).name, exc)
            continue
        frames.append(measure_frame(mask, cv2.cvtColor(vis, cv2.COLOR_BGR2GRAY), crops))

    s = summarize(frames)
    fmt = lambda v: "  n/a  " if v is None else f"{v:.3f}"
    print()
    print(f"  CONTROL across-row  {fmt(s['across_row_control'])}  (n={s['across_row_control_n']})"
          "   <- must be ~1.000")
    print(f"  CONTROL along-row   {fmt(s['along_row_control'])}  (n={s['along_row_control_n']})"
          "   <- structurally absent; see ALONG_ROW_IS_UNCONTROLLED")
    print()
    print(f"  k across-row        {fmt(s['across_row_k'])}  (n={s['across_row_n']})")
    print(f"  k along-row         {fmt(s['along_row_k'])}  (n={s['along_row_n']})"
          "   <- INDICATIVE ONLY, no control")
    print()
    print(f"  {s['measures']}")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    raise SystemExit(main(sys.argv))
